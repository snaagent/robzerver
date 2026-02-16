"""System metrics collector: CPU, RAM, disk, temperature, network."""

from __future__ import annotations

import asyncio
import platform
import time
from typing import TYPE_CHECKING

import psutil

if TYPE_CHECKING:
    from robzerver.store.db import MetricRecord


class SystemCollector:
    """Collects OS-level system metrics."""

    def __init__(self, interval: float = 1.0):
        self.interval = interval
        self._running = False
        self._callbacks: list = []

    def on_metric(self, callback) -> None:
        """Register a callback for new metrics: callback(MetricRecord)."""
        self._callbacks.append(callback)

    def _emit(self, record: MetricRecord) -> None:
        for cb in self._callbacks:
            cb(record)

    def collect_once(self) -> list[MetricRecord]:
        """Collect all system metrics once. Returns list of MetricRecord."""
        from robzerver.store.db import MetricRecord

        now = time.time()
        records: list[MetricRecord] = []

        # CPU
        cpu_percent = psutil.cpu_percent(interval=None)
        records.append(MetricRecord(
            timestamp=now, source="system", name="cpu_percent", value=cpu_percent,
        ))

        cpu_freq = psutil.cpu_freq()
        if cpu_freq:
            records.append(MetricRecord(
                timestamp=now, source="system", name="cpu_freq_mhz", value=cpu_freq.current,
            ))

        # Per-core CPU
        per_cpu = psutil.cpu_percent(interval=None, percpu=True)
        for i, pct in enumerate(per_cpu):
            records.append(MetricRecord(
                timestamp=now, source="system", name=f"cpu_percent_core{i}", value=pct,
            ))

        # Memory
        mem = psutil.virtual_memory()
        records.append(MetricRecord(
            timestamp=now, source="system", name="memory_percent", value=mem.percent,
        ))
        records.append(MetricRecord(
            timestamp=now, source="system", name="memory_used_mb",
            value=round(mem.used / (1024 * 1024), 1),
        ))
        records.append(MetricRecord(
            timestamp=now, source="system", name="memory_total_mb",
            value=round(mem.total / (1024 * 1024), 1),
        ))

        # Swap
        swap = psutil.swap_memory()
        records.append(MetricRecord(
            timestamp=now, source="system", name="swap_percent", value=swap.percent,
        ))

        # Disk
        disk = psutil.disk_usage("/")
        records.append(MetricRecord(
            timestamp=now, source="system", name="disk_percent", value=disk.percent,
        ))
        records.append(MetricRecord(
            timestamp=now, source="system", name="disk_free_gb",
            value=round(disk.free / (1024**3), 1),
        ))

        # Disk I/O
        try:
            disk_io = psutil.disk_io_counters()
            if disk_io:
                records.append(MetricRecord(
                    timestamp=now, source="system", name="disk_read_bytes",
                    value=disk_io.read_bytes,
                ))
                records.append(MetricRecord(
                    timestamp=now, source="system", name="disk_write_bytes",
                    value=disk_io.write_bytes,
                ))
        except Exception:
            pass

        # Network I/O
        try:
            net_io = psutil.net_io_counters()
            if net_io:
                records.append(MetricRecord(
                    timestamp=now, source="system", name="net_bytes_sent",
                    value=net_io.bytes_sent,
                ))
                records.append(MetricRecord(
                    timestamp=now, source="system", name="net_bytes_recv",
                    value=net_io.bytes_recv,
                ))
        except Exception:
            pass

        # Temperature
        try:
            temps = psutil.sensors_temperatures()
            for sensor_name, entries in temps.items():
                for entry in entries:
                    label = entry.label or "temp"
                    records.append(MetricRecord(
                        timestamp=now,
                        source="system",
                        name=f"temp_{sensor_name}_{label}",
                        value=entry.current,
                        labels={"sensor": sensor_name, "label": label},
                    ))
        except (AttributeError, Exception):
            # Not available on macOS
            pass

        # Load average (Unix only)
        if platform.system() != "Windows":
            load1, load5, load15 = psutil.getloadavg()
            records.append(MetricRecord(
                timestamp=now, source="system", name="load_avg_1min", value=load1,
            ))
            records.append(MetricRecord(
                timestamp=now, source="system", name="load_avg_5min", value=load5,
            ))

        # Process count
        records.append(MetricRecord(
            timestamp=now, source="system", name="process_count",
            value=len(psutil.pids()),
        ))

        return records

    async def run(self) -> None:
        """Run the collector loop."""
        self._running = True
        # Warm up CPU percent measurement
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)

        while self._running:
            records = self.collect_once()
            for record in records:
                self._emit(record)
            await asyncio.sleep(self.interval)

    def stop(self) -> None:
        self._running = False
