"""Right Panel: Streaming AI Chat Assistant with Agent and ChangePlan support."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from localforge.ai.client import AIResponse
from localforge.ai.planner import (
    ChangePlan,
    PlannedAction,
    SYSTEM_PROMPT,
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
from localforge.core.language_manager import LanguageManager
from localforge.ui.markdown_chat_view import MarkdownChatView


class AIChatPanel(QWidget):
    """AI chat panel with real tool calling and user-approved changes."""

    MAX_TOOL_ROUNDS = 8
    MAX_TOOL_RESULT_CHARS = 12_000
    HISTORY_LIMIT = 20

    plan_applied = Signal()
    plan_proposed = Signal(object, list)
    thinker_updated = Signal(str)
    task_logged = Signal(str)
    action_preview_requested = Signal(int)

    def __init__(
        self,
        config_manager: ConfigManager,
        project_manager: ProjectManager,
        parent=None,
        server_manager: LlamaServerManager | None = None,
        icon_manager: IconManager | None = None,
        ide_bridge=None,
        language_manager: LanguageManager | None = None,
    ) -> None:
        super().__init__(parent)

        self.config_manager = config_manager
        self.project_manager = project_manager
        self.server_manager = server_manager
        self.icon_manager = icon_manager
        self.ide_bridge = ide_bridge
        self.language_manager = language_manager

        self.thinker = CustomThinker()

        self.project_config: ProjectConfig | None = None
        self.backup_manager: BackupManager | None = None
        self.pending_plan: ChangePlan | None = None
        self._pending_native_calls: list[dict[str, Any]] = []
        self._pending_native_results: dict[str, tuple[bool, str, Any]] = {}
        self._pending_native_action_ids: dict[int, str] = {}
        self._review_action_states: list[str] = []
        self._tool_result_status: dict[str, tuple[bool, str]] = {}

        self.worker: AIWorker | None = None

        self.active_file_provider = None
        self.history_logger = None

        self._stream_started = False
        self._stream_buffer = ""
        self._last_messages: list[dict[str, Any]] = []
        self._tool_rounds = 0
        self._last_tool_round_signature = ""
        self._repeated_tool_rounds = 0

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
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    # ---------------------------------------------------------
    # UI
    # ---------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.header = QLabel("YAPAY ZEKA ASİSTANI (llama-server)")
        self.header.setObjectName("panelHeader")
        layout.addWidget(self.header)

        self.model_selector = None

        self.status_label = QLabel("Hazır | Token: 0")
        layout.addWidget(self.status_label)

        self.chk_thinker = QCheckBox(
            "CustomThinker Planlama Katmanı Aktif"
        )
        self.chk_thinker.setChecked(True)
        layout.addWidget(self.chk_thinker)

        self.chat_view = MarkdownChatView(
            self,
            language_manager=self.language_manager,
        )
        self.chat_view.link_activated.connect(self._on_action_card_link)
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

    def set_model_selector(self, selector: QWidget) -> None:
        """Place model controls inside the AI workspace."""
        self.layout().insertWidget(1, selector)

    # ---------------------------------------------------------
    # Chat display helpers
    # ---------------------------------------------------------

    def _append_message(
        self,
        role: str,
        content: str,
    ) -> None:
        visible = self._visible_message(content) if role == "AI" else content
        if visible:
            self.chat_view.append_message(role, visible)

    def _visible_message(self, content: str) -> str:
        return self._sanitize_unverified_file_claims(
            self._visible_ai_text(content)
        )

    def _sanitize_unverified_file_claims(self, content: str) -> str:
        """Hide success claims unless a matching tool result verified them."""
        success_terms = (
            r"successfully|created|edited|updated|saved|written|generated|"
            r"deleted|moved|renamed|başarıyla|oluşturuldu|düzenlendi|"
            r"güncellendi|kaydedildi|yazıldı|silindi|taşındı|yeniden adlandırıldı"
        )
        success_pattern = re.compile(success_terms, re.IGNORECASE)
        file_path_pattern = re.compile(
            r"(?<![\w])(?:[\w.-]+[\\/])*[\w.-]+\.[A-Za-z0-9_-]{1,10}"
        )
        visible_lines: list[str] = []
        for line in content.splitlines():
            if not success_pattern.search(line):
                visible_lines.append(line)
                continue

            claimed_paths = file_path_pattern.findall(line)
            if not claimed_paths:
                visible_lines.append(self._tr("unverified_file_claim"))
                continue

            verified_messages: list[str] = []
            failed_message = ""
            for claimed_path in claimed_paths:
                normalized = claimed_path.replace("\\", "/").casefold()
                match = next(
                    (
                        (path, status)
                        for path, status in self._tool_result_status.items()
                        if normalized == path.replace("\\", "/").casefold()
                        or normalized.endswith(
                            "/" + path.replace("\\", "/").casefold()
                        )
                    ),
                    None,
                )
                if match is None:
                    failed_message = self._tr("unverified_file_claim")
                    break
                _, (ok, result_message) = match
                if not ok:
                    failed_message = result_message
                    break
                verified_messages.append(result_message)

            if failed_message:
                visible_lines.append(failed_message)
            elif verified_messages:
                visible_lines.append(line)
            else:
                visible_lines.append(self._tr("unverified_file_claim"))

        return "\n".join(visible_lines).strip()

    def _append_note(self, content: str) -> None:
        self.chat_view.append_note(content)

    def _append_error(self, content: str) -> None:
        self.chat_view.append_error(content)

    @staticmethod
    def _visible_ai_text(content: str) -> str:
        """Hide plan and legacy action payloads from user-facing chat."""
        plan_marker = "```localforge-plan"
        lower_content = content.lower()
        marker_start = lower_content.find(plan_marker)
        plan_end = (
            lower_content.find("```", marker_start + len(plan_marker))
            if marker_start >= 0
            else -1
        )
        visible = re.sub(
            r"```localforge-plan\b[\s\S]*?(?:```|$)",
            "",
            content,
            flags=re.IGNORECASE,
        )
        if marker_start >= 0 and plan_end < 0:
            visible = visible[:marker_start]

        # While streaming, withhold a trailing prefix that could become a plan
        # fence on the next token rather than briefly displaying protocol text.
        lower_visible = visible.lower()
        for marker in (plan_marker,):
            for length in range(min(len(marker) - 1, len(lower_visible)), 0, -1):
                if lower_visible.endswith(marker[:length]):
                    visible = visible[:-length]
                    break

        decoder = json.JSONDecoder()
        cursor = 0
        spans: list[tuple[int, int]] = []
        while cursor < len(visible):
            start = visible.find("{", cursor)
            if start < 0:
                break
            try:
                parsed, end = decoder.raw_decode(visible[start:])
            except json.JSONDecodeError:
                fragment = visible[start:]
                if (
                    '"action"' in fragment.lower()
                    and any(
                        f'"{action}"' in fragment.lower()
                        for action in AIToolRegistry.ALLOWED_ACTIONS
                    )
                ):
                    visible = visible[:start]
                    break
                cursor = start + 1
                continue
            if (
                isinstance(parsed, dict)
                and parsed.get("action") in AIToolRegistry.ALLOWED_ACTIONS
            ):
                spans.append((start, start + end))
                cursor = start + end
            else:
                cursor = start + 1
        for start, end in reversed(spans):
            visible = visible[:start] + visible[end:]
        return visible.strip()

    @staticmethod
    def _tool_args_for_action(action: PlannedAction) -> dict[str, Any]:
        args: dict[str, Any] = {"path": action.path}
        if action.action in {"create_file", "edit_file"}:
            args["content"] = action.content
        if action.action == "create_file":
            args["overwrite"] = action.overwrite
        if action.action == "move_file":
            args["destination"] = action.destination
        return args

    @staticmethod
    def _diff_counts(old_text: str, new_text: str) -> tuple[int, int]:
        import difflib
        additions = deletions = 0
        for line in difflib.ndiff(old_text.splitlines(), new_text.splitlines()):
            if line.startswith("+ "):
                additions += 1
            elif line.startswith("- "):
                deletions += 1
        return additions, deletions

    def _on_action_card_link(self, url: str) -> None:
        prefix = "localforge-action:"
        if not url.startswith(prefix) or self.pending_plan is None:
            return
        command = url[len(prefix):]
        if command == "approve-all":
            self.approve_pending_plan()
        elif command == "reject-all":
            self.reject_pending_plan()
        else:
            parts = command.split(":", 1)
            if len(parts) != 2 or not parts[1].isdigit():
                return
            operation, index_text = parts
            index = int(index_text)
            if operation == "preview":
                self.action_preview_requested.emit(index)
            elif operation == "approve":
                self.approve_pending_action(index)
            elif operation == "reject":
                self.reject_pending_action(index)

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
            self._tr("ai_approval_intro") + "\n\n"
            f"{self._tr('ai_action_label')}: {tool_name}\n"
            f"{self._tr('ai_path_label')}: {path}\n"
        )

        if isinstance(content, str) and content:
            preview = content[:1200]

            message += (
                "\n" + self._tr("ai_content_preview") + "\n"
                "--------------------\n"
                f"{preview}\n"
                "--------------------\n"
            )

            if len(content) > len(preview):
                message += "\n" + self._tr("ai_preview_truncated") + "\n"

            message += "\n" + self._tr("ai_approval_question")

        result = QMessageBox.question(
            self,
            self._tr("ai_approval_title"),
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

        if self.pending_plan is not None:
            self._append_note(self._tr("finish_review_before_sending"))
            return

        if self.worker is not None and self.worker.isRunning():
            return

        if (
            self.server_manager is not None
            and not self.server_manager.is_running()
        ):
            QMessageBox.warning(
                self,
                self._tr("ai_model_missing_title"),
                self._tr("ai_model_missing_detail"),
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
                self.token_snapshot.format_monitor_text(self._language())
            )

        except Exception as exc:
            self._append_error(
                self._tr("ai_request_failed", error=exc)
            )
            return

        self._last_messages = messages
        self._tool_rounds = 0
        self._last_tool_round_signature = ""
        self._repeated_tool_rounds = 0
        self._tool_result_status.clear()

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
        self._stream_started = True
        self._stream_buffer += token
        # A partial plan/action is protocol output, not assistant prose. Keep
        # it hidden while streaming and only reveal the sanitized final text.
        lower = self._stream_buffer.lower()
        visible = self._visible_message(self._stream_buffer)
        self.chat_view.update_stream(visible, "AI")

    def _end_stream_line(self) -> None:
        self.chat_view.finish_stream()
        self._stream_buffer = ""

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
        seen_call_ids: set[str] = set()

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

            if call_id in seen_call_ids:
                self._append_error(
                    "Araç çağrısında yinelenen tool_call_id var; yinelenen çağrı çalıştırılmadı."
                )
                continue
            seen_call_ids.add(call_id)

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

        signature = json.dumps(
            [
                {
                    "name": call.get("function", {}).get("name"),
                    "arguments": self._parse_tool_arguments(call),
                }
                for call in valid_calls
            ],
            sort_keys=True,
            ensure_ascii=False,
        )
        if signature == self._last_tool_round_signature:
            self._repeated_tool_rounds += 1
        else:
            self._last_tool_round_signature = signature
            self._repeated_tool_rounds = 0
        if self._repeated_tool_rounds >= 2:
            self._append_note(
                "Aynı araç çağrıları art arda yinelendi. Olası döngü güvenlik için durduruldu."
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
            pending_call = {
                "call_id": call_id,
                "name": tool_name,
                "arguments": self._parse_tool_arguments(call) or {},
                "action_index": None,
            }
            self._pending_native_calls.append(pending_call)

            arguments = self._parse_tool_arguments(call)

            if arguments is None:
                result_ok = False
                result_message = (
                    "Araç argümanları geçerli bir JSON nesnesi değil."
                )
                result_data = None

            else:
                try:
                    validation = self.ide_bridge.validate_tool_call(
                        tool_name,
                        arguments,
                    )
                    result_ok = bool(validation.ok)
                    result_message = str(validation.message)
                    result_data = None

                    if result_ok and tool_name in AIToolRegistry.MUTATING_ACTIONS:
                        action = self._planned_action(tool_name, arguments)
                        if action is None:
                            result_ok = False
                            result_message = "Araç işlemi güvenli inceleme biçimine dönüştürülemedi."
                        else:
                            if self.pending_plan is None:
                                self.pending_plan = ChangePlan(
                                    summary=self._tr("native_change_summary")
                                )
                            action_index = len(self.pending_plan.actions)
                            self.pending_plan.actions.append(action)
                            pending_call["action_index"] = action_index
                    elif result_ok:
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

            self._pending_native_results[call_id] = (
                result_ok,
                result_message,
                result_data,
            )

            if tool_name not in AIToolRegistry.MUTATING_ACTIONS or not result_ok:
                self._append_note(f"{self._tr('tool_status')}: {result_message}")

            self.task_logged.emit(
                f"Araç çalıştırıldı: {tool_name} | "
                f"Başarılı: {result_ok}"
            )

        if self.pending_plan is not None and any(
            call["action_index"] is not None
            for call in self._pending_native_calls
        ):
            self._propose_plan(self.pending_plan)
            return

        self._complete_native_tool_round()

    @staticmethod
    def _planned_action(
        name: str,
        arguments: dict[str, Any],
    ) -> PlannedAction | None:
        path = arguments.get("path")
        if not isinstance(path, str) or not path.strip():
            return None
        if name in {"create_file", "edit_file"}:
            content = arguments.get("content")
            if not isinstance(content, str):
                return None
            return PlannedAction(
                action=name,
                path=path,
                content=content,
                overwrite=arguments.get("overwrite") is True,
            )
        if name == "move_file":
            destination = arguments.get("destination")
            if not isinstance(destination, str) or not destination.strip():
                return None
            return PlannedAction(
                action=name,
                path=path,
                destination=destination,
            )
        if name in {"delete_file", "create_folder"}:
            return PlannedAction(action=name, path=path)
        return None

    def _complete_native_tool_round(self) -> None:
        for call in self._pending_native_calls:
            call_id = call["call_id"]
            ok, message, data = self._pending_native_results.get(
                call_id,
                (False, "Araç sonucu alınamadı.", None),
            )
            self._last_messages.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": self._serialize_tool_result(ok, message, data),
            })
        self._pending_native_calls.clear()
        self._pending_native_results.clear()
        self._pending_native_action_ids.clear()
        self._start_worker()

    def approve_pending_action(self, index: int) -> None:
        if (
            self.pending_plan is None
            or self.ide_bridge is None
            or index < 0
            or index >= len(self.pending_plan.actions)
            or self._review_action_states[index] != "pending"
        ):
            return
        action = self.pending_plan.actions[index]
        result = self.ide_bridge.execute_approved_tool(
            action.action,
            self._tool_args_for_action(action),
        )
        self._review_action_states[index] = "completed" if result.ok else "failed"
        self._tool_result_status[action.path] = (bool(result.ok), str(result.message))
        if action.destination:
            self._tool_result_status[action.destination] = (
                bool(result.ok), str(result.message)
            )
        self.chat_view.update_action_card(
            str(index),
            self._tr("completed") if result.ok else self._tr("failed"),
            pending=False,
        )
        if result.ok:
            self.task_logged.emit(f"AI değişikliği uygulandı: {action.path}")
            self.plan_applied.emit()
        else:
            self._append_error(result.message)
            self.task_logged.emit(f"AI değişikliği başarısız: {action.path}")
        self._resolve_native_action(index, bool(result.ok), str(result.message), result.data)
        self._finish_review_if_done()

    def reject_pending_action(self, index: int) -> None:
        if (
            self.pending_plan is None
            or index < 0
            or index >= len(self.pending_plan.actions)
            or self._review_action_states[index] != "pending"
        ):
            return
        action = self.pending_plan.actions[index]
        message = self._tr("action_rejected")
        self._review_action_states[index] = "rejected"
        self.chat_view.update_action_card(
            str(index), message, pending=False
        )
        self._resolve_native_action(index, False, message, None)
        self.task_logged.emit(f"AI değişikliği reddedildi: {action.path}")
        self._finish_review_if_done()

    def _resolve_native_action(
        self,
        index: int,
        ok: bool,
        message: str,
        data: Any,
    ) -> None:
        for call in self._pending_native_calls:
            if call.get("action_index") == index:
                self._pending_native_results[call["call_id"]] = (
                    ok, message, data
                )

    def _finish_review_if_done(self) -> None:
        if self.pending_plan is None or any(
            state == "pending" for state in self._review_action_states
        ):
            return
        self.pending_plan = None
        self.status_label.setText(self._tr("completed"))
        self.btn_send.setEnabled(True)
        if self._pending_native_calls:
            self._complete_native_tool_round()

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

        if action_name in AIToolRegistry.MUTATING_ACTIONS:
            if self.ide_bridge is None:
                self._append_error(
                    "Yazma işlemi için güvenli IDEBridge gerekli."
                )
                self._finish_request()
                return True
            validation = self.ide_bridge.validate_tool_call(
                action_name,
                {key: value for key, value in action.items() if key != "action"},
            )
            if not validation.ok:
                self._append_error(validation.message)
                self._finish_request()
                return True
            planned = self._planned_action(
                action_name,
                {key: value for key, value in action.items() if key != "action"},
            )
            if planned is None:
                self._append_error("İşlem güvenli inceleme biçimine dönüştürülemedi.")
                self._finish_request()
                return True
            self._propose_plan(ChangePlan(
                summary=f"{action_name}: {path}",
                actions=[planned],
            ))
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
        """Validate and expose one plan through the existing review UI."""
        if self.ide_bridge is None:
            self._append_error(self._tr("safe_bridge_required"))
            self._finish_request()
            return
        if not plan.actions:
            self._append_note(self._tr("no_actions_to_review"))
            self._finish_request()
            return

        review_files: list[dict[str, Any]] = []
        for action in plan.actions:
            arguments = self._tool_args_for_action(action)
            validation = self.ide_bridge.validate_tool_call(
                action.action,
                arguments,
            )
            if not validation.ok:
                self._append_error(f"{action.path}: {validation.message}")
                self._finish_request()
                return
            old_text = self._read_existing_for_diff(action.path)
            if action.action in {"create_file", "edit_file"}:
                new_text = action.content
            elif action.action == "move_file":
                new_text = old_text
            else:
                new_text = ""
            review_files.append({
                "path": action.path,
                "old_text": old_text,
                "new_text": new_text,
                "action": action.action,
                "destination": action.destination,
            })

        self.pending_plan = plan
        self._review_action_states = ["pending"] * len(plan.actions)
        self.plan_proposed.emit(plan, review_files)

        counts = [
            self._diff_counts(item["old_text"], item["new_text"])
            for item in review_files
        ]
        additions = sum(item[0] for item in counts)
        deletions = sum(item[1] for item in counts)
        self.chat_view.append_action_group(
            self._tr("ai_proposed_changes"),
            self._tr(
                "files_and_totals",
                count=len(plan.actions),
                additions=additions,
                deletions=deletions,
            ),
            "localforge-action:approve-all",
            "localforge-action:reject-all",
            labels={
                "approve": self._tr("approve_all"),
                "reject": self._tr("reject_all"),
            },
        )
        for index, (action, review, delta) in enumerate(
            zip(plan.actions, review_files, counts)
        ):
            self.chat_view.append_action_card({
                "id": str(index),
                "action": action.action,
                "title": self._tr(action.action).upper(),
                "path": action.path,
                "new_path": action.destination,
                "additions": delta[0],
                "deletions": delta[1],
                "show_stats": action.action != "create_folder",
                "status": self._tr("waiting_for_approval"),
                "labels": {
                    "preview": self._tr("preview_changes"),
                    "approve": self._tr("approve"),
                    "reject": self._tr("reject"),
                },
            })

        self.status_label.setText(self._tr("waiting_for_approval"))
        self._append_note(self._tr("approval_required_note"))
        self.task_logged.emit(
            f"Değişiklik planı oluşturuldu: {len(plan.actions)} işlem"
        )
        self._finish_request()
        self.btn_send.setEnabled(False)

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
            self.token_snapshot.format_monitor_text(self._language())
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
                self._tr("ai_stopping")
            )

            self.btn_stop.setEnabled(False)

    def _on_ai_cancelled(self) -> None:
        self._finish_request()

        self._append_note(
            self._tr("ai_cancelled")
        )

        self.task_logged.emit(
            self._tr("ai_request_stopped")
        )

    def _on_ai_error(self, error: str) -> None:
        self._finish_request()

        self.status_label.setText(
            self._tr("ai_error_status")
        )

        self._append_error(error)

        self.task_logged.emit(
            f"Hata: {error}"
        )

    # ---------------------------------------------------------
    # ChangePlan approval
    # ---------------------------------------------------------

    def approve_pending_plan(self) -> None:
        if self.pending_plan is None:
            return
        for index in range(len(self.pending_plan.actions)):
            self.approve_pending_action(index)

    def reject_pending_plan(self) -> None:
        if self.pending_plan is None:
            return
        for index in range(len(self.pending_plan.actions)):
            self.reject_pending_action(index)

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
            self._tr("undo_title"),
            message,
        )

    def _on_clear_chat(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()

        self.chat_view.clear()

        self.pending_plan = None
        self._pending_native_calls.clear()
        self._pending_native_results.clear()
        self._pending_native_action_ids.clear()
        self._review_action_states.clear()
        self._tool_result_status.clear()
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
            self._tr("ai_ready_tokens")
        )

    def _tr(self, key: str, **values) -> str:
        return self.language_manager.tr(key, **values) if self.language_manager is not None else key.replace("_", " ").title()

    def _language(self) -> str:
        return self.language_manager.language if self.language_manager is not None else "en"

    def _retranslate(self, *_args) -> None:
        if not hasattr(self, "header"):
            return
        self.header.setText(self._tr("ai_assistant"))
        if self.token_snapshot.input_tokens == 0 and self.token_snapshot.output_tokens == 0:
            self.status_label.setText(self._tr("ai_ready_tokens"))
        self.chk_thinker.setText(self._tr("thinker") + " " + ("Planning Layer Active" if self.language_manager and self.language_manager.language == "en" else "Planlama Katmanı Aktif"))
        self.btn_new_chat.setText(self._tr("new_chat"))
        self.btn_undo.setText(self._tr("undo_change"))
        self.btn_clear.setText(self._tr("clear"))
        self.prompt_input.setPlaceholderText(self._tr("prompt_placeholder"))
        self.btn_send.setText(self._tr("send"))
        self.btn_stop.setText(self._tr("stop"))
        self.chat_view.refresh_language()
