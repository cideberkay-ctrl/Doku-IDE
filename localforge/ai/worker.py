
"""Background QThread worker for streaming AI and native tool calls."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QThread, Signal

from localforge.ai.client import (
    AIClientError,
    AIResponse,
    LocalAIClient,
)
from localforge.core.config import AIConfig


class AIWorker(QThread):
    """Runs one model request in a background thread."""

    token_received = Signal(str)
    finished_ok = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        ai_config: AIConfig,
        messages: list[dict[str, Any]],
        base_url: str | None = None,
        parent=None,
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> None:
        super().__init__(parent)

        self.ai_config = ai_config
        self.messages = messages
        self.base_url = base_url

        self.tools = tools
        self.tool_choice = tool_choice

        self._stop_requested = False

    def request_stop(self) -> None:
        """Request cooperative cancellation of the current model request."""
        self._stop_requested = True

    def run(self) -> None:
        try:
            client = LocalAIClient(
                self.ai_config,
                base_url=self.base_url,
            )

            response: AIResponse = client.chat_stream(
                self.messages,
                on_token=self.token_received.emit,
                should_stop=lambda: self._stop_requested,
                tools=self.tools,
                tool_choice=self.tool_choice,
            )

            if self._stop_requested:
                self.cancelled.emit()
                return

            self.finished_ok.emit(response)

        except AIClientError as exc:
            if self._stop_requested:
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc))

        except Exception as exc:
            if self._stop_requested:
                self.cancelled.emit()
            else:
                self.failed.emit(
                    f"Beklenmeyen AI hatası: {exc}"
                )
