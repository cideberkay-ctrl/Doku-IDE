"""Smart Token Manager, Context Cache, Conversation Compression, and Task Memory."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import requests


@dataclass
class TokenUsageSnapshot:
    system_tokens: int = 0
    history_tokens: int = 0
    project_tokens: int = 0
    user_tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    max_context: int = 4096
    remaining_tokens: int = 4096
    exact: bool = False
    compression_active: bool = False

    def format_monitor_text(self, language: str = "en") -> str:
        if language.lower().startswith("tr"):
            mode = "" if self.exact else " (Tahmini)"
            comp = "Açık" if self.compression_active else "Kapalı"
            return (
                f"TOKEN KULLANIMI{mode} | Girdi: {self.input_tokens:,} | "
                f"Çıktı: {self.output_tokens:,} | Bağlam: "
                f"{self.input_tokens + self.output_tokens:,} / {self.max_context:,} | "
                f"Sıkıştırma: {comp}"
            )
        mode = "" if self.exact else " (Estimated)"
        comp = "Active" if self.compression_active else "Off"
        total = self.input_tokens + self.output_tokens
        return (
            f"TOKEN USAGE{mode} | Input: {self.input_tokens:,} | Output: {self.output_tokens:,} | "
            f"Context: {total:,} / {self.max_context:,} | Compression: {comp}"
        )


def count_tokens(text: str, base_url: str | None = None) -> tuple[int, bool]:
    """Count tokens using llama-server /tokenize if available, else estimate."""
    if not text:
        return 0, True
    if base_url:
        try:
            resp = requests.post(
                f"{base_url.rstrip('/')}/tokenize",
                json={"content": text},
                timeout=1.5,
            )
            if resp.status_code == 200:
                data = resp.json()
                tokens = data.get("tokens")
                if isinstance(tokens, list):
                    return len(tokens), True
        except Exception:
            pass
    return max(1, len(text) // 4), False


class SmartContextCache:
    """Avoids re-sending unchanged files in consecutive turns."""

    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, str]] = {}  # rel_path -> (mtime, sha256)

    def should_include(self, rel_path: str, file_path: Path, content: str) -> bool:
        try:
            mtime = file_path.stat().st_mtime
        except OSError:
            return True
        digest = hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()
        prev = self._cache.get(rel_path)
        if prev is not None and prev == (mtime, digest):
            return False
        self._cache[rel_path] = (mtime, digest)
        return True

    def invalidate(self, rel_path: str | None = None) -> None:
        if rel_path is None:
            self._cache.clear()
        else:
            self._cache.pop(rel_path, None)


@dataclass
class TaskMemory:
    """Persistent per-project task state stored in .localforge/task_state.json."""

    goal: str = ""
    completed_actions: list[str] = field(default_factory=list)
    pending_actions: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    last_error: str = ""
    last_success: str = ""
    project_root: str = ""

    @classmethod
    def load(cls, project_root: Path) -> "TaskMemory":
        path = project_root / ".localforge" / "task_state.json"
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            except Exception:
                pass
        return cls(project_root=str(project_root))

    def save(self, project_root: Path) -> None:
        path = project_root / ".localforge" / "task_state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.project_root = str(project_root)
        path.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def compress_conversation(
    messages: list[dict[str, str]],
    max_history_tokens: int,
    base_url: str | None = None,
    keep_recent: int = 4,
) -> tuple[list[dict[str, str]], bool]:
    """Summarize older messages if conversation exceeds max_history_tokens."""
    if len(messages) <= keep_recent:
        return messages, False

    total_text = "\n".join(m.get("content", "") for m in messages)
    toks, _ = count_tokens(total_text, base_url=base_url)
    if toks <= max_history_tokens:
        return messages, False

    older = messages[:-keep_recent]
    recent = messages[-keep_recent:]
    summary_lines: list[str] = ["[Önceki Konuşma Özeti]:"]
    for m in older:
        role = m.get("role", "user")
        content = m.get("content", "").strip().splitlines()
        first_line = content[0][:140] if content else ""
        if first_line:
            summary_lines.append(f"- {role}: {first_line}")

    compressed = [{"role": "system", "content": "\n".join(summary_lines)}] + recent
    return compressed, True
