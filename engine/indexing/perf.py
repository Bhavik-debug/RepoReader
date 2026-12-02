"""Indexing performance instrumentation.

Collects wall-clock time per pipeline stage, counters, and per-batch embedding durations. The report contains
only timings and counts: never file contents, paths of private files, secrets or keys.
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager

STAGES = ("download", "extract", "discover", "read", "redact", "diff", "parse", "chunk", "stage_sources", "embed_reuse", "embed",
          "vector_upsert", "vector_delete", "catalog", "graph", "manifest", "finalize")


class IndexTimer:
    def __init__(self) -> None:
        self.t0 = time.perf_counter()
        self.stages: dict[str, float] = {}
        self.counts: dict[str, int] = {}
        self.batch_s: list[float] = []

    @contextmanager
    def stage(self, name: str):
        t = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, time.perf_counter() - t)

    def add(self, name: str, seconds: float) -> None:
        self.stages[name] = self.stages.get(name, 0.0) + seconds

    def count(self, name: str, n: int = 1) -> None:
        self.counts[name] = self.counts.get(name, 0) + n

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self.t0

    def report(self) -> dict:
        b = self.batch_s
        return {
            "total_s": round(self.elapsed, 3),
            "stages_s": {k: round(v, 3) for k, v in sorted(self.stages.items(), key=lambda kv: STAGES.index(kv[0])
                                                              if kv[0] in STAGES else 99)},
            "counts": dict(sorted(self.counts.items())),
            "embed_batches": {"n": len(b), "mean_s": round(sum(b) / len(b), 3) if b else None,
                              "max_s": round(max(b), 3) if b else None},
            "peak_rss_mb": peak_rss_mb(),
        }


def peak_rss_mb() -> float | None:
    """Peak resident memory of this process (MB), or None where unsupported."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return None
            return round(pmc.PeakWorkingSetSize / 1e6, 1)
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:  # noqa: BLE001
        return None
