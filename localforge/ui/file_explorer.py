"""Left Panel: Project file explorer with search, create, and delete."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFileIconProvider,
    QFileSystemModel,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from localforge.core.icon_manager import IconManager
from localforge.core.language_manager import LanguageManager
from localforge.core.project_manager import ProjectManager


class _CustomIconProvider(QFileIconProvider):
    """Provides custom file-type icons from IconManager, falling back to system icons."""

    def __init__(self, icon_manager: IconManager) -> None:
        super().__init__()
        self.icon_manager = icon_manager

    def icon(self, info) -> QIcon:  # type: ignore[override]
        if hasattr(info, "isFile") and info.isFile():
            custom = self.icon_manager.get_filetype_icon(info.fileName())
            if not custom.isNull():
                return custom
        return super().icon(info)


class FileExplorerPanel(QWidget):
    """Left panel displaying project files, search results, and file actions."""

    file_open_requested = Signal(str)  # absolute path
    project_changed = Signal()

    def __init__(
        self,
        project_manager: ProjectManager,
        parent=None,
        icon_manager: IconManager | None = None,
        language_manager: LanguageManager | None = None,
    ) -> None:
        super().__init__(parent)
        self.project_manager = project_manager
        self.icon_manager = icon_manager
        self.language_manager = language_manager
        self._build_ui()
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        header = QLabel("DOSYA GEZGİNİ")
        header.setObjectName("panelHeader")
        layout.addWidget(header)
        self.header = header

        # Action buttons
        btn_row = QHBoxLayout()
        self.btn_new_file = QPushButton("+ Dosya")
        self.btn_new_folder = QPushButton("+ Klasör")
        self.btn_delete = QPushButton("Sil")
        self.btn_delete.setObjectName("dangerBtn")
        btn_row.addWidget(self.btn_new_file)
        btn_row.addWidget(self.btn_new_folder)
        btn_row.addWidget(self.btn_delete)
        layout.addLayout(btn_row)

        # Search input
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Dosya ara...")
        layout.addWidget(self.search_input)

        # File tree
        self.fs_model = QFileSystemModel(self)
        self.fs_model.setReadOnly(True)
        if self.icon_manager is not None:
            self.fs_model.setIconProvider(_CustomIconProvider(self.icon_manager))
        self.tree = QTreeView(self)
        self.tree.setModel(self.fs_model)
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.setHeaderHidden(True)
        layout.addWidget(self.tree, 1)

        # Search results list (hidden unless searching)
        self.search_list = QListWidget(self)
        self.search_list.hide()
        layout.addWidget(self.search_list, 1)

        # Connections
        self.btn_new_file.clicked.connect(self._on_new_file)
        self.btn_new_folder.clicked.connect(self._on_new_folder)
        self.btn_delete.clicked.connect(self._on_delete)
        self.search_input.textChanged.connect(self._on_search_changed)
        self.tree.doubleClicked.connect(self._on_tree_double_click)
        self.search_list.itemDoubleClicked.connect(self._on_search_double_click)

    def set_root_path(self, path: Path) -> None:
        root_str = str(path.resolve())
        self.fs_model.setRootPath(root_str)
        self.tree.setRootIndex(self.fs_model.index(root_str))
        self.search_input.clear()

    def _selected_relative_dir(self) -> str:
        if self.project_manager.project_root is None:
            return ""
        idx = self.tree.currentIndex()
        if not idx.isValid():
            return ""
        path = Path(self.fs_model.filePath(idx))
        if path.is_file():
            path = path.parent
        try:
            rel = path.resolve().relative_to(self.project_manager.project_root)
            return "" if str(rel) == "." else str(rel).replace("\\", "/")
        except ValueError:
            return ""

    def _on_new_file(self) -> None:
        if self.project_manager.project_root is None:
            QMessageBox.warning(self, self._tr("no_project"), self._tr("open_project_first"))
            return
        base_dir = self._selected_relative_dir()
        prefix = f"{base_dir}/" if base_dir else ""
        name, ok = QInputDialog.getText(
            self, self._tr("new_file_title"), self._tr("new_file_prompt"), text=prefix
        )
        if ok and name.strip():
            try:
                created = self.project_manager.create_file(name.strip(), "")
                self.project_changed.emit()
                self.file_open_requested.emit(str(created))
            except Exception as exc:
                QMessageBox.critical(self, self._tr("error"), str(exc))

    def _on_new_folder(self) -> None:
        if self.project_manager.project_root is None:
            QMessageBox.warning(self, self._tr("no_project"), self._tr("open_project_first"))
            return
        base_dir = self._selected_relative_dir()
        prefix = f"{base_dir}/" if base_dir else ""
        name, ok = QInputDialog.getText(
            self, self._tr("new_folder_title"), self._tr("folder_name_prompt"), text=prefix
        )
        if ok and name.strip():
            try:
                self.project_manager.create_folder(name.strip())
                self.project_changed.emit()
            except Exception as exc:
                QMessageBox.critical(self, self._tr("error"), str(exc))

    def _on_delete(self) -> None:
        if self.project_manager.project_root is None:
            return
        idx = self.tree.currentIndex()
        if not idx.isValid():
            return
        target = Path(self.fs_model.filePath(idx))
        if target.resolve() == self.project_manager.project_root:
            QMessageBox.warning(self, self._tr("warning"), self._tr("root_delete_warning"))
            return
        reply = QMessageBox.question(
            self,
            self._tr("delete_confirmation"),
            self._tr("delete_question", name=target.name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                rel = str(target.resolve().relative_to(self.project_manager.project_root))
                self.project_manager.delete_path(rel)
                self.project_changed.emit()
            except Exception as exc:
                QMessageBox.critical(self, self._tr("error"), str(exc))

    def _on_search_changed(self, text: str) -> None:
        query = text.strip()
        if not query or self.project_manager.project_root is None:
            self.search_list.hide()
            self.tree.show()
            return
        self.tree.hide()
        self.search_list.show()
        self.search_list.clear()
        for match in self.project_manager.search_files(query):
            rel = str(match.relative_to(self.project_manager.project_root)).replace("\\", "/")
            item = QListWidgetItem(rel)
            item.setData(Qt.ItemDataRole.UserRole, str(match))
            self.search_list.addItem(item)

    def _on_tree_double_click(self, index) -> None:
        path = Path(self.fs_model.filePath(index))
        if path.is_file():
            self.file_open_requested.emit(str(path))

    def _on_search_double_click(self, item: QListWidgetItem) -> None:
        path_str = item.data(Qt.ItemDataRole.UserRole)
        if path_str:
            self.file_open_requested.emit(path_str)

    def _tr(self, key: str, **values) -> str:
        if self.language_manager is not None:
            return self.language_manager.tr(key, **values)
        from localforge.core.language_manager import TRANSLATIONS
        return TRANSLATIONS["en"].get(key, key.replace("_", " ").title())

    def _retranslate(self, *_args) -> None:
        if not hasattr(self, "header"):
            return
        self.header.setText(self._tr("file_explorer").upper())
        self.btn_new_file.setText(self._tr("new_file"))
        self.btn_new_folder.setText(self._tr("new_folder"))
        self.btn_delete.setText(self._tr("delete"))
        self.search_input.setPlaceholderText(self._tr("search_files"))
