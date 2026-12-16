"""内存登录限速（按 IP 滑动失败窗口，重启清零）。"""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class RateLimiter:
    """记录每个 key 在窗口内的失败时间戳。"""

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float, window_seconds: int) -> deque[float]:
        bucket = self._failures.get(key)
        if bucket is None:
            bucket = deque()
            self._failures[key] = bucket
        cutoff = now - max(1, int(window_seconds))
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            self._failures.pop(key, None)
            bucket = deque()
            self._failures[key] = bucket
        return bucket

    def retry_after(self, key: str, max_attempts: int, window_seconds: int) -> int | None:
        """若已超限，返回建议的 ``Retry-After`` 秒数（>=1）；否则 None。"""

        now = time.time()
        with self._lock:
            bucket = self._prune(key, now, window_seconds)
            if len(bucket) < max(1, int(max_attempts)):
                return None
            oldest = bucket[0]
            wait = oldest + int(window_seconds) - now
            return max(1, int(math.ceil(wait)))

    def record_failure(self, key: str, window_seconds: int) -> None:
        now = time.time()
        with self._lock:
            bucket = self._prune(key, now, window_seconds)
            bucket.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()
