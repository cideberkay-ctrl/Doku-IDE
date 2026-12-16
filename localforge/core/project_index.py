"""Local, gitignore-aware project symbol and dependency index."""

from __future__ import annotations

import ast
import fnmatch
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str
    path: str
    line: int


@dataclass
class ProjectIndex:
    root: Path
    files: list[str] = field(default_factory=list)
    symbols: list[Symbol] = field(default_factory=list)
    imports: dict[str, list[str]] = field(default_factory=dict)

    def search_symbols(self, query: str) -> list[Symbol]:
        needle = query.casefold()
        return [symbol for symbol in self.symbols if needle in symbol.name.casefold()]


class ProjectIndexer:
    """Indexes Python symbols locally without sending source to a service."""

    IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".localforge", "node_modules", "dist", "build", ".mypy_cache", ".pytest_cache"}

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        if not self.root.exists() or not self.root.is_dir():
            raise ValueError(f"Project root does not exist or is not a directory: {self.root}")

    def _patterns(self) -> list[str]:
        path = self.root / ".gitignore"
        if not path.is_file():
            return []
        return [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip() and not line.lstrip().startswith("#")]

    @staticmethod
    def _ignored(relative: str, patterns: list[str]) -> bool:
        ignored = False
        for raw in patterns:
            negated = raw.startswith("!")
            pattern = raw[1:] if negated else raw
            pattern = pattern.rstrip("/")
            candidate = relative.strip("/")
            matched = fnmatch.fnmatch(candidate, pattern) or any(fnmatch.fnmatch(part, pattern) for part in candidate.split("/"))
            if matched:
                ignored = not negated
        return ignored

    def _files(self):
        patterns = self._patterns()
        for current, dirs, names in os.walk(self.root):
            current_path = Path(current)
            rel_dir = current_path.relative_to(self.root).as_posix()
            dirs[:] = [name for name in dirs if name not in self.IGNORED_DIRS and not self._ignored(f"{rel_dir}/{name}".strip("/"), patterns)]
            for name in names:
                path = current_path / name
                relative = path.relative_to(self.root).as_posix()
                if not self._ignored(relative, patterns):
                    yield path, relative

    def build(self) -> ProjectIndex:
        index = ProjectIndex(self.root)
        for path, relative in self._files():
            index.files.append(relative)
            if path.suffix.lower() != ".py":
                continue
            try:
                source = path.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(source, filename=relative)
            except (OSError, SyntaxError, UnicodeError):
                continue
            imported: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    index.symbols.append(Symbol(node.name, "function", relative, node.lineno))
                elif isinstance(node, ast.ClassDef):
                    index.symbols.append(Symbol(node.name, "class", relative, node.lineno))
                elif isinstance(node, ast.Import):
                    imported.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.append(node.module)
            index.imports[relative] = imported
        index.files.sort()
        index.symbols.sort(key=lambda item: (item.path, item.line, item.name))
        return index
