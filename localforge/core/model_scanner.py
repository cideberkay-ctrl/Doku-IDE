"""Recursive GGUF model scanner for LocalForge IDE."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class GGUFModelInfo:
    """Metadata for a discovered GGUF model file."""

    name: str
    path: Path
    size_bytes: int
    size_display: str
    relative_path: str

    @property
    def id(self) -> str:
        return str(self.path.resolve())


def format_size(num_bytes: int) -> str:
    """Format byte count into human-readable GB/MB string."""
    gb = num_bytes / (1024 ** 3)
    if gb >= 1.0:
        return f"{gb:.2f} GB"
    mb = num_bytes / (1024 ** 2)
    return f"{mb:.1f} MB"


class ModelScanner:
    """Scans a directory and its subdirectories for .gguf model files."""

    def scan(self, models_dir: str | Path) -> list[GGUFModelInfo]:
        if not models_dir:
            return []
        root = Path(models_dir)
        if not root.exists() or not root.is_dir():
            return []

        models: list[GGUFModelInfo] = []
        for path in sorted(root.rglob("*.gguf")):
            if not path.is_file():
                continue
            try:
                size = path.stat().st_size
                rel = str(path.relative_to(root)).replace("\\", "/")
            except OSError:
                continue
            models.append(
                GGUFModelInfo(
                    name=path.stem,
                    path=path.resolve(),
                    size_bytes=size,
                    size_display=format_size(size),
                    relative_path=rel,
                )
            )
        return models
