"""Choose chunk sizes from the memory actually available on the device.

On Jetson, CPU and GPU share the same RAM, so MemAvailable from /proc/meminfo
covers both. Inside Docker without a memory limit it shows the host's values.
"""

import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger("memory")

MB = 1024 * 1024


def available_bytes() -> int:
    """Memory that can be used right now (also respects a Docker memory limit, if set)."""
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                available = int(line.split()[1]) * 1024
                break

    # cgroup v2 limit (only set when the container has a memory limit)
    limit_file = Path("/sys/fs/cgroup/memory.max")
    usage_file = Path("/sys/fs/cgroup/memory.current")
    if limit_file.exists() and usage_file.exists():
        limit = limit_file.read_text().strip()
        if limit != "max":
            available = min(available, int(limit) - int(usage_file.read_text()))
    return available


class MemoryWatch:
    """Context manager: measures how much available memory dropped while it was active."""

    def __init__(self, interval: float = 0.25):
        self.interval = interval
        self.peak_bytes = 0

    def __enter__(self):
        self._start = available_bytes()
        self._lowest = self._start
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def _sample(self):
        while not self._stop.wait(self.interval):
            self._lowest = min(self._lowest, available_bytes())

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        self._lowest = min(self._lowest, available_bytes())
        self.peak_bytes = max(self._start - self._lowest, 0)


class ChunkPlanner:
    """Picks the next chunk length from free memory and the measured cost per second of audio."""

    def __init__(self):
        self.reserve = int(os.getenv("MEMORY_RESERVE_MB", "2048")) * MB
        self.min_seconds = float(os.getenv("CHUNK_MIN_SECONDS", "60"))
        self.max_seconds = float(os.getenv("CHUNK_MAX_SECONDS", "900"))
        # Cautious starting estimate; corrected after every chunk
        self.bytes_per_second = 1 * MB

    def next_chunk_seconds(self) -> float:
        free = available_bytes()
        budget = free - self.reserve
        # Use only half of the budget, to leave room for short peaks
        seconds = 0.5 * budget / self.bytes_per_second
        seconds = max(self.min_seconds, min(self.max_seconds, seconds))
        if budget <= 0:
            logger.warning("Only %d MB free (reserve %d MB): using minimum chunk",
                           free // MB, self.reserve // MB)
        logger.info("Free: %d MB, cost: %.2f MB/s -> chunk %.0fs",
                    free // MB, self.bytes_per_second / MB, seconds)
        return seconds

    def update(self, peak_bytes: int, seconds: float) -> None:
        """Learn from a finished chunk; only ever increases (stays cautious)."""
        if seconds > 0:
            measured = peak_bytes / seconds
            self.bytes_per_second = max(self.bytes_per_second, measured)
            logger.info("Chunk used %d MB peak (%.2f MB/s)", peak_bytes // MB, measured / MB)