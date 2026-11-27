from __future__ import annotations

import os
import time
from dataclasses import dataclass


@dataclass
class EngineMetrics:
    cpu_percent: float = 0.0
    rss_mb: float = 0.0
    system_cpu_percent: float = 0.0
    system_ram_percent: float = 0.0


class StreamMonitor:
    def __init__(self) -> None:
        self._pid: int | None = None
        self._last_process_cpu: float | None = None
        self._last_process_time: float | None = None
        self._last_system_cpu: tuple[float, float] | None = None

    def sample(self, pid: int | None) -> EngineMetrics:
        now = time.monotonic()
        if pid != self._pid:
            self._pid = pid
            self._last_process_cpu = None
            self._last_process_time = None

        cpu_percent = 0.0
        rss_mb = 0.0
        if pid is not None:
            cpu_seconds = self._process_cpu_seconds(pid)
            rss_mb = self._process_rss_mb(pid)
            if cpu_seconds is not None:
                if self._last_process_cpu is not None and self._last_process_time is not None:
                    elapsed = max(1e-6, now - self._last_process_time)
                    cpu_percent = max(0.0, (cpu_seconds - self._last_process_cpu) / elapsed * 100.0)
                self._last_process_cpu = cpu_seconds
                self._last_process_time = now

        system_cpu, system_ram = self._system_usage(now)
        return EngineMetrics(
            cpu_percent=round(cpu_percent, 1),
            rss_mb=round(rss_mb, 1),
            system_cpu_percent=round(system_cpu, 1),
            system_ram_percent=round(system_ram, 1),
        )

    @staticmethod
    def _process_cpu_seconds(pid: int) -> float | None:
        try:
            stat = open(f"/proc/{pid}/stat", encoding="utf-8").read()
        except (OSError, ValueError):
            return None
        end = stat.rfind(")")
        if end < 0:
            return None
        fields = stat[end + 2 :].split()
        if len(fields) < 13:
            return None
        try:
            ticks = os.sysconf("SC_CLK_TCK")
            return (float(fields[11]) + float(fields[12])) / ticks
        except (ValueError, OSError):
            return None

    @staticmethod
    def _process_rss_mb(pid: int) -> float:
        try:
            with open(f"/proc/{pid}/status", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            return float(parts[1]) / 1024.0
        except (OSError, ValueError):
            return 0.0
        return 0.0

    def _system_usage(self, now: float) -> tuple[float, float]:
        total = idle = 0.0
        try:
            with open("/proc/stat", encoding="utf-8") as handle:
                first = handle.readline().split()
            if first and first[0] == "cpu":
                values = [float(value) for value in first[1:]]
                total = sum(values)
                idle = values[3] + (values[4] if len(values) > 4 else 0.0)
        except (OSError, ValueError):
            return 0.0, self._memory_percent()

        cpu_percent = 0.0
        if self._last_system_cpu is not None:
            last_total, last_idle = self._last_system_cpu
            delta_total = total - last_total
            delta_idle = idle - last_idle
            if delta_total > 0:
                cpu_percent = max(0.0, (delta_total - delta_idle) / delta_total * 100.0)
        self._last_system_cpu = (total, idle)
        return cpu_percent, self._memory_percent()

    @staticmethod
    def _memory_percent() -> float:
        total = available = 0.0
        try:
            with open("/proc/meminfo", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("MemTotal:"):
                        total = float(line.split()[1])
                    elif line.startswith("MemAvailable:"):
                        available = float(line.split()[1])
        except (OSError, ValueError):
            return 0.0
        if total <= 0:
            return 0.0
        return max(0.0, min(100.0, (total - available) / total * 100.0))
