"""Safe, project-scoped file-system tools for the LocalForge AI coding agent."""

from __future__ import annotations

import json
import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from localforge.core.backup import BackupManager
from localforge.core.project_manager import ProjectManager


@dataclass
class ToolResult:
    ok: bool
    message: str
    data: Any = None


class AIToolRegistry:
    """Executes project-scoped file operations.

    Read-only tools can execute normally.

    All mutating operations require approved=True. This argument must
    only be supplied by the IDE's approval/execution layer after the
    user has explicitly approved the requested operation.

    Never expose the approved argument as an AI-controlled tool parameter.
    """

    MAX_READ_CHARS = 100_000
    MAX_LIST_ITEMS = 2_000
    MAX_ACTION_TEXT = 100_000

    MUTATING_ACTIONS = {
        "create_file",
        "edit_file",
        "create_folder",
        "delete_file",
        "move_file",
    }

    ALLOWED_ACTIONS = {
        "create_file",
        "edit_file",
        "read_file",
        "create_folder",
        "list_files",
        "get_file_info",
        "delete_file",
        "move_file",
    }

    def __init__(
        self,
        project_manager: ProjectManager,
        backup_manager: BackupManager | None = None,
    ) -> None:
        self.project_manager = project_manager
        self.backup_manager = backup_manager

    # ---------------------------------------------------------
    # Common validation and security
    # ---------------------------------------------------------

    def _project_root(self) -> Path:
        """Return the resolved project root."""
        configured_root = self.project_manager.project_root

        if configured_root is None:
            raise ValueError("Açık proje klasörü yok.")

        root = Path(configured_root).resolve()

        if not root.exists() or not root.is_dir():
            raise ValueError("Proje klasörü bulunamadı veya geçersiz.")

        return root

    def _safe_path(self, path: str) -> Path:
        """Resolve a path while preventing traversal and symlink escapes."""
        if not isinstance(path, str):
            raise ValueError("Dosya yolu metin olmalıdır.")

        if not path.strip():
            raise ValueError("Dosya yolu boş olamaz.")

        if "\x00" in path:
            raise ValueError("Dosya yolunda geçersiz karakter var.")

        root = self._project_root()
        raw_path = Path(path)

        # Reject traversal explicitly, even when a path would eventually
        # resolve back into the project.
        if ".." in raw_path.parts:
            raise ValueError("Dosya yolunda '..' kullanılamaz.")

        # Build a normalized but not symlink-resolved candidate first.
        if raw_path.is_absolute():
            candidate = Path(os.path.abspath(str(raw_path)))
        else:
            candidate = Path(os.path.abspath(str(root / raw_path)))

        try:
            relative = candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError(
                "Proje klasörü dışındaki konumlara erişilemez."
            ) from exc

        # Reject symlinks in every existing path component.
        # This prevents normal symlink-based escapes through the project.
        current = root

        for part in relative.parts:
            current = current / part

            if current.is_symlink():
                raise ValueError(
                    "Güvenlik nedeniyle sembolik bağlantı üzerinden "
                    "dosya erişimine izin verilmiyor."
                )

        resolved = candidate.resolve(strict=False)

        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError(
                "Dosya yolu proje klasörünün dışına çıkıyor."
            ) from exc

        return resolved

    def _is_project_root(self, target: Path) -> bool:
        """Check whether a target is the project root itself."""
        return target == self._project_root()

    @staticmethod
    def _approval_required(action: str) -> ToolResult:
        return ToolResult(
            False,
            f"'{action}' işlemi için kullanıcı onayı gerekiyor.",
        )

    @staticmethod
    def _validate_content(content: str) -> None:
        if not isinstance(content, str):
            raise ValueError("Dosya içeriği metin olmalıdır.")

    @staticmethod
    def _validate_path(path: str) -> None:
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Geçerli bir dosya yolu belirtilmelidir.")

    def _backup_existing_file(self, target: Path) -> None:
        """Back up an existing file before replacing or deleting it."""
        if not target.exists():
            return

        if not target.is_file():
            raise ValueError("İşlem hedefi normal bir dosya değil.")

        if self.backup_manager is not None:
            # A backup failure must prevent the destructive operation.
            self.backup_manager.backup_file(target)

    def _missing_directories(self, target: Path) -> list[Path]:
        """List absent directories from a target's parent up to project root."""
        root = self._project_root()
        missing: list[Path] = []
        current = target if target.is_dir() else target.parent
        while current != root and not current.exists():
            missing.append(current)
            current = current.parent
        return missing

    @staticmethod
    def _atomic_write_text(target: Path, content: str) -> None:
        """Write through a temporary file to avoid partial file contents."""
        temporary_path: Path | None = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="",
                dir=str(target.parent),
                prefix=".localforge-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            # The temporary file is in the same directory, so replacement
            # stays on the same filesystem.
            os.replace(temporary_path, target)
            temporary_path = None

        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def _verify_text_file(target: Path, expected: str) -> bool:
        """Verify the committed file exists and exactly matches the request."""
        try:
            return target.is_file() and target.read_text(encoding="utf-8") == expected
        except (OSError, UnicodeError):
            return False

    @staticmethod
    def _file_digest(target: Path) -> str:
        digest = hashlib.sha256()
        with target.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    # ---------------------------------------------------------
    # File tools
    # ---------------------------------------------------------

    def create_file(
        self,
        path: str,
        content: str,
        *,
        approved: bool = False,
        overwrite: bool = False,
    ) -> ToolResult:
        """Create a new file. Existing files are not overwritten by default."""
        if not approved:
            return self._approval_required("create_file")

        try:
            self._validate_path(path)
            self._validate_content(content)

            if not isinstance(overwrite, bool):
                raise ValueError("overwrite değeri true veya false olmalıdır.")

            target = self._safe_path(path)

            if self._is_project_root(target):
                raise ValueError("Proje köküne dosya olarak yazılamaz.")

            if target.exists():
                if not overwrite:
                    return ToolResult(
                        False,
                        f"Dosya zaten mevcut: {path}. "
                        "Değiştirmek için edit_file kullanın.",
                    )

                if not target.is_file():
                    raise ValueError("Hedef bir dosya değil.")

                self._backup_existing_file(target)
            elif self.backup_manager is not None:
                self.backup_manager.create_batch(
                    f"Dosya oluşturuldu: {path}",
                    [target, *self._missing_directories(target)],
                )

            target.parent.mkdir(parents=True, exist_ok=True)

            # Recheck after directory creation before writing.
            target = self._safe_path(path)

            if target.exists() and not overwrite:
                return ToolResult(
                    False,
                    f"Dosya zaten mevcut: {path}",
                )

            self._atomic_write_text(target, content)

            if not self._verify_text_file(target, content):
                return ToolResult(
                    False,
                    f"Dosya oluşturma doğrulanamadı: {path}",
                )

            return ToolResult(
                True,
                f"Dosya oluşturuldu ve içeriği doğrulandı: {path}",
                {"path": str(target), "verified": True},
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"create_file hatası ({path}): {exc}",
            )

    def read_file(
        self,
        path: str,
        max_chars: int = 12_000,
    ) -> ToolResult:
        """Read a project file with a maximum character limit."""
        try:
            self._validate_path(path)

            if isinstance(max_chars, bool) or not isinstance(max_chars, int):
                raise ValueError("max_chars bir tam sayı olmalıdır.")

            if max_chars < 0:
                raise ValueError("max_chars negatif olamaz.")

            max_chars = min(max_chars, self.MAX_READ_CHARS)

            target = self._safe_path(path)

            if not target.is_file():
                return ToolResult(
                    False,
                    f"Dosya bulunamadı: {path}",
                )

            # Read only a bounded amount instead of loading a potentially
            # very large file entirely into memory.
            with target.open(
                "r",
                encoding="utf-8",
                errors="replace",
            ) as file:
                content = file.read(max_chars + 1)

            if len(content) > max_chars:
                content = (
                    content[:max_chars]
                    + "\n... [dosya içeriği sınır nedeniyle kısaltıldı]"
                )

            return ToolResult(
                True,
                f"Dosya okundu: {path}",
                content,
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"read_file hatası ({path}): {exc}",
            )

    def edit_file(
        self,
        path: str,
        content: str,
        *,
        approved: bool = False,
    ) -> ToolResult:
        """Replace the contents of an existing file."""
        if not approved:
            return self._approval_required("edit_file")

        try:
            self._validate_path(path)
            self._validate_content(content)

            target = self._safe_path(path)

            if self._is_project_root(target):
                raise ValueError("Proje kökü dosya olarak düzenlenemez.")

            if not target.exists() or not target.is_file():
                return ToolResult(
                    False,
                    f"Düzenlenecek dosya bulunamadı: {path}",
                )

            self._backup_existing_file(target)

            # Revalidate immediately before replacing the file.
            target = self._safe_path(path)

            if not target.is_file():
                raise ValueError("Düzenlenecek dosya artık mevcut değil.")

            self._atomic_write_text(target, content)

            if not self._verify_text_file(target, content):
                return ToolResult(
                    False,
                    f"Dosya düzenleme ve içerik doğrulaması başarısız: {path}",
                )

            return ToolResult(
                True,
                f"Dosya güncellendi ve içeriği doğrulandı: {path}",
                {"path": str(target), "verified": True},
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"edit_file hatası ({path}): {exc}",
            )

    # ---------------------------------------------------------
    # Folder tools
    # ---------------------------------------------------------

    def create_folder(
        self,
        path: str,
        *,
        approved: bool = False,
    ) -> ToolResult:
        """Create a project folder."""
        if not approved:
            return self._approval_required("create_folder")

        try:
            self._validate_path(path)

            target = self._safe_path(path)

            if self._is_project_root(target):
                return ToolResult(
                    False,
                    "Proje kök klasörü yeniden oluşturulamaz.",
                )

            if target.exists():
                if target.is_dir():
                    return ToolResult(
                        True,
                        f"Klasör zaten mevcut: {path}",
                        str(target),
                    )

                return ToolResult(
                    False,
                    f"Aynı konumda bir dosya mevcut: {path}",
                )

            if self.backup_manager is not None:
                self.backup_manager.create_batch(
                    f"Klasör oluşturuldu: {path}",
                    [target, *self._missing_directories(target)],
                )

            target.mkdir(parents=True, exist_ok=True)

            # Revalidate after creation.
            target = self._safe_path(path)

            if not target.is_dir():
                return ToolResult(
                    False,
                    f"Klasör oluşturulamadı: {path}",
                )

            return ToolResult(
                True,
                f"Klasör oluşturuldu: {path}",
                str(target),
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"create_folder hatası ({path}): {exc}",
            )

    def list_files(self, path: str = ".") -> ToolResult:
        """List project files recursively without following symlinks."""
        try:
            if not isinstance(path, str) or not path.strip():
                path = "."

            target = self._safe_path(path)

            if not target.is_dir():
                return ToolResult(
                    False,
                    f"Klasör bulunamadı: {path}",
                )

            root = self._project_root()
            items: list[str] = []
            truncated = False

            for current_root, dirnames, filenames in os.walk(
                target,
                topdown=True,
                followlinks=False,
            ):
                current_path = Path(current_root)

                # Do not traverse hidden folders, cache folders, or symlinks.
                dirnames[:] = sorted(
                    name
                    for name in dirnames
                    if not name.startswith(".")
                    and name != "__pycache__"
                    and not (current_path / name).is_symlink()
                )

                for dirname in dirnames:
                    folder = current_path / dirname

                    if folder.is_symlink():
                        continue

                    relative = folder.relative_to(root).as_posix()
                    items.append(relative + "/")

                    if len(items) >= self.MAX_LIST_ITEMS:
                        truncated = True
                        break

                if truncated:
                    break

                for filename in sorted(filenames):
                    if filename.startswith("."):
                        continue

                    file_path = current_path / filename

                    if file_path.is_symlink():
                        continue

                    if not file_path.is_file():
                        continue

                    relative = file_path.relative_to(root).as_posix()
                    items.append(relative)

                    if len(items) >= self.MAX_LIST_ITEMS:
                        truncated = True
                        break

                if truncated:
                    break

            items.sort()

            message = f"{len(items)} öğe listelendi."

            if truncated:
                message += (
                    f" Liste {self.MAX_LIST_ITEMS} öğeyle sınırlandırıldı."
                )

            return ToolResult(
                True,
                message,
                items,
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"list_files hatası ({path}): {exc}",
            )

    def get_file_info(self, path: str) -> ToolResult:
        """Return basic information about a project file or folder."""
        try:
            self._validate_path(path)

            target = self._safe_path(path)

            if not target.exists():
                return ToolResult(
                    False,
                    f"Öğe bulunamadı: {path}",
                )

            stat = target.stat()

            info = {
                "path": target.relative_to(
                    self._project_root()
                ).as_posix(),
                "is_file": target.is_file(),
                "is_dir": target.is_dir(),
                "size_bytes": stat.st_size,
            }

            return ToolResult(
                True,
                f"Bilgi alındı: {path}",
                info,
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"get_file_info hatası ({path}): {exc}",
            )

    # ---------------------------------------------------------
    # Delete tool
    # ---------------------------------------------------------

    def delete_file(
        self,
        path: str,
        *,
        approved: bool = False,
    ) -> ToolResult:
        """Delete one file or an empty folder after user approval.

        Non-empty folders are deliberately not removed recursively.
        """
        if not approved:
            return self._approval_required("delete_file")

        try:
            self._validate_path(path)

            target = self._safe_path(path)

            if self._is_project_root(target):
                return ToolResult(
                    False,
                    "Proje kök klasörü silinemez.",
                )

            if not target.exists():
                return ToolResult(
                    False,
                    f"Silinecek öğe bulunamadı: {path}",
                )

            if target.is_file():
                self._backup_existing_file(target)
                target.unlink()
                if target.exists():
                    return ToolResult(False, f"Dosya silme doğrulanamadı: {path}")

                return ToolResult(
                    True,
                    f"Dosya silindi: {path}",
                )

            if target.is_dir():
                if self.backup_manager is not None:
                    self.backup_manager.create_batch(
                        f"Boş klasör silindi: {path}",
                        [target],
                    )
                try:
                    target.rmdir()
                except OSError:
                    return ToolResult(
                        False,
                        "Klasör boş değil. İçeriğiyle birlikte toplu "
                        "silme işlemi desteklenmiyor.",
                    )
                if target.exists():
                    return ToolResult(False, f"Klasör silme doğrulanamadı: {path}")

                return ToolResult(
                    True,
                    f"Boş klasör silindi: {path}",
                )

            return ToolResult(
                False,
                f"Desteklenmeyen dosya türü: {path}",
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"delete_file hatası ({path}): {exc}",
            )

    def move_file(
        self,
        path: str,
        destination: str,
        *,
        approved: bool = False,
    ) -> ToolResult:
        """Move/rename one project file, recording both paths for undo."""
        if not approved:
            return self._approval_required("move_file")
        try:
            self._validate_path(path)
            self._validate_path(destination)
            source = self._safe_path(path)
            target = self._safe_path(destination)
            if source == self._project_root() or target == self._project_root():
                raise ValueError("Proje kökü taşıma hedefi olamaz.")
            if not source.is_file():
                return ToolResult(False, f"Taşınacak dosya bulunamadı: {path}")
            if target.exists():
                return ToolResult(False, f"Hedef zaten mevcut: {destination}")
            if self.backup_manager is not None:
                self.backup_manager.create_batch(
                    f"Dosya taşındı: {path} → {destination}",
                    [source, target, *self._missing_directories(target)],
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            # Revalidate both paths immediately before the filesystem change.
            source = self._safe_path(path)
            target = self._safe_path(destination)
            if not source.is_file() or target.exists():
                raise ValueError("Taşıma hedefi değişti; işlem iptal edildi.")
            original_digest = self._file_digest(source)
            source.replace(target)
            if (
                source.exists()
                or not target.is_file()
                or self._file_digest(target) != original_digest
            ):
                return ToolResult(
                    False,
                    f"Dosya taşıma doğrulanamadı: {path} → {destination}",
                )
            return ToolResult(
                True,
                f"Dosya taşındı ve doğrulandı: {path} → {destination}",
                {"path": str(target), "verified": True},
            )
        except Exception as exc:
            return ToolResult(False, f"move_file hatası ({path}): {exc}")

    # ---------------------------------------------------------
    # Action dispatcher
    # ---------------------------------------------------------

    def execute_action(
        self,
        action_dict: dict[str, Any],
        *,
        approved: bool = False,
    ) -> ToolResult:
        """Dispatch an action dictionary to the matching tool.

        The approval flag is supplied by trusted application code,
        never by the model's JSON arguments.
        """
        if not isinstance(action_dict, dict):
            return ToolResult(
                False,
                "Araç argümanları bir JSON nesnesi olmalıdır.",
            )

        action = action_dict.get("action")

        if not isinstance(action, str):
            return ToolResult(
                False,
                "Araç eylemi belirtilmedi.",
            )

        action = action.strip().lower()

        if action not in self.ALLOWED_ACTIONS:
            return ToolResult(
                False,
                f"Bilinmeyen araç eylemi: {action}",
            )

        path = action_dict.get("path", "." if action == "list_files" else "")

        if not isinstance(path, str):
            return ToolResult(
                False,
                "path parametresi metin olmalıdır.",
            )

        if action == "create_file":
            content = action_dict.get("content")

            if not isinstance(content, str):
                return ToolResult(
                    False,
                    "create_file için content metin olmalıdır.",
                )

            overwrite = action_dict.get("overwrite", False)

            if not isinstance(overwrite, bool):
                return ToolResult(
                    False,
                    "overwrite parametresi true veya false olmalıdır.",
                )

            return self.create_file(
                path,
                content,
                approved=approved,
                overwrite=overwrite,
            )

        if action == "edit_file":
            content = action_dict.get("content")

            if not isinstance(content, str):
                return ToolResult(
                    False,
                    "edit_file için content metin olmalıdır.",
                )

            return self.edit_file(
                path,
                content,
                approved=approved,
            )

        if action == "read_file":
            max_chars = action_dict.get("max_chars", 12_000)

            return self.read_file(
                path,
                max_chars=max_chars,
            )

        if action == "create_folder":
            return self.create_folder(
                path,
                approved=approved,
            )

        if action == "list_files":
            return self.list_files(path or ".")

        if action == "get_file_info":
            return self.get_file_info(path)

        if action == "delete_file":
            return self.delete_file(
                path,
                approved=approved,
            )

        if action == "move_file":
            destination = action_dict.get("destination")
            if not isinstance(destination, str):
                return ToolResult(False, "destination metin olmalıdır.")
            return self.move_file(
                path,
                destination,
                approved=approved,
            )

        return ToolResult(
            False,
            f"İşlenemeyen araç eylemi: {action}",
        )

    # ---------------------------------------------------------
    # Legacy JSON action parser
    # ---------------------------------------------------------

    @staticmethod
    def parse_json_action(text: str) -> dict[str, Any] | None:
        """Extract a valid legacy action object from AI-generated text.

        This is retained for compatibility with the existing chat panel.
        Native OpenAI-compatible tool calls should be preferred.
        """
        if not isinstance(text, str):
            return None

        if len(text) > AIToolRegistry.MAX_ACTION_TEXT:
            return None

        decoder = json.JSONDecoder()

        for index, character in enumerate(text):
            if character != "{":
                continue

            try:
                data, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue

            if not isinstance(data, dict):
                continue

            action = data.get("action")

            if not isinstance(action, str):
                continue

            action = action.strip().lower()

            if action not in AIToolRegistry.ALLOWED_ACTIONS:
                continue

            path = data.get(
                "path",
                "." if action == "list_files" else None,
            )

            if not isinstance(path, str) or not path.strip():
                continue

            result: dict[str, Any] = {
                "action": action,
                "path": path,
            }

            if action in {"create_file", "edit_file"}:
                content = data.get("content")

                if not isinstance(content, str):
                    continue

                result["content"] = content

            if action == "create_file":
                overwrite = data.get("overwrite", False)

                if not isinstance(overwrite, bool):
                    continue

                result["overwrite"] = overwrite

            if action == "read_file" and "max_chars" in data:
                max_chars = data["max_chars"]

                if isinstance(max_chars, bool) or not isinstance(
                    max_chars, int
                ):
                    continue

                if max_chars < 0:
                    continue

                result["max_chars"] = max_chars

            if action == "move_file":
                destination = data.get("destination")
                if not isinstance(destination, str) or not destination.strip():
                    continue
                result["destination"] = destination

            return result

        return None
