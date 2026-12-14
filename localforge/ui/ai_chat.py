
"""Right Panel: Streaming AI Chat Assistant with Agent and ChangePlan support."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from localforge.ai.client import AIResponse
from localforge.ai.planner import (
    ChangePlan,
    PlannedAction,
    SYSTEM_PROMPT,
    apply_change_plan,
    extract_change_plan,
)
from localforge.ai.tools import AIToolRegistry
from localforge.ai.worker import AIWorker
from localforge.core.backup import BackupManager
from localforge.core.config import ConfigManager, ProjectConfig
from localforge.core.custom_thinker import CustomThinker
from localforge.core.icon_manager import IconManager
from localforge.core.llama_engine import LlamaServerManager
from localforge.core.project_manager import ProjectManager
from localforge.core.token_manager import (
    SmartContextCache,
    TaskMemory,
    TokenUsageSnapshot,
    compress_conversation,
    count_tokens,
)


class AIChatPanel(QWidget):
    """AI chat panel with real tool calling and user-approved changes."""

    MAX_TOOL_ROUNDS = 8
    MAX_TOOL_RESULT_CHARS = 12_000
    HISTORY_LIMIT = 20

    plan_applied = Signal()
    plan_proposed = Signal(object, list)
    thinker_updated = Signal(str)
    task_logged = Signal(str)

    def __init__(
        self,
        config_manager: ConfigManager,
        project_manager: ProjectManager,
        parent=None,
        server_manager: LlamaServerManager | None = None,
        icon_manager: IconManager | None = None,
        ide_bridge=None,
    ) -> None:
        super().__init__(parent)

        self.config_manager = config_manager
        self.project_manager = project_manager
        self.server_manager = server_manager
        self.icon_manager = icon_manager
        self.ide_bridge = ide_bridge

        self.thinker = CustomThinker()

        self.project_config: ProjectConfig | None = None
        self.backup_manager: BackupManager | None = None
        self.pending_plan: ChangePlan | None = None

        self.worker: AIWorker | None = None

        self.active_file_provider = None
        self.history_logger = None

        self._stream_started = False
        self._last_messages: list[dict[str, Any]] = []
        self._tool_rounds = 0

        self.context_cache = SmartContextCache()
        self.task_memory: TaskMemory | None = None

        self.token_snapshot = TokenUsageSnapshot(
            max_context=config_manager.app_config.ai.ctx_size
        )

        # Connect IDEBridge approval to the actual GUI.
        # This callback is called from _on_ai_success, which runs
        # on the Qt GUI thread.
        if (
            self.ide_bridge is not None
            and hasattr(self.ide_bridge, "set_approval_callback")
        ):
            self.ide_bridge.set_approval_callback(
                self._confirm_tool_action
            )

        self._build_ui()

    # ---------------------------------------------------------
    # UI
    # ---------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        header = QLabel("YAPAY ZEKA ASİSTANI (llama-server)")
        header.setObjectName("panelHeader")
        layout.addWidget(header)

        self.status_label = QLabel("Hazır | Token: 0")
        layout.addWidget(self.status_label)

        self.chk_thinker = QCheckBox(
            "CustomThinker Planlama Katmanı Aktif"
        )
        self.chk_thinker.setChecked(True)
        layout.addWidget(self.chk_thinker)

        self.chat_view = QTextEdit()
        self.chat_view.setReadOnly(True)
        layout.addWidget(self.chat_view, 2)

        util_row = QHBoxLayout()

        self.btn_new_chat = QPushButton("Yeni Sohbet")
        self.btn_undo = QPushButton("Son Değişikliği Geri Al")
        self.btn_clear = QPushButton("Temizle")

        util_row.addWidget(self.btn_new_chat)
        util_row.addWidget(self.btn_undo)
        util_row.addWidget(self.btn_clear)

        layout.addLayout(util_row)

        self.prompt_input = QPlainTextEdit()
        self.prompt_input.setPlaceholderText(
            "AI'dan kod yazmasını, açıklamasını veya düzenlemesini isteyin..."
        )
        self.prompt_input.setMaximumHeight(90)

        layout.addWidget(self.prompt_input)

        send_row = QHBoxLayout()

        self.btn_send = QPushButton("Gönder")
        self.btn_send.setObjectName("primaryBtn")

        self.btn_stop = QPushButton("Durdur")
        self.btn_stop.setObjectName("dangerBtn")
        self.btn_stop.setEnabled(False)

        send_row.addWidget(self.btn_send, 1)
        send_row.addWidget(self.btn_stop)

        layout.addLayout(send_row)

        self.btn_send.clicked.connect(self._on_send)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_clear.clicked.connect(self._on_clear_chat)
        self.btn_new_chat.clicked.connect(self._on_clear_chat)

    # ---------------------------------------------------------
    # Chat display helpers
    # ---------------------------------------------------------

    def _append_message(
        self,
        role: str,
        content: str,
    ) -> None:
        """Append plain-text content with a formatted role label."""

        cursor = self.chat_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)

        cursor.insertHtml(
            f"<b>{html.escape(role)}:</b> "
        )
        cursor.insertText(str(content))
        cursor.insertHtml("<br>")

        self.chat_view.setTextCursor(cursor)
        self.chat_view.ensureCursorVisible()

    def _append_note(self, content: str) -> None:
        """Append an informational message without interpreting it as HTML."""

        cursor = self.chat_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)

        cursor.insertHtml("<i>")
        cursor.insertText(str(content))
        cursor.insertHtml("</i><br>")

        self.chat_view.setTextCursor(cursor)
        self.chat_view.ensureCursorVisible()

    def _append_error(self, content: str) -> None:
        cursor = self.chat_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)

        cursor.insertHtml(
            "<b style='color:#f38ba8;'>Hata:</b> "
        )
        cursor.insertText(str(content))
        cursor.insertHtml("<br>")

        self.chat_view.setTextCursor(cursor)
        self.chat_view.ensureCursorVisible()

    # ---------------------------------------------------------
    # Project and history
    # ---------------------------------------------------------

    def set_project(
        self,
        project_root: Path,
        project_cfg: ProjectConfig,
    ) -> None:
        self.project_config = project_cfg

        self.backup_manager = BackupManager(project_root)

        self.task_memory = TaskMemory.load(project_root)
        self.context_cache.invalidate()

        # Keep the already-created IDEBridge connected to the
        # current project's backup manager.
        if self.ide_bridge is not None:
            if hasattr(self.ide_bridge, "backup_manager"):
                self.ide_bridge.backup_manager = self.backup_manager

            file_tools = getattr(
                self.ide_bridge,
                "file_tools",
                None,
            )

            if file_tools is not None:
                file_tools.backup_manager = self.backup_manager

        self.chat_view.clear()

        for message in project_cfg.chat_history[-self.HISTORY_LIMIT:]:
            role = message.get("role", "assistant")
            content = message.get("content", "")

            if role not in ("user", "assistant"):
                continue

            if not isinstance(content, str):
                continue

            self._append_message(
                "Sen" if role == "user" else "AI",
                content,
            )

    def _save_project_config(self) -> None:
        if (
            self.project_config is None
            or self.project_manager.project_root is None
        ):
            return

        try:
            self.config_manager.save_project_config(
                self.project_manager.project_root,
                self.project_config,
            )
        except Exception as exc:
            self.task_logged.emit(
                f"Sohbet geçmişi kaydedilemedi: {exc}"
            )

    def _save_user_message(self, content: str) -> None:
        if self.project_config is None:
            return

        self.project_config.chat_history.append(
            {
                "role": "user",
                "content": content,
            }
        )

        self._save_project_config()

    def _save_assistant_message(self, content: str) -> None:
        if self.project_config is None or not content:
            return

        self.project_config.chat_history.append(
            {
                "role": "assistant",
                "content": content,
            }
        )

        self._save_project_config()

    def _build_history_messages(
        self,
        current_user_prompt: str,
    ) -> list[dict[str, Any]]:
        """Build actual conversation messages from saved project history."""

        messages: list[dict[str, Any]] = []

        if self.project_config is None:
            return [
                {
                    "role": "user",
                    "content": current_user_prompt,
                }
            ]

        history = self.project_config.chat_history[-self.HISTORY_LIMIT:]

        for index, item in enumerate(history):
            if not isinstance(item, dict):
                continue

            role = item.get("role")
            content = item.get("content")

            if role not in ("user", "assistant"):
                continue

            if not isinstance(content, str):
                continue

            # The final user message is the one just submitted.
            # Give it the current project context as well.
            if (
                index == len(history) - 1
                and role == "user"
            ):
                content = current_user_prompt

            messages.append(
                {
                    "role": role,
                    "content": content,
                }
            )

        # Handle an empty or unusual legacy history.
        if not messages or messages[-1]["role"] != "user":
            messages.append(
                {
                    "role": "user",
                    "content": current_user_prompt,
                }
            )

        return messages

    # ---------------------------------------------------------
    # Tool approval
    # ---------------------------------------------------------

    def _confirm_tool_action(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        """Ask the user before a mutating IDE tool executes."""

        path = str(arguments.get("path", ""))
        content = arguments.get("content")

        message = (
            "Yapay zekâ bir dosya sistemi işlemi gerçekleştirmek istiyor.\n\n"
            f"İşlem: {tool_name}\n"
            f"Yol: {path}\n"
        )

        if isinstance(content, str) and content:
            preview = content[:1200]

            message += (
                "\nİçerik önizlemesi:\n"
                "--------------------\n"
                f"{preview}\n"
                "--------------------\n"
            )

            if len(content) > len(preview):
                message += "\nİçeriğin devamı kısaltılmıştır.\n"

        message += "\nBu işlemi onaylıyor musunuz?"

        result = QMessageBox.question(
            self,
            "LocalForge - AI İşlem Onayı",
            message,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        return result == QMessageBox.StandardButton.Yes

    # ---------------------------------------------------------
    # Context construction
    # ---------------------------------------------------------

    def _get_active_path(self) -> Path | None:
        if self.active_file_provider is None:
            return None

        try:
            path = self.active_file_provider()

            if path is None:
                return None

            return Path(path)

        except Exception:
            return None

    def _build_active_context(
        self,
        active_path: Path | None,
    ) -> str:
        if active_path is None or not active_path.is_file():
            return ""

        try:
            content = active_path.read_text(
                encoding="utf-8",
                errors="replace",
            )[:8000]

            return (
                f"\n\nAçık Dosya ({active_path.name}):\n"
                f"```\n{content}\n```"
            )

        except OSError:
            return ""

    def _build_thinker_context(
        self,
        user_request: str,
        active_path: Path | None,
    ) -> tuple[str, str]:
        if not self.chk_thinker.isChecked():
            return "", ""

        thought_plan = self.thinker.plan(
            user_request=user_request,
            project_manager=self.project_manager,
            active_file=active_path,
        )

        steps_text = "\n".join(
            f"- {step}" for step in thought_plan.steps
        )

        targets_text = (
            ", ".join(thought_plan.candidate_files)
            or "Genel"
        )

        self.thinker_updated.emit(
            f"Hedefler: {targets_text}\nAdımlar:\n{steps_text}"
        )

        thinker_context = (
            "\n\nCustomThinker Analiz Planı "
            f"(Hedef Dosyalar: {targets_text}):\n"
            f"{steps_text}"
        )

        # Read-only context collection.
        registry = AIToolRegistry(
            self.project_manager,
            self.backup_manager,
        )

        budget = 12_000
        chunks: list[str] = []

        if self.project_manager.project_root is not None:
            for relative_path in thought_plan.candidate_files[:6]:
                result = registry.read_file(
                    relative_path,
                    max_chars=4000,
                )

                if not result.ok or not isinstance(result.data, str):
                    continue

                if len(result.data) > budget:
                    continue

                budget -= len(result.data)

                chunks.append(
                    f"\n\nDosya ({relative_path}):\n"
                    f"```\n{result.data}\n```"
                )

        return thinker_context, "".join(chunks)

    # ---------------------------------------------------------
    # Initial request
    # ---------------------------------------------------------

    def _on_send(self) -> None:
        text = self.prompt_input.toPlainText().strip()

        if not text:
            return

        if self.worker is not None and self.worker.isRunning():
            return

        if (
            self.server_manager is not None
            and not self.server_manager.is_running()
        ):
            QMessageBox.warning(
                self,
                "Model Yüklü Değil",
                "Lütfen önce üst araç çubuğundan bir GGUF model "
                "seçip 'Yükle' butonuna basın.",
            )
            return

        self.prompt_input.clear()
        self._append_message("Sen", text)

        self._save_user_message(text)

        active_path = self._get_active_path()

        try:
            tree_summary = (
                self.project_manager.get_project_tree_summary()
            )
        except Exception as exc:
            tree_summary = f"Proje ağacı alınamadı: {exc}"

        active_context = self._build_active_context(active_path)

        thinker_context, auto_files_context = (
            self._build_thinker_context(
                text,
                active_path,
            )
        )

        ide_context = ""

        if self.ide_bridge is not None:
            try:
                state = self.ide_bridge.get_ide_state()

                ide_context = (
                    "\n\nIDE Durumu:\n"
                    f"- Proje Kökü: "
                    f"{state.get('project_root') or 'Yok'}\n"
                    f"- Aktif Dosya: "
                    f"{state.get('active_file') or 'Yok'}\n"
                    f"- Açık Sekmeler: "
                    f"{', '.join(state.get('open_tabs', [])) or 'Yok'}\n"
                    f"- Kullanılabilir Araçlar: "
                    f"{', '.join(state.get('available_tools', []))}"
                )

            except Exception as exc:
                ide_context = (
                    f"\n\nIDE durumu alınamadı: {exc}"
                )

        if (
            self.task_memory is not None
            and self.task_memory.goal
        ):
            ide_context += (
                f"\n- Önceki Görev: {self.task_memory.goal}\n"
                f"- Değiştirilen Dosyalar: "
                f"{', '.join(self.task_memory.modified_files) or 'Yok'}"
            )

        tool_instructions = """
Gerçek araç kullanımı:
- IDE tarafından sağlanan araçları gerektiğinde kullan.
- Dosyaları okumak için read_file aracını kullan.
- Proje yapısını incelemek için list_files aracını kullan.
- Araç çağrısı yapmak istediğinde sağlanan native function araçlarını kullan.
- Araç çağrısını normal metin veya sahte JSON olarak yazma.
- Araç sonucunu aldıktan sonra görevi değerlendirmeye devam et.
- Dosya değişiklikleri ve silme işlemleri kullanıcı onayına tabidir.
- Kullanıcı onaylamadığı işlemi başka bir yolla gerçekleştirmeye çalışma.
- Araçları gereksiz yere tekrar tekrar çağırma.
"""

        system_content = (
            SYSTEM_PROMPT
            + thinker_context
            + ide_context
            + "\n\n"
            + tool_instructions
        )

        current_user_prompt = (
            f"Proje Yapısı:\n{tree_summary}"
            f"{active_context}"
            f"{auto_files_context}\n\n"
            f"Kullanıcı İsteği:\n{text}"
        )

        messages = [
            {
                "role": "system",
                "content": system_content,
            },
            *self._build_history_messages(
                current_user_prompt
            ),
        ]

        ai_config = self.config_manager.get_effective_ai_config(
            self.project_config
        )

        base_url = (
            self.server_manager.base_url
            if self.server_manager is not None
            else None
        )

        try:
            messages, compressed = compress_conversation(
                messages,
                max_history_tokens=max(
                    512,
                    int(ai_config.ctx_size * 0.55),
                ),
                base_url=base_url,
            )

            token_text = "\n".join(
                str(message.get("content", ""))
                for message in messages
                if isinstance(message.get("content"), str)
            )

            input_tokens, exact = count_tokens(
                token_text,
                base_url=base_url,
            )

            self.token_snapshot = TokenUsageSnapshot(
                input_tokens=input_tokens,
                output_tokens=0,
                max_context=ai_config.ctx_size,
                remaining_tokens=max(
                    0,
                    ai_config.ctx_size - input_tokens,
                ),
                exact=exact,
                compression_active=compressed,
            )

            self.status_label.setText(
                self.token_snapshot.format_monitor_text()
            )

        except Exception as exc:
            self._append_error(
                f"İstek hazırlanamadı: {exc}"
            )
            return

        self._last_messages = messages
        self._tool_rounds = 0

        self.pending_plan = None

        self._start_worker()

    # ---------------------------------------------------------
    # Worker management
    # ---------------------------------------------------------

    def _get_tool_definitions(
        self,
    ) -> list[dict[str, Any]] | None:
        if self.ide_bridge is None:
            return None

        if not hasattr(
            self.ide_bridge,
            "get_tool_definitions",
        ):
            return None

        definitions = self.ide_bridge.get_tool_definitions()

        return definitions or None

    def _start_worker(self) -> None:
        """Start one model request with the current conversation."""

        if not self._last_messages:
            self._finish_request()
            return

        if self.worker is not None and self.worker.isRunning():
            return

        try:
            ai_config = self.config_manager.get_effective_ai_config(
                self.project_config
            )

            base_url = (
                self.server_manager.base_url
                if self.server_manager is not None
                else None
            )

            tools = self._get_tool_definitions()

            self._stream_started = False

            self.btn_send.setEnabled(False)
            self.btn_stop.setEnabled(True)

            self.worker = AIWorker(
                ai_config,
                self._last_messages,
                base_url=base_url,
                parent=self,
                tools=tools,
                tool_choice="auto" if tools else None,
            )

            self.worker.token_received.connect(
                self._on_token
            )

            self.worker.finished_ok.connect(
                self._on_ai_success
            )

            self.worker.failed.connect(
                self._on_ai_error
            )

            self.worker.cancelled.connect(
                self._on_ai_cancelled
            )

            self.worker.start()

        except Exception as exc:
            self._on_ai_error(
                f"AI isteği başlatılamadı: {exc}"
            )

    # ---------------------------------------------------------
    # Streaming
    # ---------------------------------------------------------

    def _on_token(self, token: str) -> None:
        if not self._stream_started:
            self._stream_started = True

            cursor = self.chat_view.textCursor()
            cursor.movePosition(
                QTextCursor.MoveOperation.End
            )

            cursor.insertHtml("<b>AI:</b> ")

            self.chat_view.setTextCursor(cursor)

        cursor = self.chat_view.textCursor()
        cursor.movePosition(
            QTextCursor.MoveOperation.End
        )

        cursor.insertText(token)

        self.chat_view.setTextCursor(cursor)
        self.chat_view.ensureCursorVisible()

    def _end_stream_line(self) -> None:
        cursor = self.chat_view.textCursor()
        cursor.movePosition(
            QTextCursor.MoveOperation.End
        )

        cursor.insertHtml("<br>")

        self.chat_view.setTextCursor(cursor)

    # ---------------------------------------------------------
    # Native tool calls
    # ---------------------------------------------------------

    @staticmethod
    def _serialize_tool_result(
        ok: bool,
        message: str,
        data: Any = None,
    ) -> str:
        """Create a bounded JSON result for the next model request."""

        payload = {
            "ok": bool(ok),
            "message": str(message),
            "data": data,
        }

        try:
            serialized = json.dumps(
                payload,
                ensure_ascii=False,
                default=str,
            )
        except Exception:
            serialized = json.dumps(
                {
                    "ok": False,
                    "message": "Araç sonucu serileştirilemedi.",
                    "data": None,
                },
                ensure_ascii=False,
            )

        if len(serialized) > AIChatPanel.MAX_TOOL_RESULT_CHARS:
            serialized = (
                serialized[:AIChatPanel.MAX_TOOL_RESULT_CHARS]
                + "\n[Sonuç karakter sınırında kısaltıldı.]"
            )

        return serialized

    @staticmethod
    def _parse_tool_arguments(
        tool_call: dict[str, Any],
    ) -> dict[str, Any] | None:
        parsed = tool_call.get("parsed_arguments")

        if isinstance(parsed, dict):
            return parsed

        function = tool_call.get("function") or {}

        if not isinstance(function, dict):
            return None

        raw_arguments = function.get("arguments", "{}")

        if isinstance(raw_arguments, dict):
            return raw_arguments

        if not isinstance(raw_arguments, str):
            return None

        try:
            result = json.loads(raw_arguments)
        except json.JSONDecodeError:
            return None

        return result if isinstance(result, dict) else None

    def _handle_native_tool_calls(
        self,
        response: AIResponse,
    ) -> None:
        """Execute real function calls and return results to the model."""

        if self.ide_bridge is None:
            self._append_error(
                "Model araç çağırdı ancak IDEBridge bağlı değil."
            )
            self._finish_request()
            return

        if self._tool_rounds >= self.MAX_TOOL_ROUNDS:
            self._append_note(
                "Maksimum araç turu sınırına ulaşıldı. "
                "Döngü güvenlik nedeniyle durduruldu."
            )
            self._finish_request()
            return

        valid_calls: list[dict[str, Any]] = []

        for call in response.tool_calls:
            if not isinstance(call, dict):
                continue

            function = call.get("function") or {}

            if not isinstance(function, dict):
                continue

            call_id = call.get("id")
            function_name = function.get("name")

            if not isinstance(call_id, str) or not call_id.strip():
                self._append_error(
                    "Araç çağrısında geçerli bir tool_call_id yok. "
                    "Bu çağrı çalıştırılmadı."
                )
                continue

            if (
                not isinstance(function_name, str)
                or not function_name.strip()
            ):
                self._append_error(
                    "Araç çağrısında geçerli bir fonksiyon adı yok."
                )
                continue

            valid_calls.append(call)

        if not valid_calls:
            self._append_note(
                "Çalıştırılabilir bir araç çağrısı alınamadı."
            )
            self._finish_request()
            return

        self._tool_rounds += 1

        # OpenAI-compatible assistant tool-call message.
        # Do not send our internal parsed_arguments field to the server.
        protocol_calls: list[dict[str, Any]] = []

        for call in valid_calls:
            function = call["function"]

            protocol_calls.append(
                {
                    "id": call["id"],
                    "type": call.get("type", "function"),
                    "function": {
                        "name": function["name"],
                        "arguments": function.get(
                            "arguments",
                            "{}",
                        ),
                    },
                }
            )

        self._last_messages.append(
            {
                "role": "assistant",
                "content": response.content or None,
                "tool_calls": protocol_calls,
            }
        )

        for call in valid_calls:
            call_id = call["id"]
            function = call["function"]
            tool_name = function["name"]

            arguments = self._parse_tool_arguments(call)

            if arguments is None:
                result_ok = False
                result_message = (
                    "Araç argümanları geçerli bir JSON nesnesi değil."
                )
                result_data = None

            else:
                try:
                    result = self.ide_bridge.execute_tool(
                        tool_name,
                        arguments,
                    )

                    result_ok = bool(result.ok)
                    result_message = str(result.message)
                    result_data = result.data

                except Exception as exc:
                    result_ok = False
                    result_message = (
                        f"Araç çalıştırma hatası: {exc}"
                    )
                    result_data = None

            serialized_result = self._serialize_tool_result(
                result_ok,
                result_message,
                result_data,
            )

            # Correct OpenAI tool-result protocol.
            self._last_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": serialized_result,
                }
            )

            self._append_note(
                f"[Araç: {tool_name}] {result_message}"
            )

            self.task_logged.emit(
                f"Araç çalıştırıldı: {tool_name} | "
                f"Başarılı: {result_ok}"
            )

        # Continue the same model turn using all tool results.
        self._start_worker()

    # ---------------------------------------------------------
    # Legacy JSON compatibility
    # ---------------------------------------------------------

    def _execute_legacy_action(
        self,
        action: dict[str, Any],
    ) -> tuple[bool, str, Any]:
        """Execute an older JSON action through the safe bridge."""

        action_name = action.get("action")

        if self.ide_bridge is not None:
            result = self.ide_bridge.execute_tool(
                action_name,
                {
                    key: value
                    for key, value in action.items()
                    if key != "action"
                },
            )

            return (
                bool(result.ok),
                str(result.message),
                result.data,
            )

        # Without IDEBridge, only read-only legacy actions are permitted.
        if action_name not in {
            "read_file",
            "list_files",
            "get_file_info",
        }:
            return (
                False,
                "Yazma işlemleri için IDEBridge ve onay sistemi gerekiyor.",
                None,
            )

        registry = AIToolRegistry(
            self.project_manager,
            self.backup_manager,
        )

        result = registry.execute_action(action)

        return (
            bool(result.ok),
            str(result.message),
            result.data,
        )

    def _continue_after_legacy_action(
        self,
        response: AIResponse,
        result_summary: str,
    ) -> None:
        """Continue a legacy text-action response."""

        if self._tool_rounds >= self.MAX_TOOL_ROUNDS:
            self._append_note(
                "Maksimum araç turu sınırına ulaşıldı."
            )
            self._finish_request()
            return

        self._tool_rounds += 1

        self._last_messages.append(
            {
                "role": "assistant",
                "content": response.content,
            }
        )

        self._last_messages.append(
            {
                "role": "user",
                "content": (
                    "Araç Sonucu:\n"
                    + result_summary
                    + "\n\nBu sonucu kullanarak göreve devam et."
                ),
            }
        )

        self._start_worker()

    def _handle_legacy_json_action(
        self,
        response: AIResponse,
    ) -> bool:
        """Handle old JSON-in-text actions.

        Returns True when the response has been handled.
        """

        action = AIToolRegistry.parse_json_action(
            response.content
        )

        if action is None:
            return False

        action_name = action.get("action")
        path = str(action.get("path", ""))

        read_only = {
            "read_file",
            "list_files",
            "get_file_info",
        }

        if action_name in read_only:
            ok, message, data = self._execute_legacy_action(
                action
            )

            self._append_note(
                f"[Eski araç çağrısı: {action_name}] {message}"
            )

            summary = self._serialize_tool_result(
                ok,
                message,
                data,
            )

            self._continue_after_legacy_action(
                response,
                (
                    f"Araç: {action_name}\n"
                    f"Yol: {path}\n"
                    f"Sonuç: {summary}"
                ),
            )

            return True

        if action_name == "create_folder":
            # Never bypass the IDEBridge approval system.
            if self.ide_bridge is None:
                self._append_error(
                    "Klasör oluşturmak için IDEBridge gerekli."
                )
                self._finish_request()
                return True

            ok, message, data = self._execute_legacy_action(
                action
            )

            self._append_note(
                f"[Klasör oluşturma] {message}"
            )

            if ok:
                self.plan_applied.emit()

            self._finish_request()
            return True

        if action_name in {
            "create_file",
            "edit_file",
            "delete_file",
        }:
            mapped = (
                "create"
                if action_name == "create_file"
                else (
                    "delete"
                    if action_name == "delete_file"
                    else "modify"
                )
            )

            plan = ChangePlan(
                summary=f"{action_name}: {path}",
                actions=[
                    PlannedAction(
                        action=mapped,
                        path=path,
                        content=str(action.get("content", "")),
                        description=action_name,
                    )
                ],
            )

            self._propose_plan(plan)

            return True

        return False

    # ---------------------------------------------------------
    # ChangePlan processing
    # ---------------------------------------------------------

    def _execute_plan_read(
        self,
        action: PlannedAction,
    ) -> tuple[bool, str, Any]:
        action_name = action.action.lower()
        path = action.path or "."

        if self.ide_bridge is not None:
            result = self.ide_bridge.execute_tool(
                action_name,
                {"path": path},
            )

            return (
                bool(result.ok),
                str(result.message),
                result.data,
            )

        registry = AIToolRegistry(
            self.project_manager,
            self.backup_manager,
        )

        result = registry.execute_action(
            {
                "action": action_name,
                "path": path,
            }
        )

        return (
            bool(result.ok),
            str(result.message),
            result.data,
        )

    def _handle_change_plan(
        self,
        plan: ChangePlan,
        response: AIResponse,
    ) -> bool:
        """Execute read-only plan steps and propose write steps.

        Returns True when the plan was handled.
        """

        read_only_names = {
            "list_files",
            "read_file",
            "get_file_info",
        }

        read_actions = [
            action
            for action in plan.actions
            if action.action.lower() in read_only_names
        ]

        write_actions = [
            action
            for action in plan.actions
            if action.action.lower() not in read_only_names
        ]

        if read_actions:
            results_summary: list[str] = []

            for action in read_actions:
                ok, message, data = self._execute_plan_read(
                    action
                )

                preview = (
                    str(data)[:3000]
                    if data is not None
                    else message
                )

                results_summary.append(
                    f"[{action.action} {action.path}] "
                    f"ok={ok}: {preview}"
                )

                self._append_note(
                    f"[Plan aracı: {action.action}] {message}"
                )

            if not write_actions:
                if self._tool_rounds >= self.MAX_TOOL_ROUNDS:
                    self._append_note(
                        "Maksimum araç turu sınırına ulaşıldı."
                    )
                    self._finish_request()
                    return True

                self._tool_rounds += 1

                self._last_messages.append(
                    {
                        "role": "assistant",
                        "content": response.content,
                    }
                )

                self._last_messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Plan Araç Sonuçları:\n"
                            + "\n".join(results_summary)
                            + "\n\nBu sonuçları kullanarak devam et."
                        ),
                    }
                )

                self._start_worker()
                return True

            plan.actions = write_actions

        if self.chk_thinker.isChecked():
            issues = self.thinker.validate_python_blocks(
                response.content
            )

            if issues:
                self._append_note(
                    "CustomThinker Uyarıları: "
                    + "; ".join(issues)
                )

        if not plan.actions:
            self._append_note(
                "Plan uygulanacak bir işlem içermiyor."
            )
            self._finish_request()
            return True

        self._propose_plan(plan)

        return True

    def _read_existing_for_diff(
        self,
        relative_path: str,
    ) -> str:
        """Read an existing project file for the DiffViewer preview."""

        root = self.project_manager.project_root

        if root is None:
            return ""

        try:
            resolved_root = Path(root).resolve()
            target = (resolved_root / relative_path).resolve()

            if not target.is_relative_to(resolved_root):
                return ""

            if not target.is_file():
                return ""

            return target.read_text(
                encoding="utf-8",
                errors="replace",
            )

        except (OSError, ValueError):
            return ""

    def _propose_plan(
        self,
        plan: ChangePlan,
    ) -> None:
        """Show a proposed plan through the existing DiffViewer signal."""

        self.pending_plan = plan

        diffs: list[tuple[str, str, str]] = []

        for action in plan.actions:
            old_text = self._read_existing_for_diff(
                action.path
            )

            diffs.append(
                (
                    action.path,
                    old_text,
                    action.content or "",
                )
            )

        self.plan_proposed.emit(
            plan,
            diffs,
        )

        self._append_note(
            f"Değişiklik planı hazır: {len(plan.actions)} işlem. "
            "Onayınızı bekliyor."
        )

        self.task_logged.emit(
            f"Değişiklik planı oluşturuldu: {len(plan.actions)} işlem"
        )

        self._finish_request()

    # ---------------------------------------------------------
    # Main AI response handler
    # ---------------------------------------------------------

    def _on_ai_success(
        self,
        response: AIResponse,
    ) -> None:
        """Handle a completed model response."""

        self.token_snapshot.input_tokens = (
            response.prompt_tokens
            or self.token_snapshot.input_tokens
        )

        self.token_snapshot.output_tokens = (
            response.completion_tokens
        )

        self.status_label.setText(
            self.token_snapshot.format_monitor_text()
        )

        # Display response text.
        if response.content:
            if not self._stream_started:
                self._append_message(
                    "AI",
                    response.content,
                )
            else:
                self._end_stream_line()

            self._save_assistant_message(
                response.content
            )

        elif self._stream_started:
            self._end_stream_line()

        self.task_logged.emit(
            f"AI yanıtı tamamlandı ({response.total_tokens} token)"
        )

        # 1. Native OpenAI-compatible tool calls have priority.
        if response.tool_calls:
            self._handle_native_tool_calls(
                response
            )
            return

        # 2. Parse the existing ChangePlan format.
        plan = extract_change_plan(
            response.content
        )

        if plan is not None:
            self._handle_change_plan(
                plan,
                response,
            )
            return

        # 3. Backward compatibility for old JSON actions.
        if self._handle_legacy_json_action(response):
            return

        # 4. Ordinary text response.
        self._finish_request()

    # ---------------------------------------------------------
    # Request completion and cancellation
    # ---------------------------------------------------------

    def _finish_request(self) -> None:
        self.btn_send.setEnabled(True)
        self.btn_stop.setEnabled(False)

        self._stream_started = False

    def _on_stop(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()

            self.status_label.setText(
                "Üretim durduruluyor..."
            )

            self.btn_stop.setEnabled(False)

    def _on_ai_cancelled(self) -> None:
        self._finish_request()

        self._append_note(
            "AI isteği kullanıcı tarafından durduruldu."
        )

        self.task_logged.emit(
            "AI isteği durduruldu."
        )

    def _on_ai_error(self, error: str) -> None:
        self._finish_request()

        self.status_label.setText(
            "Hata oluştu"
        )

        self._append_error(error)

        self.task_logged.emit(
            f"Hata: {error}"
        )

    # ---------------------------------------------------------
    # ChangePlan approval
    # ---------------------------------------------------------

    def approve_pending_plan(self) -> None:
        if (
            self.pending_plan is None
            or self.backup_manager is None
        ):
            return

        try:
            logs = apply_change_plan(
                self.pending_plan,
                self.project_manager,
                self.backup_manager,
            )

            for line in logs:
                if self.history_logger:
                    self.history_logger(line)

            self._append_note(
                f"Plan Uygulandı: {len(logs)} işlem tamamlandı."
            )

            self.task_logged.emit(
                f"Plan uygulandı: {len(logs)} işlem"
            )

            self.pending_plan = None

            self.plan_applied.emit()

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Plan Uygulama Hatası",
                str(exc),
            )

    def reject_pending_plan(self) -> None:
        self.pending_plan = None

        self._append_note(
            "Plan kullanıcı tarafından reddedildi."
        )

    # ---------------------------------------------------------
    # Undo and clear
    # ---------------------------------------------------------

    def _on_undo(self) -> None:
        if self.backup_manager is None:
            return

        ok, message = (
            self.backup_manager.undo_last_batch()
        )

        if ok and self.history_logger:
            self.history_logger(message)

        if ok:
            self.plan_applied.emit()

        QMessageBox.information(
            self,
            "Geri Alma",
            message,
        )

    def _on_clear_chat(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()

        self.chat_view.clear()

        self.pending_plan = None
        self._last_messages.clear()
        self._tool_rounds = 0
        self._stream_started = False

        if (
            self.project_config is not None
            and self.project_manager.project_root is not None
        ):
            self.project_config.chat_history.clear()
            self._save_project_config()

        self.status_label.setText(
            "Hazır | Token: 0"
        )
