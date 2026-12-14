"""Security and sandboxing utilities for LocalForge IDE."""

from __future__ import annotations

from pathlib import Path


class SecurityError(PermissionError):
    """Raised when an operation violates project sandbox or safety rules."""


DANGEROUS_COMMAND_PATTERNS = (
    "rm -rf",
    "rm -r",
    "del /s",
    "rmdir /s",
    "format ",
    "shutdown",
    "reboot",
    "mkfs",
    "dd if=",
    ":(){",
    "reg delete",
    "diskpart",
)


def resolve_safe_path(project_root: Path, target: str | Path) -> Path:
    """Resolve `target` relative to `project_root` and ensure it stays inside `project_root`.

    Raises SecurityError if the resolved path escapes the project directory.
    """
    if not project_root:
        raise SecurityError("Aktif bir proje klasörü seçilmedi.")

    root_resolved = project_root.resolve()
    target_path = Path(target)
    if not target_path.is_absolute():
        candidate = (root_resolved / target_path).resolve()
    else:
        candidate = target_path.resolve()

    if not candidate.is_relative_to(root_resolved):
        raise SecurityError(
            f"Güvenlik ihlali: '{target}' proje klasörü ({root_resolved}) dışındadır."
        )
    return candidate


def is_dangerous_command(command: str) -> bool:
    """Return True if a shell command matches known destructive patterns."""
    lowered = command.strip().lower()
    return any(pattern in lowered for pattern in DANGEROUS_COMMAND_PATTERNS)
