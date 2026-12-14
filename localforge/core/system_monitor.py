"""Lightweight real-time CPU, RAM, GPU, VRAM, and temperature monitor for Windows."""

from __future__ import annotations

import ctypes
import subprocess
from dataclasses import dataclass


@dataclass
class SystemStats:
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    ram_avail_gb: float = 0.0
    cpu_percent: float | None = None
    cpu_temp_c: float | None = None
    vram_used_gb: float = 0.0
    vram_total_gb: float = 0.0
    gpu_util_percent: float | None = None
    gpu_temp_c: float | None = None
    gpu_name: str = "CPU"


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]


_prev_cpu_times: tuple[int, int, int] | None = None


def _read_cpu_percent() -> float | None:
    global _prev_cpu_times
    try:
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(  # type: ignore[attr-defined]
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return None
        i = (idle.dwHighDateTime << 32) | idle.dwLowDateTime
        k = (kernel.dwHighDateTime << 32) | kernel.dwLowDateTime
        u = (user.dwHighDateTime << 32) | user.dwLowDateTime
        if _prev_cpu_times is None:
            _prev_cpu_times = (i, k, u)
            return None
        pi, pk, pu = _prev_cpu_times
        _prev_cpu_times = (i, k, u)
        total = (k - pk) + (u - pu)
        if total <= 0:
            return None
        busy = total - (i - pi)
        return round(max(0.0, min(100.0, (busy / total) * 100.0)), 1)
    except Exception:
        return None


def get_system_stats() -> SystemStats:
    """Return real CPU, RAM, NVIDIA GPU/VRAM, and temperature stats."""
    stats = SystemStats()
    stats.cpu_percent = _read_cpu_percent()

    try:
        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):  # type: ignore[attr-defined]
            total = mem.ullTotalPhys / (1024**3)
            avail = mem.ullAvailPhys / (1024**3)
            stats.ram_total_gb = round(total, 1)
            stats.ram_avail_gb = round(avail, 1)
            stats.ram_used_gb = round(total - avail, 1)
    except Exception:
        pass

    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode("utf-8", errors="replace").strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            if len(parts) >= 5:
                stats.gpu_name = parts[0]
                stats.vram_used_gb = round(float(parts[1]) / 1024.0, 1)
                stats.vram_total_gb = round(float(parts[2]) / 1024.0, 1)
                stats.gpu_util_percent = float(parts[3]) if parts[3].replace(".", "").isdigit() else None
                stats.gpu_temp_c = float(parts[4]) if parts[4].replace(".", "").isdigit() else None
    except Exception:
        pass

    return stats


def estimate_model_memory_gb(model_size_bytes: int, ctx_size: int = 4096) -> tuple[float, float]:
    """Return (estimated_total_gb, estimated_kv_cache_gb) for a GGUF model."""
    weights_gb = (model_size_bytes / (1024**3)) * 1.1
    kv_cache_gb = (ctx_size / 4096.0) * 0.5
    return round(weights_gb + kv_cache_gb, 2), round(kv_cache_gb, 2)


def recommend_model_settings(model_size_bytes: int, stats: SystemStats) -> dict[str, object]:
    """Recommend ctx_size, gpu_layers, and any memory warning based on hardware."""
    ctx_size = 4096
    total_gb, kv_gb = estimate_model_memory_gb(model_size_bytes, ctx_size)
    free_vram = max(0.0, stats.vram_total_gb - stats.vram_used_gb)

    if stats.vram_total_gb <= 0:
        gpu_layers = 0
    elif total_gb <= free_vram * 0.9:
        gpu_layers = -1
    elif free_vram > 1.0:
        ratio = min(0.95, free_vram / max(0.1, total_gb))
        gpu_layers = max(1, int(32 * ratio))
    else:
        gpu_layers = 0

    warning = ""
    if total_gb > (stats.ram_avail_gb + free_vram):
        warning = (
            f"Tahmini bellek ihtiyacı ({total_gb} GB) kullanılabilir RAM+VRAM "
            f"({round(stats.ram_avail_gb + free_vram, 1)} GB) miktarını aşıyor."
        )

    return {
        "ctx_size": ctx_size,
        "gpu_layers": gpu_layers,
        "estimated_gb": total_gb,
        "kv_cache_gb": kv_gb,
        "warning": warning,
    }
