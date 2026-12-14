"""Project file and folder management within the sandboxed project root."""

from __future__ import annotations

import shutil
from pathlib import Path

from localforge.core.security import SecurityError, resolve_safe_path


IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".localforge", "node_modules", ".idea", ".vscode"}


class ProjectManager:
    """Provides safe file and directory operations inside a project root."""

    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root: Path | None = project_root.resolve() if project_root else None

    def set_project_root(self, path: Path) -> None:
        self.project_root = path.resolve()

    def _require_root(self) -> Path:
        if self.project_root is None:
            raise SecurityError("Aktif bir proje klasörü seçilmedi.")
        return self.project_root

    def create_file(self, relative_path: str, content: str = "") -> Path:
        root = self._require_root()
        target = resolve_safe_path(root, relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def create_folder(self, relative_path: str) -> Path:
        root = self._require_root()
        target = resolve_safe_path(root, relative_path)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def read_file(self, relative_path: str, max_chars: int = 40000) -> str:
        root = self._require_root()
        target = resolve_safe_path(root, relative_path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Dosya bulunamadı: {relative_path}")
        text = target.read_text(encoding="utf-8", errors="replace")
        if len(text) > max_chars:
            return text[:max_chars] + "\n... [dosya kısaltıldı]"
        return text

    def write_file(self, relative_path: str, content: str) -> Path:
        return self.create_file(relative_path, content)

    def delete_path(self, relative_path: str) -> None:
        root = self._require_root()
        target = resolve_safe_path(root, relative_path)
        if target == root:
            raise SecurityError("Proje kök klasörü silinemez.")
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    def search_files(self, query: str) -> list[Path]:
        root = self._require_root()
        q = query.strip().lower()
        matches: list[Path] = []
        for path in root.rglob("*"):
            if any(part in IGNORED_DIRS for part in path.parts):
                continue
            if path.is_file() and q in path.name.lower():
                matches.append(path)
        return sorted(matches)

    def get_project_tree_summary(self, max_files: int = 120) -> str:
        """Return a compact text tree of the project for AI context."""
        if self.project_root is None or not self.project_root.exists():
            return "(Proje klasörü açık değil)"
        root = self.project_root
        lines = [f"Proje Kökü: {root.name}/"]
        count = 0
        for path in sorted(root.rglob("*")):
            if any(part in IGNORED_DIRS for part in path.parts):
                continue
            rel = path.relative_to(root)
            indent = "  " * (len(rel.parts) - 1)
            suffix = "/" if path.is_dir() else ""
            lines.append(f"{indent}- {path.name}{suffix}")
            count += 1
            if count >= max_files:
                lines.append("... (daha fazla dosya var)")
                break
        return "\n".join(lines)
