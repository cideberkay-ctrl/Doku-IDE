
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal, Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)


# ---------------------------------------------------------
# GIT HELPERS
# ---------------------------------------------------------

def run_git(
    repo: Path,
    args: list[str],
    *,
    env=None,
    check=True
) -> subprocess.CompletedProcess:

    process = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
    )

    if check and process.returncode != 0:
        error = process.stderr or process.stdout
        raise RuntimeError(
            error.strip() or
            f"Git exited with code {process.returncode}"
        )

    return process


def find_repo(folder: Path) -> Path:
    result = run_git(
        folder,
        ["rev-parse", "--show-toplevel"]
    )

    return Path(result.stdout.strip()).resolve()


def get_status(repo: Path):
    result = run_git(
        repo,
        [
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
        ]
    )

    raw = result.stdout
    entries = []
    index = 0

    while index < len(raw):
        record = raw[index:index + 3]
        index += 3

        if len(record) < 3:
            break

        end = raw.find("\0", index)

        if end < 0:
            break

        path = raw[index:end]
        index = end + 1

        status = record[:2]

        if "R" in status or "C" in status:
            end2 = raw.find("\0", index)

            if end2 >= 0:
                original = raw[index:end2]
                index = end2 + 1
                path = f"{original} → {path}"

        display_path = path.split(" → ")[-1]

        label = f"{status}  {path}"

        entries.append(
            (display_path, label, status)
        )

    return entries


# ---------------------------------------------------------
# BACKGROUND WORKER
# ---------------------------------------------------------

class Worker(QObject):

    log = Signal(str)
    done = Signal(bool, str)
    status_ready = Signal(object)

    def __init__(
        self,
        repo: Path,
        operation: str,
        payload=None
    ):
        super().__init__()

        self.repo = repo
        self.operation = operation
        self.payload = payload or {}

    def run(self):

        try:

            if self.operation == "status":

                entries = get_status(self.repo)

                self.status_ready.emit(entries)

                self.done.emit(
                    True,
                    f"{len(entries)} değişiklik bulundu."
                )

                return

            if self.operation == "push":

                self.push_selected()

                self.done.emit(
                    True,
                    "Push işlemi başarıyla tamamlandı."
                )

                return

            raise RuntimeError(
                f"Bilinmeyen işlem: {self.operation}"
            )

        except Exception as error:

            self.done.emit(
                False,
                str(error)
            )

    def push_selected(self):

        selected = self.payload["selected"]
        message = self.payload["message"].strip()
        remote = self.payload["remote"]
        branch = self.payload["branch"]

        if not selected:
            raise RuntimeError(
                "En az bir dosya seçmelisin."
            )

        if not message:
            raise RuntimeError(
                "Commit mesajı boş olamaz."
            )

        if not remote or not branch:
            raise RuntimeError(
                "Remote ve branch belirtilmeli."
            )

        # Kullanıcının mevcut staged değişikliklerini koru.
        staged = run_git(
            self.repo,
            ["diff", "--cached", "--quiet"],
            check=False
        )

        if staged.returncode == 1:

            raise RuntimeError(
                "Git index içinde önceden stage edilmiş "
                "dosyalar var. Önce bunları kendi Git "
                "aracında commit et veya unstage et."
            )

        if staged.returncode != 0:

            raise RuntimeError(
                "Git index kontrolü başarısız."
            )

        # Ayrı bir geçici Git index kullan.
        fd, index_name = tempfile.mkstemp(
            prefix="gitdock-index-"
        )

        os.close(fd)

        index_path = Path(index_name)

        env = os.environ.copy()

        env["GIT_INDEX_FILE"] = str(index_path)

        try:

            head = run_git(
                self.repo,
                ["rev-parse", "--verify", "HEAD"],
                check=False
            )

            if head.returncode == 0:

                run_git(
                    self.repo,
                    ["read-tree", "HEAD"],
                    env=env
                )

            else:

                run_git(
                    self.repo,
                    ["read-tree", "--empty"],
                    env=env
                )

            self.log.emit(
                "Seçilen dosyalar hazırlanıyor..."
            )

            # Yalnızca kullanıcının seçtiği dosyaları stage et.
            run_git(
                self.repo,
                ["add", "-A", "--", *selected],
                env=env
            )

            staged_files = run_git(
                self.repo,
                ["diff", "--cached", "--name-only"],
                env=env
            )

            if not staged_files.stdout.strip():

                raise RuntimeError(
                    "Commit edilecek değişiklik bulunamadı."
                )

            self.log.emit(
                "Commit oluşturuluyor..."
            )

            run_git(
                self.repo,
                [
                    "-c",
                    "user.useConfigOnly=true",
                    "commit",
                    "-m",
                    message,
                ],
                env=env
            )

            self.log.emit(
                f"{remote}/{branch} hedefine push yapılıyor..."
            )

            run_git(
                self.repo,
                [
                    "push",
                    remote,
                    f"HEAD:refs/heads/{branch}",
                ]
            )

            self.log.emit(
                "Push başarılı!"
            )

        finally:

            try:
                index_path.unlink(missing_ok=True)
            except OSError:
                pass


# ---------------------------------------------------------
# MAIN WINDOW
# ---------------------------------------------------------

class GitDock(QMainWindow):

    def __init__(self):

        super().__init__()

        self.setWindowTitle(
            "GitDock — Selective Push"
        )

        self.resize(850, 680)

        self.repo: Path | None = None

        self.entries = []

        self.thread = None
        self.worker = None

        self.active_operation = None

        self.refresh_after_worker = False

        self.closing = False

        self.init_ui()

    # -----------------------------------------------------
    # UI
    # -----------------------------------------------------

    def init_ui(self):

        root = QWidget()

        self.setCentralWidget(root)

        layout = QVBoxLayout(root)

        layout.setContentsMargins(
            22, 22, 22, 22
        )

        layout.setSpacing(12)

        heading = QLabel("GitDock")

        heading.setStyleSheet(
            "font-size:27px;font-weight:700;"
        )

        subtitle = QLabel(
            "Yalnızca seçtiğin dosyaları GitHub'a gönder."
        )

        subtitle.setStyleSheet(
            "color:#9aa8bd;"
        )

        layout.addWidget(heading)
        layout.addWidget(subtitle)

        # Folder selection

        folder_row = QHBoxLayout()

        self.folder_label = QLabel(
            "Henüz depo seçilmedi"
        )

        self.folder_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.choose_button = QPushButton(
            "Klasör Seç"
        )

        self.choose_button.clicked.connect(
            self.choose_folder
        )

        self.refresh_button = QPushButton(
            "Yenile"
        )

        self.refresh_button.clicked.connect(
            self.refresh_status
        )

        folder_row.addWidget(
            self.folder_label,
            1
        )

        folder_row.addWidget(
            self.choose_button
        )

        folder_row.addWidget(
            self.refresh_button
        )

        layout.addLayout(folder_row)

        # File list

        layout.addWidget(
            QLabel(
                "Değişiklikler — göndermek istediklerini seç"
            )
        )

        self.file_list = QListWidget()

        self.file_list.setAlternatingRowColors(
            True
        )

        layout.addWidget(
            self.file_list,
            1
        )

        # Selection controls

        selection_row = QHBoxLayout()

        self.select_all_button = QPushButton(
            "Tümünü Seç"
        )

        self.select_all_button.clicked.connect(
            lambda: self.set_all(True)
        )

        self.select_none_button = QPushButton(
            "Seçimi Temizle"
        )

        self.select_none_button.clicked.connect(
            lambda: self.set_all(False)
        )

        selection_row.addWidget(
            self.select_all_button
        )

        selection_row.addWidget(
            self.select_none_button
        )

        selection_row.addStretch()

        layout.addLayout(selection_row)

        # Remote and branch

        target_row = QHBoxLayout()

        target_row.addWidget(
            QLabel("Remote")
        )

        self.remote_combo = QComboBox()

        target_row.addWidget(
            self.remote_combo
        )

        target_row.addWidget(
            QLabel("Branch")
        )

        self.branch_combo = QComboBox()

        self.branch_combo.setEditable(True)

        target_row.addWidget(
            self.branch_combo
        )

        layout.addLayout(target_row)

        # Commit message

        layout.addWidget(
            QLabel("Commit mesajı")
        )

        self.message = QLineEdit()

        self.message.setPlaceholderText(
            "Örn. Update documentation"
        )

        layout.addWidget(
            self.message
        )

        # Push button

        self.push_button = QPushButton(
            "Seçilenleri Commit Et ve Push Et"
        )

        self.push_button.setMinimumHeight(46)

        self.push_button.clicked.connect(
            self.confirm_push
        )

        self.push_button.setStyleSheet("""
            QPushButton {
                background:#1677d2;
                color:white;
                font-weight:700;
                border:0;
                border-radius:7px;
            }

            QPushButton:hover {
                background:#2388e8;
            }

            QPushButton:disabled {
                background:#526174;
            }
        """)

        layout.addWidget(
            self.push_button
        )

        # Progress

        self.progress = QProgressBar()

        self.progress.setRange(0, 0)

        self.progress.hide()

        layout.addWidget(
            self.progress
        )

        # Logs

        self.log = QPlainTextEdit()

        self.log.setReadOnly(True)

        self.log.setMaximumBlockCount(300)

        self.log.setPlaceholderText(
            "Git işlem çıktısı burada görünecek..."
        )

        self.log.setMaximumHeight(125)

        layout.addWidget(
            self.log
        )

        # Theme

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background:#111827;
                color:#e5edf7;
                font-size:13px;
            }

            QListWidget,
            QLineEdit,
            QComboBox,
            QPlainTextEdit {
                background:#1c2738;
                border:1px solid #344258;
                border-radius:6px;
                padding:8px;
                selection-background-color:#245b91;
            }

            QPushButton {
                background:#29384d;
                border:1px solid #40516a;
                padding:9px 13px;
                border-radius:6px;
            }

            QPushButton:hover {
                background:#354862;
            }

            QPushButton:disabled {
                color:#9aa8bd;
            }
        """)

    # -----------------------------------------------------
    # FOLDER
    # -----------------------------------------------------

    def choose_folder(self):

        folder = QFileDialog.getExistingDirectory(
            self,
            "Git deposu klasörünü seç"
        )

        if not folder:
            return

        try:

            selected_folder = Path(folder)

            self.repo = find_repo(
                selected_folder
            )

            self.folder_label.setText(
                str(self.repo)
            )

            self.log.appendPlainText(
                f"Depo seçildi: {self.repo}"
            )

            self.load_targets()

            self.refresh_status()

        except Exception as error:

            self.repo = None

            QMessageBox.warning(
                self,
                "Git deposu bulunamadı",
                "Seçilen klasör bir Git deposu değil "
                "veya Git işlemi başarısız.\n\n"
                f"{error}"
            )

    # -----------------------------------------------------
    # REMOTES AND BRANCHES
    # -----------------------------------------------------

    def load_targets(self):

        if not self.repo:
            return

        self.remote_combo.clear()

        remotes = run_git(
            self.repo,
            ["remote"],
            check=False
        )

        self.remote_combo.addItems(
            remotes.stdout.splitlines()
        )

        if not remotes.stdout.strip():

            self.log.appendPlainText(
                "Bu depoda remote bulunamadı."
            )

        self.branch_combo.clear()

        current_branch = run_git(
            self.repo,
            ["branch", "--show-current"],
            check=False
        ).stdout.strip()

        if current_branch:

            self.branch_combo.addItem(
                current_branch
            )

        else:

            self.branch_combo.addItem(
                "main"
            )

        remote_branches = run_git(
            self.repo,
            [
                "for-each-ref",
                "--format=%(refname:short)",
                "refs/remotes",
            ],
            check=False
        )

        existing = {
            self.branch_combo.itemText(i)
            for i in range(
                self.branch_combo.count()
            )
        }

        for name in remote_branches.stdout.splitlines():

            if "/" not in name:
                continue

            branch = name.split("/", 1)[1]

            if branch and branch not in existing:

                self.branch_combo.addItem(
                    branch
                )

                existing.add(branch)

    # -----------------------------------------------------
    # WORKER MANAGEMENT
    # -----------------------------------------------------

    def start_worker(
        self,
        operation,
        payload=None
    ):

        if self.closing:
            return

        if self.thread is not None:

            if self.thread.isRunning():

                self.log.appendPlainText(
                    "Başka bir Git işlemi devam ediyor."
                )

                return

            # Thread stopped but cleanup callback hasn't run yet.
            self.log.appendPlainText(
                "Önceki işlem temizleniyor, lütfen bekle."
            )

            return

        if not self.repo:
            return

        self.set_busy(True)

        thread = QThread(self)

        worker = Worker(
            self.repo,
            operation,
            payload
        )

        worker.moveToThread(thread)

        self.thread = thread
        self.worker = worker

        self.active_operation = operation

        thread.started.connect(
            worker.run
        )

        worker.log.connect(
            self.log.appendPlainText
        )

        worker.status_ready.connect(
            self.show_status
        )

        worker.done.connect(
            self.worker_done
        )

        worker.done.connect(
            thread.quit
        )

        thread.finished.connect(
            worker.deleteLater
        )

        thread.finished.connect(
            self._on_thread_finished
        )

        thread.finished.connect(
            thread.deleteLater
        )

        thread.start()

    def _on_thread_finished(self):

        finished_operation = (
            self.active_operation
        )

        self.thread = None
        self.worker = None

        self.active_operation = None

        if self.closing:
            return

        if (
            self.refresh_after_worker
            and finished_operation == "push"
        ):

            self.refresh_after_worker = False

            self.start_worker(
                "status"
            )

    # -----------------------------------------------------
    # STATUS
    # -----------------------------------------------------

    def refresh_status(self):

        if not self.repo:
            return

        self.start_worker(
            "status"
        )

    def show_status(self, entries):

        self.entries = entries

        self.file_list.clear()

        if not entries:

            item = QListWidgetItem(
                "Çalışma ağacında değişiklik yok."
            )

            item.setFlags(
                Qt.ItemFlag.NoItemFlags
            )

            self.file_list.addItem(item)

            return

        for path, label, status in entries:

            item = QListWidgetItem(
                label
            )

            item.setData(
                Qt.ItemDataRole.UserRole,
                path
            )

            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
            )

            item.setCheckState(
                Qt.CheckState.Unchecked
            )

            self.file_list.addItem(
                item
            )

    # -----------------------------------------------------
    # FILE SELECTION
    # -----------------------------------------------------

    def set_all(self, checked):

        state = (
            Qt.CheckState.Checked
            if checked
            else Qt.CheckState.Unchecked
        )

        for i in range(
            self.file_list.count()
        ):

            item = self.file_list.item(i)

            if item.data(
                Qt.ItemDataRole.UserRole
            ) is not None:

                item.setCheckState(
                    state
                )

    def get_selected_files(self):

        selected = []

        for i in range(
            self.file_list.count()
        ):

            item = self.file_list.item(i)

            path = item.data(
                Qt.ItemDataRole.UserRole
            )

            if path is None:
                continue

            if item.checkState() == Qt.CheckState.Checked:

                selected.append(
                    path
                )

        return selected

    # -----------------------------------------------------
    # PUSH
    # -----------------------------------------------------

    def confirm_push(self):

        if not self.repo:

            QMessageBox.information(
                self,
                "Depo seç",
                "Önce Git deposu klasörünü seç."
            )

            return

        remote = (
            self.remote_combo.currentText().strip()
        )

        branch = (
            self.branch_combo.currentText().strip()
        )

        if not remote or not branch:

            QMessageBox.warning(
                self,
                "Hedef eksik",
                "Remote ve branch seçmelisin."
            )

            return

        selected = self.get_selected_files()

        if not selected:

            QMessageBox.information(
                self,
                "Dosya seç",
                "Push etmek istediğin dosyaları işaretle."
            )

            return

        summary = "\n".join(
            f"• {path}"
            for path in selected[:20]
        )

        if len(selected) > 20:

            summary += (
                f"\n... ve {len(selected) - 20} dosya daha"
            )

        answer = QMessageBox.question(
            self,
            "Push işlemini onayla",
            (
                f"{len(selected)} dosya commit edilip push edilecek.\n\n"
                f"Remote: {remote}\n"
                f"Branch: {branch}\n\n"
                f"{summary}\n\n"
                "Devam edilsin mi?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self.start_worker(
            "push",
            {
                "selected": selected,
                "message": self.message.text(),
                "remote": remote,
                "branch": branch,
            }
        )

    # -----------------------------------------------------
    # WORKER RESULT
    # -----------------------------------------------------

    def worker_done(self, ok, message):

        operation = self.active_operation

        self.set_busy(False)

        self.log.appendPlainText(
            message
        )

        if operation == "push" and ok:

            self.message.clear()

            # Refresh only after the push thread has fully stopped.
            self.refresh_after_worker = True

            QMessageBox.information(
                self,
                "GitDock",
                message
            )

        elif not ok:

            QMessageBox.critical(
                self,
                "Git işlemi başarısız",
                message
            )

    # -----------------------------------------------------
    # BUSY STATE
    # -----------------------------------------------------

    def set_busy(self, busy):

        self.push_button.setDisabled(
            busy
        )

        self.choose_button.setDisabled(
            busy
        )

        self.refresh_button.setDisabled(
            busy
        )

        self.select_all_button.setDisabled(
            busy
        )

        self.select_none_button.setDisabled(
            busy
        )

        self.progress.setVisible(
            busy
        )

    # -----------------------------------------------------
    # SAFE CLOSE
    # -----------------------------------------------------

    def closeEvent(self, event):

        if (
            self.thread is not None
            and self.thread.isRunning()
        ):

            QMessageBox.warning(
                self,
                "GitDock",
                "Git işlemi devam ediyor. "
                "Tamamlanmasını beklemelisin."
            )

            event.ignore()

            return

        self.closing = True

        event.accept()


# ---------------------------------------------------------
# APPLICATION
# ---------------------------------------------------------

def main():

    app = QApplication(sys.argv)

    app.setApplicationName(
        "GitDock"
    )

    window = GitDock()

    window.show()

    sys.exit(
        app.exec()
    )


if __name__ == "__main__":

    main()
