"""Native llama.cpp executable discovery and QProcess server management."""

from __future__ import annotations

import codecs
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


@dataclass
class LlamaCppExecutables:
    """Discovered llama.cpp executables."""

    server_exe: Path | None = None
    cli_exe: Path | None = None
    version: str = ""

    @property
    def is_valid(self) -> bool:
        return self.server_exe is not None and self.server_exe.is_file()


def check_cuda_support(server_exe: Path | None) -> bool:
    """Check if llama.cpp directory contains CUDA runtime/ggml-cuda DLLs."""
    if server_exe is None or not server_exe.is_file():
        return False
    parent = server_exe.parent
    for pattern in ("*cuda*.dll", "cudart64_*.dll", "cublas64_*.dll"):
        if any(parent.glob(pattern)):
            return True
    return False


def verify_llama_executable(exe_path: Path) -> tuple[bool, str]:
    """Run --version (or --help) to verify the executable works and return its version."""
    if not exe_path.is_file():
        return False, ""
    for flag in ("--version", "--help"):
        try:
            proc = subprocess.run(
                [str(exe_path), flag],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
            lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
            if proc.returncode == 0 or lines:
                ver_line = next((ln for ln in lines if "version" in ln.lower() or "b" in ln.lower()), lines[0] if lines else "OK")
                return True, ver_line[:120]
        except (OSError, subprocess.TimeoutExpired):
            continue
    return False, ""


def auto_discover_llama_cpp(
    configured_dir: str = "",
    winget_root: Path | None = None,
) -> LlamaCppExecutables:
    """Auto-discover llama-server.exe and llama-cli.exe on Windows."""
    server_exe: Path | None = None
    cli_exe: Path | None = None

    # 1. where.exe / PATH lookup
    for cmd_name in ("llama-server", "llama-cli", "llama"):
        found = shutil.which(cmd_name)
        if found:
            p = Path(found)
            if p.name.lower() == "llama-server.exe" and server_exe is None:
                server_exe = p
            elif p.name.lower() in ("llama-cli.exe", "llama.exe") and cli_exe is None:
                cli_exe = p

    # 2. WinGet Packages directory
    if server_exe is None or cli_exe is None:
        wg = winget_root or (Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages")
        if wg.is_dir():
            exes = find_llama_cpp_executables(wg)
            if server_exe is None and exes.server_exe:
                server_exe = exes.server_exe
            if cli_exe is None and exes.cli_exe:
                cli_exe = exes.cli_exe

    # 3. Configured dir & known local directories
    candidates = []
    if configured_dir:
        candidates.append(Path(configured_dir))
    candidates.extend([
        Path("C:/llama.cpp"),
        Path("D:/AI/llama.cpp"),
        Path("C:/AI/llama.cpp"),
        Path.home() / "llama.cpp",
    ])
    for cand in candidates:
        if server_exe is not None and cli_exe is not None:
            break
        if cand.is_dir():
            exes = find_llama_cpp_executables(cand)
            if server_exe is None and exes.server_exe:
                server_exe = exes.server_exe
            if cli_exe is None and exes.cli_exe:
                cli_exe = exes.cli_exe

    version = ""
    if server_exe is not None:
        ok, ver = verify_llama_executable(server_exe)
        if ok:
            version = ver
    elif cli_exe is not None:
        ok, ver = verify_llama_executable(cli_exe)
        if ok:
            version = ver

    return LlamaCppExecutables(server_exe=server_exe, cli_exe=cli_exe, version=version)


def find_llama_cpp_executables(root_dir: str | Path) -> LlamaCppExecutables:
    """Recursively search root_dir for llama-server.exe and llama-cli.exe."""
    root = Path(root_dir)
    if not root.is_dir():
        return LlamaCppExecutables()

    server_exe: Path | None = None
    cli_exe: Path | None = None

    # Check common direct paths first for speed
    for candidate_dir in (root, root / "build" / "bin", root / "build" / "bin" / "Release", root / "bin"):
        if not candidate_dir.is_dir():
            continue
        srv = candidate_dir / "llama-server.exe"
        cli = candidate_dir / "llama-cli.exe"
        if srv.is_file() and server_exe is None:
            server_exe = srv
        if cli.is_file() and cli_exe is None:
            cli_exe = cli

    if server_exe is None or cli_exe is None:
        for path in root.rglob("*.exe"):
            name = path.name.lower()
            if name == "llama-server.exe" and server_exe is None:
                server_exe = path
            elif name == "llama-cli.exe" and cli_exe is None:
                cli_exe = path
            if server_exe is not None and cli_exe is not None:
                break

    return LlamaCppExecutables(server_exe=server_exe, cli_exe=cli_exe)


class LlamaServerManager(QObject):
    """Manages a llama-server.exe child process via QProcess."""

    status_changed = Signal(str, str)  # (state: stopped|starting|running|error, message)
    log_received = Signal(str)
    model_ready = Signal(str)  # model_path
    model_stopped = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None
        self._state: str = "stopped"
        self._model_path: str = ""
        self._host: str = "127.0.0.1"
        self._port: int = 8080
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(800)
        self._health_timer.timeout.connect(self._check_health)
        self._health_attempts: int = 0
        self._utf8_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    @property
    def state(self) -> str:
        return self._state

    @property
    def model_path(self) -> str:
        return self._model_path

    @property
    def model_name(self) -> str:
        return Path(self._model_path).stem if self._model_path else ""

    @property
    def base_url(self) -> str:
        return f"http://{self._host}:{self._port}"

    def is_running(self) -> bool:
        return self._state == "running" and self._process is not None

    def start_model(
        self,
        server_exe: str | Path,
        model_path: str | Path,
        port: int = 8080,
        ctx_size: int = 4096,
        gpu_layers: int = -1,
        host: str = "127.0.0.1",
    ) -> None:
        """Stop any existing server and start llama-server.exe for the given GGUF model."""
        exe = Path(server_exe)
        mdl = Path(model_path)
        if not exe.is_file():
            self._set_state("error", f"llama-server.exe bulunamadı: {exe}")
            return
        if not mdl.is_file():
            self._set_state("error", f"GGUF model dosyası bulunamadı: {mdl}")
            return

        self.stop_server()

        self._model_path = str(mdl.resolve())
        self._host = host
        self._port = port
        self._health_attempts = 0

        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._process.readyReadStandardOutput.connect(self._on_output)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)

        args = [
            "-m",
            self._model_path,
            "--host",
            self._host,
            "--port",
            str(self._port),
            "-c",
            str(ctx_size),
            "-ngl",
            str(gpu_layers),
        ]

        self._set_state("starting", f"Sunucu başlatılıyor: {mdl.name} (Port {port})...")
        self.log_received.emit(f"[llama-server] Başlatılıyor: {exe} {' '.join(args)}")
        self._process.start(str(exe), args)
        self._health_timer.start()

    def stop_server(self) -> None:
        """Gracefully stop the running llama-server.exe process."""
        self._health_timer.stop()
        if self._process is not None:
            if self._process.state() != QProcess.ProcessState.NotRunning:
                self.log_received.emit("[llama-server] Sunucu durduruluyor...")
                self._process.terminate()
                if not self._process.waitForFinished(3000):
                    self._process.kill()
                    self._process.waitForFinished(1500)
            self._process.deleteLater()
            self._process = None
        if self._state != "stopped":
            self._model_path = ""
            self._set_state("stopped", "Sunucu durduruldu.")
            self.model_stopped.emit()

    def _set_state(self, state: str, message: str) -> None:
        self._state = state
        self.status_changed.emit(state, message)

    def _on_output(self) -> None:
        if self._process is None:
            return
        raw = bytes(self._process.readAllStandardOutput())
        data = self._utf8_decoder.decode(raw, final=False)
        for line in data.splitlines():
            if line.strip():
                self.log_received.emit(line)

    def _on_finished(self, exit_code: int, _exit_status) -> None:
        self._health_timer.stop()
        if self._state != "stopped":
            self._set_state("stopped", f"Sunucu kapandı (kod: {exit_code}).")
            self.model_stopped.emit()

    def _on_error(self, err) -> None:
        self._health_timer.stop()
        self._set_state("error", f"llama-server işlem hatası: {err}")

    def _check_health(self) -> None:
        """Poll /health or /v1/models to verify the model is actually loaded and ready."""
        if self._process is None or self._process.state() == QProcess.ProcessState.NotRunning:
            self._health_timer.stop()
            return

        self._health_attempts += 1
        if self._health_attempts > 150:  # ~120 seconds timeout
            self._health_timer.stop()
            self._set_state("error", "Model yükleme zaman aşımına uğradı.")
            return

        for endpoint in ("/health", "/v1/models"):
            url = f"{self.base_url}{endpoint}"
            try:
                req = urllib.request.Request(url, method="GET")
                with urllib.request.urlopen(req, timeout=1.0) as resp:
                    if resp.status == 200:
                        body = resp.read().decode("utf-8", errors="replace")
                        if endpoint == "/health":
                            try:
                                data = json.loads(body)
                                if data.get("status") == "loading model":
                                    return
                            except json.JSONDecodeError:
                                pass
                        self._health_timer.stop()
                        self._set_state("running", f"Model hazır: {self.model_name}")
                        self.model_ready.emit(self._model_path)
                        return
            except (urllib.error.URLError, TimeoutError, OSError):
                continue
