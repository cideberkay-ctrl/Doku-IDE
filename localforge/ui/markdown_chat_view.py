"""Markdown-aware chat transcript and compact visual operation cards."""

from __future__ import annotations

import html
import re
from typing import Any

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtWidgets import QApplication, QTextBrowser


_FENCE_RE = re.compile(r"```([^\n`]*)\n?(.*?)```", re.DOTALL)
_TOKEN_RE = re.compile(
    r"(?P<comment>#[^\n]*|//[^\n]*|/\*.*?\*/)|"
    r"(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
    r"(?P<number>\b\d+(?:\.\d+)?\b)|"
    r"(?P<keyword>\b(?:and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield|const|let|var|function|new|public|private|static|void|int|string|bool|return|export|default|import)\b)"
    , re.DOTALL
)


def _body_html(document: QTextDocument) -> str:
    match = re.search(r"<body[^>]*>(.*?)</body>", document.toHtml(), re.DOTALL | re.IGNORECASE)
    return match.group(1) if match else document.toHtml()


def _markdown_fragment(markdown: str) -> str:
    document = QTextDocument()
    document.setMarkdown(markdown)
    return _body_html(document)


def _highlight_code(code: str, language: str) -> str:
    escaped = html.escape(code, quote=False)
    pieces: list[str] = []
    previous = 0
    for match in _TOKEN_RE.finditer(escaped):
        pieces.append(escaped[previous:match.start()])
        kind = match.lastgroup or "plain"
        pieces.append(f'<span class="tok-{kind}">{match.group(0)}</span>')
        previous = match.end()
    pieces.append(escaped[previous:])
    return "".join(pieces)


def render_markdown(markdown: str, copy_label: str = "Copy code") -> tuple[str, list[str]]:
    """Render Markdown using Qt's GFM renderer and decorate fenced code blocks."""
    chunks: list[str] = []
    code_blocks: list[str] = []
    previous = 0

    for match in _FENCE_RE.finditer(markdown):
        if match.start() > previous:
            chunks.append(_markdown_fragment(markdown[previous:match.start()]))
        language = match.group(1).strip() or "code"
        code = match.group(2).rstrip("\n")
        code_index = len(code_blocks)
        code_blocks.append(code)
        lines = _highlight_code(code, language).split("\n")
        numbered = "".join(
            f'<div class="code-line"><span class="line-number">{index}</span><span class="code-text">{line or " "}</span></div>'
            for index, line in enumerate(lines, start=1)
        )
        chunks.append(
            '<div class="code-card">'
            '<div class="code-toolbar">'
            f'<span class="code-language">{html.escape(language)}</span>'
            f'<a class="copy-code" href="localforge-copy:{code_index}">{html.escape(copy_label)}</a>'
            '</div>'
            f'<div class="code-body">{numbered}</div>'
            '</div>'
        )
        previous = match.end()

    if previous < len(markdown):
        chunks.append(_markdown_fragment(markdown[previous:]))

    if not chunks:
        chunks.append(_markdown_fragment(markdown))
    return "".join(chunks), code_blocks


_BASE_CSS = """
<style>
body { background:#0B1120; color:#E6EDF7; font-family:'Segoe UI',sans-serif; font-size:10pt; margin:0; }
.message { margin:8px 4px 14px; padding:10px 12px; border:1px solid #26364D; border-radius:9px; background:#111C2E; }
.message-role { color:#38BDF8; font-weight:700; margin-bottom:6px; }
.message-body { color:#E6EDF7; }
h1,h2,h3,h4 { color:#E6EDF7; margin:9px 0 5px; }
p { margin:5px 0; }
blockquote { margin:6px 0; padding:4px 10px; border-left:3px solid #38BDF8; color:#AFC0D5; background:#0D1727; }
code { color:#8DDCFF; background:#0D1727; padding:1px 4px; border-radius:4px; font-family:Consolas,monospace; }
a { color:#55C8F3; }
table { border-collapse:collapse; margin:7px 0; }
th,td { border:1px solid #26364D; padding:5px 8px; }
th { background:#162238; }
.code-card { border:1px solid #26364D; border-radius:7px; background:#08111F; margin:7px 0; overflow:hidden; }
.code-toolbar { display:flex; justify-content:space-between; padding:5px 9px; color:#91A2B8; background:#111C2E; border-bottom:1px solid #26364D; font-size:9pt; }
.code-body { padding:7px 0; font-family:Consolas,monospace; white-space:pre; }
.code-line { display:flex; min-height:1.35em; }
.line-number { color:#61738B; min-width:34px; padding-right:8px; text-align:right; user-select:none; }
.code-text { color:#D6E1EF; }
.tok-keyword { color:#7DD3FC; font-weight:600; }
.tok-string { color:#A7DCA0; }
.tok-number { color:#D6A8FF; }
.tok-comment { color:#8395AA; font-style:italic; }
.note { color:#91A2B8; font-style:italic; margin:5px 8px 10px; }
.error { color:#F2A5AA; margin:5px 8px 10px; }
.action-group { border:1px solid #26364D; border-radius:8px; margin:10px 4px 6px; padding:9px 11px; background:#111C2E; }
.action-card { border:1px solid #26364D; border-left:3px solid #38BDF8; border-radius:8px; padding:9px 11px; margin:7px 4px; background:#111C2E; }
.action-card.create { border-left-color:#65D6A6; }
.action-card.delete { border-left-color:#D9828C; }
.action-card.rename { border-left-color:#A99AF3; }
.action-title { font-weight:700; }
.action-type { font-size:8pt; color:#91A2B8; letter-spacing:1px; }
.action-path { font-family:Consolas,monospace; color:#D6E1EF; overflow-wrap:anywhere; }
.action-stats { color:#91A2B8; margin:5px 0; }
.action-add { color:#8FD7B0; } .action-remove { color:#E39AA1; }
.action-warning { color:#DCA5A8; margin:5px 0; }
.action-status { color:#91A2B8; font-style:italic; margin-top:5px; }
.action-controls { margin-top:7px; }
.action-controls a { display:inline-block; text-decoration:none; padding:5px 9px; border:1px solid #34445C; border-radius:5px; margin-right:5px; color:#DDE8F5; background:#162238; }
.action-controls a.primary { background:#1A6078; border-color:#2486A7; color:#F3FBFF; }
.action-controls a.reject { color:#E5B0B4; }
.small { color:#91A2B8; font-size:9pt; }
</style>
"""


class MarkdownChatView(QTextBrowser):
    """A safe rich transcript with code-copy and app action links."""

    link_activated = Signal(str)

    def __init__(self, parent=None, language_manager=None) -> None:
        super().__init__(parent)
        self.language_manager = language_manager
        self.setObjectName("aiChatView")
        self.setReadOnly(True)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setFrameShape(self.Shape.NoFrame)
        self._entries: list[dict[str, Any]] = []
        self._stream_text = ""
        self._stream_role = "AI"
        self._code_blocks: list[str] = []
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(70)
        self._render_timer.timeout.connect(self._render)
        self.anchorClicked.connect(self._on_link)

    def clear(self) -> None:
        self._render_timer.stop()
        self._entries.clear()
        self._stream_text = ""
        self._code_blocks.clear()
        super().clear()

    def refresh_language(self) -> None:
        """Re-render existing transcript using the current UI language."""
        self._render()

    def append_message(self, role: str, content: str) -> None:
        self._entries.append({"kind": "markdown", "role": role, "content": content})
        self._render()

    def append_note(self, content: str) -> None:
        self._entries.append({"kind": "note", "content": content})
        self._render()

    def append_error(self, content: str) -> None:
        self._entries.append({"kind": "error", "content": content})
        self._render()

    def append_action_group(
        self,
        title: str,
        summary: str,
        approve_href: str,
        reject_href: str,
        labels: dict[str, str] | None = None,
    ) -> None:
        self._entries.append({
            "kind": "group", "title": title, "summary": summary,
            "approve_href": approve_href, "reject_href": reject_href,
            "labels": labels or {},
        })
        self._render()

    def append_action_card(self, card: dict[str, Any]) -> None:
        self._entries.append({"kind": "action", **card})
        self._render()

    def update_action_card(
        self,
        action_id: str,
        status: str,
        *,
        pending: bool,
    ) -> None:
        for entry in self._entries:
            if entry.get("kind") == "action" and str(entry.get("id")) == action_id:
                entry["status"] = status
                entry["pending"] = pending
        self._render()

    def update_stream(self, content: str, role: str = "AI") -> None:
        self._stream_text = content
        self._stream_role = role
        if not self._render_timer.isActive():
            self._render_timer.start()

    def finish_stream(self) -> None:
        self._render_timer.stop()
        if self._stream_text:
            self._entries.append({
                "kind": "markdown", "role": self._stream_role,
                "content": self._stream_text,
            })
        self._stream_text = ""
        self._render()

    def _render(self) -> None:
        pieces = [_BASE_CSS, "<body>"]
        self._code_blocks = []
        for entry in self._entries:
            pieces.append(self._entry_html(entry))
        if self._stream_text:
            pieces.append(self._message_html(self._stream_role, self._stream_text))
        pieces.append("</body>")
        self.setHtml("".join(pieces))
        self.moveCursor(self.textCursor().MoveOperation.End)
        self.ensureCursorVisible()

    def _entry_html(self, entry: dict[str, Any]) -> str:
        kind = entry.get("kind")
        if kind == "markdown":
            return self._message_html(str(entry.get("role", "AI")), str(entry.get("content", "")))
        if kind == "note":
            return f'<div class="note">{html.escape(str(entry.get("content", "")))}</div>'
        if kind == "error":
            return f'<div class="error">{html.escape(str(entry.get("content", "")))}</div>'
        if kind == "group":
            title = html.escape(str(entry.get("title", "")))
            summary = html.escape(str(entry.get("summary", "")))
            labels = entry.get("labels", {})
            return (
                '<div class="action-group">'
                f'<div class="action-title">{title}</div><div class="small">{summary}</div>'
                '<div class="action-controls">'
                f'<a class="primary" href="{html.escape(str(entry.get("approve_href", "")))}">{html.escape(str(labels.get("approve", "Approve All")))}</a>'
                f'<a class="reject" href="{html.escape(str(entry.get("reject_href", "")))}">{html.escape(str(labels.get("reject", "Reject All")))}</a>'
                '</div></div>'
            )
        if kind == "action":
            return self._action_html(entry)
        return ""

    def _message_html(self, role: str, content: str) -> str:
        body, blocks = render_markdown(content, self._tr("copy_code"))
        offset = len(self._code_blocks)
        self._code_blocks.extend(blocks)
        # Remap code-copy links when multiple Markdown entries are rendered.
        for index in range(len(blocks) - 1, -1, -1):
            body = body.replace(
                f"localforge-copy:{index}",
                f"localforge-copy:{offset + index}",
            )
        return (
            '<div class="message">'
            f'<div class="message-role">{html.escape(role)}</div>'
            f'<div class="message-body">{body}</div></div>'
        )

    def _action_html(self, card: dict[str, Any]) -> str:
        action = str(card.get("action", "edit_file"))
        path = html.escape(str(card.get("path", "")))
        title = html.escape(str(card.get("title", action.replace("_", " ").upper())))
        labels = card.get("labels", {})
        glyph = {"edit_file": "✎", "create_file": "+", "create_folder": "▱", "delete_file": "−", "move_file": "↗"}.get(action, "•")
        css_class = "delete" if action == "delete_file" else ("create" if action in {"create_file", "create_folder"} else ("rename" if action == "rename_file" else "edit"))
        stats = ""
        if card.get("show_stats", True):
            stats = (
                '<div class="action-stats">'
                f'<span class="action-add">+{int(card.get("additions", 0))}</span> '
                f'<span class="action-remove">−{int(card.get("deletions", 0))}</span>'
                '</div>'
            )
        warning = f'<div class="action-warning">{html.escape(self._tr("delete_action_warning"))}</div>' if action == "delete_file" else ""
        destination = ""
        if card.get("new_path"):
            destination = f'<div class="small">→ {html.escape(str(card["new_path"]))}</div>'
        status = html.escape(str(card.get("status", "Waiting for approval")))
        controls = ""
        if card.get("pending", True):
            ident = html.escape(str(card.get("id", "")))
            controls = (
                '<div class="action-controls">'
                f'<a href="localforge-action:preview:{ident}">{html.escape(str(labels.get("preview", "Preview")))}</a>'
                f'<a class="primary" href="localforge-action:approve:{ident}">{html.escape(str(labels.get("approve", "Approve")))}</a>'
                f'<a class="reject" href="localforge-action:reject:{ident}">{html.escape(str(labels.get("reject", "Reject")))}</a>'
                '</div>'
            )
        return (
            f'<div class="action-card {css_class}">'
            f'<div class="action-type">{glyph} &nbsp; {title}</div>'
            f'<div class="action-path">{path}</div>{destination}{stats}{warning}'
            f'{controls}<div class="action-status">{status}</div></div>'
        )

    def _on_link(self, url: QUrl) -> None:
        scheme = url.scheme().lower()
        if scheme == "localforge-copy":
            try:
                code = self._code_blocks[int(url.path() or url.host())]
            except (ValueError, IndexError):
                return
            QApplication.clipboard().setText(code)
            self.append_note(self._tr("code_copied"))
            return
        if scheme == "localforge-action":
            self.link_activated.emit(url.toString())
            return
        if scheme in {"http", "https", "mailto"}:
            QDesktopServices.openUrl(url)

    def _tr(self, key: str) -> str:
        if self.language_manager is not None:
            return self.language_manager.tr(key)
        return key.replace("_", " ").title()
