"""A tiny daily request counter, to protect your free API quota on a public demo."""
import json
import threading
from datetime import datetime, timezone
from pathlib import Path


class DailyLimiter:
    def __init__(self, path: Path, limit: int):
        self.path = Path(path)
        self.limit = limit
        self._lock = threading.Lock()

    def _today(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
            if data.get("date") == self._today():
                return data
        except (OSError, ValueError):
            pass
        return {"date": self._today(), "count": 0}

    def remaining(self) -> int:
        with self._lock:
            return max(0, self.limit - self._load()["count"])

    def try_acquire(self) -> bool:
        """Use one request from today's budget. Returns False if the budget is used up."""
        with self._lock:
            data = self._load()
            if data["count"] >= self.limit:
                return False
            data["count"] += 1
            try:
                self.path.write_text(json.dumps(data))
            except OSError:
                pass  # read-only file system: fail open rather than crash
            return True
