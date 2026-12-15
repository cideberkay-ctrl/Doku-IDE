"""Automatic file backup and undo/restore system for LocalForge IDE."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class BackupEntry:
    """Represents a single backed-up file or newly created file record."""

    relative_path: str
    existed_before: bool
    backup_file: str | None  # relative to .localforge/backups/<batch_id>/
    is_directory: bool = False


class BackupManager:
    """Manages timestamped backups and undo batches inside <project>/.localforge/backups."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root.resolve()
        self.backups_dir = self.project_root / ".localforge" / "backups"
        self.history_file = self.backups_dir / "history.json"

    def _load_history(self) -> list[dict]:
        if self.history_file.exists():
            try:
                return json.loads(self.history_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return []
        return []

    def _save_history(self, history: list[dict]) -> None:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.history_file.write_text(
            json.dumps(history, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def create_batch(self, description: str, target_paths: list[Path]) -> str:
        """Backup existing files in `target_paths` before applying changes.

        Returns the batch_id.
        """
        batch_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        batch_dir = self.backups_dir / batch_id
        batch_dir.mkdir(parents=True, exist_ok=True)

        entries: list[dict] = []
        for path in target_paths:
            resolved = path.resolve()
            rel = str(resolved.relative_to(self.project_root)).replace("\\", "/")
            if resolved.exists() and resolved.is_file():
                dest = batch_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(resolved, dest)
                entries.append(
                    {
                        "relative_path": rel,
                        "existed_before": True,
                        "backup_file": rel,
                        "is_directory": False,
                    }
                )
            elif resolved.exists() and resolved.is_dir():
                entries.append(
                    {
                        "relative_path": rel,
                        "existed_before": True,
                        "backup_file": None,
                        "is_directory": True,
                    }
                )
            else:
                entries.append(
                    {
                        "relative_path": rel,
                        "existed_before": False,
                        "backup_file": None,
                        "is_directory": False,
                    }
                )

        history = self._load_history()
        history.append(
            {
                "batch_id": batch_id,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "description": description,
                "entries": entries,
            }
        )
        self._save_history(history)
        return batch_id

    def undo_last_batch(self) -> tuple[bool, str]:
        """Restore the most recent backup batch.

        Returns (success, message).
        """
        history = self._load_history()
        if not history:
            return False, "Geri alınacak yedekleme kaydı bulunamadı."

        last = history.pop()
        batch_id = last["batch_id"]
        batch_dir = self.backups_dir / batch_id
        restored_count = 0

        for entry in last.get("entries", []):
            rel = entry["relative_path"]
            target = self.project_root / rel
            if entry["existed_before"] and entry["backup_file"]:
                src = batch_dir / entry["backup_file"]
                if src.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
                    restored_count += 1
            elif entry["existed_before"] and entry.get("is_directory"):
                target.mkdir(parents=True, exist_ok=True)
                restored_count += 1
            else:
                if target.exists() and target.is_file():
                    target.unlink()
                    restored_count += 1
                elif target.exists() and target.is_dir():
                    try:
                        target.rmdir()
                        restored_count += 1
                    except OSError:
                        # Never recursively remove user data during undo.
                        pass

        self._save_history(history)
        return True, f"Son işlem geri alındı ({restored_count} dosya geri yüklendi)."

    def has_undo(self) -> bool:
        return len(self._load_history()) > 0

    def backup_file(self, file_path: Path) -> Path | None:
        """Back up one existing project file and add it to undo history.

        Returns the absolute backup file path, or ``None`` when the source
        file does not exist. The source is never modified.
        """
        resolved = Path(file_path).expanduser().resolve()

        if not resolved.exists():
            return None

        if not resolved.is_file():
            raise ValueError("Yedeklenecek hedef normal bir dosya değil.")

        try:
            rel = resolved.relative_to(self.project_root).as_posix()
        except ValueError as exc:
            raise ValueError("Yedekleme hedefi proje klasörü dışında.") from exc

        batch_id = self.create_batch(f"Dosya yedeği: {rel}", [resolved])
        backup_path = self.backups_dir / batch_id / Path(rel)

        if not backup_path.is_file():
            return None

        return backup_path.resolve()
