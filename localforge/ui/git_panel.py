"""Safe, file-selectable Git staging/commit/push panel."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QFileDialog, QCheckBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget


class GitWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, root: Path, args: list[str], parent=None) -> None:
        super().__init__(parent)
        self.root, self.args = root, args

    def run(self) -> None:
        try:
            result = subprocess.run(["git", *self.args], cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
            output = (result.stdout + "\n" + result.stderr).strip()
            self.done.emit(result.returncode == 0, output)
        except Exception as exc:
            self.done.emit(False, str(exc))


class GitPanel(QWidget):
    def __init__(self, project_provider, parent=None) -> None:
        super().__init__(parent)
        self.project_provider = project_provider
        self.worker: GitWorker | None = None
        self._pending_commit: str | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self.repo_label = QLabel("Git deposu bulunamadı")
        self.status_label = QLabel("Hazır")
        layout.addWidget(self.repo_label)
        layout.addWidget(self.status_label)
        self.files = QListWidget()
        layout.addWidget(self.files, 1)
        row = QHBoxLayout()
        self.refresh_button = QPushButton("Yenile")
        self.select_button = QPushButton("Dosya Seç")
        self.all_files_button = QPushButton("Proje Kodlarını Listele")
        self.stage_button = QPushButton("Seçilileri Stage Et")
        self.refresh_button.clicked.connect(self.refresh)
        self.select_button.clicked.connect(self.select_files)
        self.all_files_button.clicked.connect(self.list_project_files)
        self.stage_button.clicked.connect(self.stage_selected)
        row.addWidget(self.refresh_button)
        row.addWidget(self.select_button)
        row.addWidget(self.all_files_button)
        row.addWidget(self.stage_button)
        layout.addLayout(row)
        self.commit_message = QLineEdit()
        self.commit_message.setPlaceholderText("Commit mesajı")
        layout.addWidget(self.commit_message)
        action_row = QHBoxLayout()
        self.commit_button = QPushButton("Commit")
        self.push_button = QPushButton("Push")
        self.commit_button.clicked.connect(self.commit)
        self.push_button.clicked.connect(self.push)
        action_row.addWidget(self.commit_button)
        action_row.addWidget(self.push_button)
        layout.addLayout(action_row)

    def _root(self) -> Path | None:
        root = getattr(self.project_provider, "project_root", None)
        return Path(root).resolve() if root else None

    def refresh(self) -> None:
        root = self._root()
        self.files.clear()
        if root is None:
            self.repo_label.setText("Önce bir proje açın")
            return
        result = subprocess.run(["git", "status", "--short"], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0:
            self.repo_label.setText("Git deposu bulunamadı")
            self.status_label.setText(result.stderr.strip())
            return
        self.repo_label.setText(f"Git: {root}")
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            item = QListWidgetItem(self.files)
            checkbox = QCheckBox(line)
            checkbox.setChecked(True)
            item.setSizeHint(checkbox.sizeHint())
            self.files.addItem(item)
            self.files.setItemWidget(item, checkbox)
        self.status_label.setText(f"{self.files.count()} değişiklik")

    def _selected(self) -> list[str]:
        paths = []
        for index in range(self.files.count()):
            checkbox = self.files.itemWidget(self.files.item(index))
            if checkbox and checkbox.isChecked():
                text = checkbox.text()[3:].strip() if len(checkbox.text()) >= 3 else checkbox.text().strip()
                if " -> " in text:
                    text = text.split(" -> ")[-1]
                paths.append(text)
        return paths

    def _run(self, args: list[str]) -> None:
        root = self._root()
        if root is None:
            self.status_label.setText("Açık proje yok")
            return
        if self.worker and self.worker.isRunning():
            return
        self.worker = GitWorker(root, args, self)
        self.worker.done.connect(self._finished)
        self.worker.start()

    def stage_selected(self) -> None:
        paths = self._selected()
        if paths:
            self._run(["add", "--", *paths])

    def select_files(self) -> None:
        root = self._root()
        if root is None:
            self.status_label.setText("Önce bir proje açın")
            return
        selected, _ = QFileDialog.getOpenFileNames(
            self,
            "Git'e yüklenecek kod dosyalarını seç",
            str(root),
            "Kod dosyaları (*.py *.js *.ts *.tsx *.jsx *.html *.css *.json *.xml *.md *.c *.cpp *.h *.java *.cs *.rs *.go *.sql *.yaml *.yml *.toml *.ps1);;Tüm dosyalar (*)",
        )
        safe_paths: list[str] = []
        for filename in selected:
            path = Path(filename).resolve()
            try:
                relative = path.relative_to(root).as_posix()
            except ValueError:
                continue
            safe_paths.append(relative)
        if safe_paths:
            self._run(["add", "--", *safe_paths])

    def list_project_files(self) -> None:
        """List normal source files from the project, including unchanged files."""
        root = self._root()
        if root is None:
            self.status_label.setText("Önce bir proje açın")
            return
        self.files.clear()
        ignored = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build", ".localforge"}
        extensions = {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".xml", ".md", ".c", ".cpp", ".h", ".hpp", ".java", ".cs", ".rs", ".go", ".sql", ".yaml", ".yml", ".toml", ".ps1", ".sh"}
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in extensions or any(part in ignored for part in path.parts):
                continue
            relative = path.relative_to(root).as_posix()
            item = QListWidgetItem(self.files)
            checkbox = QCheckBox(relative)
            checkbox.setChecked(False)
            item.setSizeHint(checkbox.sizeHint())
            self.files.addItem(item)
            self.files.setItemWidget(item, checkbox)
        self.status_label.setText(f"{self.files.count()} proje kodu listelendi; göndermek için seçin")

    def commit(self) -> None:
        message = self.commit_message.text().strip()
        if not message:
            QMessageBox.warning(self, "Git", "Commit mesajı girin.")
            return
        paths = self._selected()
        self._pending_commit = message
        if paths:
            self._run(["add", "--", *paths])
        else:
            self._run(["commit", "-m", message])

    def push(self) -> None:
        if QMessageBox.question(self, "Git Push", "Seçili uzak depoya push yapılsın mı?") == QMessageBox.StandardButton.Yes:
            self._run(["push"])

    def _finished(self, ok: bool, output: str) -> None:
        self.status_label.setText(output or ("Başarılı" if ok else "Başarısız"))
        if ok and self._pending_commit:
            message = self._pending_commit
            self._pending_commit = None
            self._run(["commit", "-m", message])
            return
        self._pending_commit = None
        if ok:
            self.refresh()
