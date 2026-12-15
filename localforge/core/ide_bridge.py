
"""Native IDE Bridge connecting ProjectManager, Editor, Terminal, and AI Tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from localforge.ai.tools import AIToolRegistry, ToolResult
from localforge.core.backup import BackupManager
from localforge.core.config import ConfigManager
from localforge.core.project_manager import ProjectManager


ApprovalCallback = Callable[[str, dict[str, Any]], bool]
ToolHandler = Callable[[dict[str, Any], bool], ToolResult]


@dataclass
class ToolSpec:
    name: str
    description: str
    requires_approval: bool
    handler: ToolHandler
    parameters: dict[str, Any] = field(default_factory=dict)


class IDEBridge:
    """Central bridge exposing IDE state and controlled Python tool execution.

    Read-only tools execute directly.

    Mutating tools require an explicit approval callback supplied by
    trusted application code. The model cannot approve its own actions.
    """

    def __init__(
        self,
        project_manager: ProjectManager,
        config_manager: ConfigManager,
        editor_tabs: Any = None,
        terminal: Any = None,
        backup_manager: BackupManager | None = None,
        approval_callback: ApprovalCallback | None = None,
    ) -> None:
        self.project_manager = project_manager
        self.config_manager = config_manager
        self.editor_tabs = editor_tabs
        self.terminal = terminal
        self.backup_manager = backup_manager

        self.file_tools = AIToolRegistry(
            project_manager,
            backup_manager,
        )

        self._approval_callback = approval_callback
        self._registry = self._build_registry()

    # ---------------------------------------------------------
    # Approval management
    # ---------------------------------------------------------

    def set_approval_callback(
        self,
        callback: ApprovalCallback | None,
    ) -> None:
        """Set or remove the trusted user-approval callback.

        The callback receives:
            tool_name: Name of the requested tool.
            arguments: Validated tool arguments.

        It must return True only after the user explicitly approves.
        """

        if callback is not None and not callable(callback):
            raise TypeError("Onay callback'i çağrılabilir olmalıdır.")

        self._approval_callback = callback

    def _request_approval(
        self,
        name: str,
        args: dict[str, Any],
    ) -> bool:
        """Ask the application to obtain explicit user approval."""

        if self._approval_callback is None:
            return False

        try:
            return self._approval_callback(
                name,
                dict(args),
            ) is True

        except Exception:
            return False

    # ---------------------------------------------------------
    # JSON schema helpers
    # ---------------------------------------------------------

    @staticmethod
    def _object_schema(
        properties: dict[str, Any] | None = None,
        required: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a strict OpenAI-compatible object parameter schema."""

        return {
            "type": "object",
            "properties": properties or {},
            "required": required or [],
            "additionalProperties": False,
        }

    @staticmethod
    def _string_property(description: str) -> dict[str, Any]:
        return {
            "type": "string",
            "description": description,
        }

    # ---------------------------------------------------------
    # Tool registry
    # ---------------------------------------------------------

    def _build_registry(self) -> dict[str, ToolSpec]:
        string_path = self._string_property(
            "Proje köküne göre dosya veya klasör yolu."
        )

        return {
            "list_files": ToolSpec(
                name="list_files",
                description="Proje klasöründeki dosya ve klasörleri listeler.",
                requires_approval=False,
                handler=self._list_files,
                parameters=self._object_schema(
                    {
                        "path": {
                            **string_path,
                            "description": (
                                "Listelenecek klasör. "
                                "Belirtilmezse proje kökü kullanılır."
                            ),
                        },
                    }
                ),
            ),

            "read_file": ToolSpec(
                name="read_file",
                description="Belirtilen proje dosyasının içeriğini okur.",
                requires_approval=False,
                handler=self._read_file,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                        "max_chars": {
                            "type": "integer",
                            "description": (
                                "Okunacak maksimum karakter sayısı. "
                                "Varsayılan 12000."
                            ),
                        },
                    },
                    ["path"],
                ),
            ),

            "get_file_info": ToolSpec(
                name="get_file_info",
                description="Dosya veya klasör hakkında bilgi verir.",
                requires_approval=False,
                handler=self._get_file_info,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                    },
                    ["path"],
                ),
            ),

            "create_file": ToolSpec(
                name="create_file",
                description=(
                    "Kullanıcı onayıyla yeni bir proje dosyası oluşturur. "
                    "Mevcut dosyanın üzerine yazmak varsayılan olarak kapalıdır."
                ),
                requires_approval=True,
                handler=self._create_file,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                        "content": self._string_property(
                            "Oluşturulacak dosyanın tam metin içeriği."
                        ),
                        "overwrite": {
                            "type": "boolean",
                            "description": (
                                "Mevcut dosyanın üzerine yazılmasına izin verir. "
                                "Varsayılan false."
                            ),
                        },
                    },
                    ["path", "content"],
                ),
            ),

            "edit_file": ToolSpec(
                name="edit_file",
                description=(
                    "Kullanıcı onayıyla mevcut bir proje dosyasının "
                    "içeriğini tamamen günceller."
                ),
                requires_approval=True,
                handler=self._edit_file,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                        "content": self._string_property(
                            "Dosyanın yeni tam içeriği."
                        ),
                    },
                    ["path", "content"],
                ),
            ),

            "delete_file": ToolSpec(
                name="delete_file",
                description=(
                    "Kullanıcı onayıyla bir dosyayı veya boş klasörü siler. "
                    "Dolu klasörleri topluca silmez."
                ),
                requires_approval=True,
                handler=self._delete_file,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                    },
                    ["path"],
                ),
            ),

            "move_file": ToolSpec(
                name="move_file",
                description=(
                    "Kullanıcı onayıyla proje içindeki bir dosyayı yeniden adlandırır veya taşır."
                ),
                requires_approval=True,
                handler=self._move_file,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                        "destination": self._string_property(
                            "Yeni, proje köküne göreli hedef yolu."
                        ),
                    },
                    ["path", "destination"],
                ),
            ),

            "create_folder": ToolSpec(
                name="create_folder",
                description=(
                    "Kullanıcı onayıyla proje içerisinde yeni klasör oluşturur."
                ),
                requires_approval=True,
                handler=self._create_folder,
                parameters=self._object_schema(
                    {
                        "path": string_path,
                    },
                    ["path"],
                ),
            ),

            "get_project_root": ToolSpec(
                name="get_project_root",
                description="Açık projenin kök dizinini döndürür.",
                requires_approval=False,
                handler=self._get_project_root,
                parameters=self._object_schema(),
            ),

            "get_project_tree": ToolSpec(
                name="get_project_tree",
                description="Projenin klasör ağacı özetini döndürür.",
                requires_approval=False,
                handler=self._get_project_tree,
                parameters=self._object_schema(),
            ),

            "get_active_file": ToolSpec(
                name="get_active_file",
                description="Editörde açık olan aktif dosyanın yolunu döndürür.",
                requires_approval=False,
                handler=self._get_active_file,
                parameters=self._object_schema(),
            ),

            "get_open_tabs": ToolSpec(
                name="get_open_tabs",
                description="Editörde açık olan sekmeleri listeler.",
                requires_approval=False,
                handler=self._get_open_tabs,
                parameters=self._object_schema(),
            ),
        }

    # ---------------------------------------------------------
    # Individual tool handlers
    # ---------------------------------------------------------

    def _list_files(
        self,
        args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        path = args.get("path", ".")

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        return self.file_tools.list_files(path or ".")

    def _read_file(
        self,
        args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        path = args.get("path")

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        max_chars = args.get("max_chars", 12_000)

        return self.file_tools.read_file(
            path,
            max_chars=max_chars,
        )

    def _get_file_info(
        self,
        args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        path = args.get("path")

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        return self.file_tools.get_file_info(path)

    def _create_file(
        self,
        args: dict[str, Any],
        approved: bool,
    ) -> ToolResult:
        path = args.get("path")
        content = args.get("content")
        overwrite = args.get("overwrite", False)

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        if not isinstance(content, str):
            return ToolResult(False, "content metin olmalıdır.")

        return self.file_tools.create_file(
            path,
            content,
            approved=approved,
            overwrite=overwrite,
        )

    def _edit_file(
        self,
        args: dict[str, Any],
        approved: bool,
    ) -> ToolResult:
        path = args.get("path")
        content = args.get("content")

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        if not isinstance(content, str):
            return ToolResult(False, "content metin olmalıdır.")

        return self.file_tools.edit_file(
            path,
            content,
            approved=approved,
        )

    def _delete_file(
        self,
        args: dict[str, Any],
        approved: bool,
    ) -> ToolResult:
        path = args.get("path")

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        return self.file_tools.delete_file(
            path,
            approved=approved,
        )

    def _create_folder(
        self,
        args: dict[str, Any],
        approved: bool,
    ) -> ToolResult:
        path = args.get("path")

        if not isinstance(path, str):
            return ToolResult(False, "path metin olmalıdır.")

        return self.file_tools.create_folder(
            path,
            approved=approved,
        )

    def _move_file(
        self,
        args: dict[str, Any],
        approved: bool,
    ) -> ToolResult:
        path = args.get("path")
        destination = args.get("destination")
        if not isinstance(path, str) or not isinstance(destination, str):
            return ToolResult(False, "path ve destination metin olmalıdır.")
        return self.file_tools.move_file(
            path,
            destination,
            approved=approved,
        )

    def _get_project_root(
        self,
        _args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        root = self.project_manager.project_root

        if root is None:
            return ToolResult(
                False,
                "Açık proje klasörü yok.",
            )

        return ToolResult(
            True,
            "Proje kökü",
            str(root),
        )

    def _get_project_tree(
        self,
        _args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        try:
            tree = self.project_manager.get_project_tree_summary()

            return ToolResult(
                True,
                "Proje ağacı",
                tree,
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"Proje ağacı alınamadı: {exc}",
            )

    def _get_active_file(
        self,
        _args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        return ToolResult(
            True,
            "Aktif dosya",
            self._get_active_file_str(),
        )

    def _get_open_tabs(
        self,
        _args: dict[str, Any],
        _approved: bool,
    ) -> ToolResult:
        return ToolResult(
            True,
            "Açık sekmeler",
            self._get_open_tabs_list(),
        )

    # ---------------------------------------------------------
    # Editor state
    # ---------------------------------------------------------

    def _get_active_file_str(self) -> str:
        if (
            self.editor_tabs is not None
            and hasattr(self.editor_tabs, "current_file_path")
        ):
            try:
                path = self.editor_tabs.current_file_path()
                return str(path) if path else ""

            except Exception:
                return ""

        return ""

    def _get_open_tabs_list(self) -> list[str]:
        if (
            self.editor_tabs is not None
            and hasattr(self.editor_tabs, "count")
            and hasattr(self.editor_tabs, "tabText")
        ):
            try:
                return [
                    str(self.editor_tabs.tabText(index))
                    for index in range(self.editor_tabs.count())
                ]

            except Exception:
                return []

        return []

    # ---------------------------------------------------------
    # IDE state
    # ---------------------------------------------------------

    def get_ide_state(self) -> dict[str, Any]:
        """Return a snapshot of the live IDE state for the AI agent."""

        return {
            "project_root": str(
                self.project_manager.project_root or ""
            ),
            "active_file": self._get_active_file_str(),
            "open_tabs": self._get_open_tabs_list(),
            "available_tools": list(self._registry.keys()),
        }

    # ---------------------------------------------------------
    # OpenAI-compatible tool definitions
    # ---------------------------------------------------------

    def get_tool_definitions(
        self,
        names: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return OpenAI-compatible function tool definitions.

        Example:
            [
                {
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "description": "...",
                        "parameters": {...}
                    }
                }
            ]
        """

        selected_names = (
            names if names is not None else list(self._registry.keys())
        )

        definitions: list[dict[str, Any]] = []

        for name in selected_names:
            spec = self._registry.get(name)

            if spec is None:
                continue

            definitions.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec.name,
                        "description": spec.description,
                        "parameters": spec.parameters,
                    },
                }
            )

        return definitions

    # ---------------------------------------------------------
    # Tool execution
    # ---------------------------------------------------------

    def validate_tool_call(
        self,
        name: str,
        args: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Validate a proposed tool call without executing or approving it."""
        if not isinstance(name, str):
            return ToolResult(False, "Araç adı geçersiz.")
        spec = self._registry.get(name)
        if spec is None:
            return ToolResult(False, f"Bilinmeyen IDE aracı: {name}")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return ToolResult(False, "Araç argümanları JSON nesnesi olmalıdır.")

        properties = spec.parameters.get("properties", {})
        unexpected = set(args) - set(properties)
        if unexpected:
            return ToolResult(
                False,
                "Beklenmeyen araç parametreleri: "
                + ", ".join(sorted(str(item) for item in unexpected)),
            )
        missing = [key for key in spec.parameters.get("required", []) if key not in args]
        if missing:
            return ToolResult(False, "Eksik araç parametreleri: " + ", ".join(missing))

        for key, value in args.items():
            expected = properties.get(key, {}).get("type")
            valid = (
                isinstance(value, str) if expected == "string"
                else isinstance(value, bool) if expected == "boolean"
                else isinstance(value, int) and not isinstance(value, bool) if expected == "integer"
                else True
            )
            if not valid:
                return ToolResult(False, f"{key} parametresinin türü geçersiz.")

        if name in self.file_tools.MUTATING_ACTIONS:
            path = args.get("path")
            if not isinstance(path, str):
                return ToolResult(False, "path metin olmalıdır.")
            try:
                target = self.file_tools._safe_path(path)
                if target == self.file_tools._project_root():
                    return ToolResult(False, "Proje kökü hedef olarak kullanılamaz.")
                if name in {"create_file", "edit_file"} and not isinstance(args.get("content"), str):
                    return ToolResult(False, "content metin olmalıdır.")
                if name == "create_file" and target.exists() and not args.get("overwrite", False):
                    return ToolResult(False, f"Dosya zaten mevcut: {path}")
                if name == "edit_file" and (not target.is_file()):
                    return ToolResult(False, f"Düzenlenecek dosya bulunamadı: {path}")
                if name == "delete_file" and not target.exists():
                    return ToolResult(False, f"Silinecek öğe bulunamadı: {path}")
                if name == "create_folder" and target.exists() and not target.is_dir():
                    return ToolResult(False, f"Aynı konumda bir dosya mevcut: {path}")
                if name == "move_file":
                    destination = args.get("destination")
                    if not isinstance(destination, str):
                        return ToolResult(False, "destination metin olmalıdır.")
                    moved_to = self.file_tools._safe_path(destination)
                    if not target.is_file():
                        return ToolResult(False, f"Taşınacak dosya bulunamadı: {path}")
                    if moved_to == self.file_tools._project_root() or moved_to.exists():
                        return ToolResult(False, f"Hedef kullanılamıyor: {destination}")
            except Exception as exc:
                return ToolResult(False, str(exc))

        return ToolResult(True, "Araç çağrısı doğrulandı.")

    def execute_tool(
        self,
        name: str,
        args: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Validate and execute a tool call.

        Approval is requested internally for mutating tools.
        The model cannot supply an approval flag.

        Unknown tools and unexpected arguments are rejected.
        """

        if not isinstance(name, str):
            return ToolResult(
                False,
                "Araç adı geçersiz.",
            )

        spec = self._registry.get(name)
        validation = self.validate_tool_call(name, args)
        if not validation.ok:
            return validation
        if spec is None:
            return validation

        if args is None:
            args = {}

        # Create a separate argument dictionary so that callers cannot
        # modify the original dictionary during execution.
        safe_args = dict(args)

        approved = False

        if spec.requires_approval:
            approved = self._request_approval(
                spec.name,
                safe_args,
            )

            if not approved:
                return ToolResult(
                    False,
                    f"Kullanıcı '{spec.name}' işlemini onaylamadı "
                    "veya onay penceresi kullanılamıyor.",
                )

        try:
            return spec.handler(
                safe_args,
                approved,
            )

        except Exception as exc:
            return ToolResult(
                False,
                f"'{name}' aracı çalıştırılırken hata oluştu: {exc}",
            )

    def execute_approved_tool(
        self,
        name: str,
        args: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Execute a mutation explicitly approved by a review UI control.

        This method is for trusted application code only. It never accepts
        an approval flag from the model and repeats validation immediately
        before dispatching through the existing registered handler.
        """
        validation = self.validate_tool_call(name, args)
        if not validation.ok:
            return validation
        spec = self._registry.get(name)
        if spec is None or not spec.requires_approval:
            return ToolResult(False, "Yalnızca onay gerektiren işlemler bu yolla çalıştırılabilir.")
        safe_args = dict(args or {})
        try:
            return spec.handler(safe_args, True)
        except Exception as exc:
            return ToolResult(False, f"'{name}' aracı çalıştırılırken hata oluştu: {exc}")
