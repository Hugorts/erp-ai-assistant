"""LRU session store adapted from the 1.1 release: TTL and no logging of IDs."""

from collections import OrderedDict, deque
from collections.abc import Callable
from threading import Lock
from time import monotonic


class DialogHistory:
    """One process. The API records route/filter metadata, never a transcript."""

    def __init__(
        self,
        max_size: int = 10,
        max_sessions: int = 128,
        ttl: float = 1800,
        clock: Callable[[], float] = monotonic,
    ):
        self._max_size = max_size
        self._max_sessions = max_sessions
        self._ttl = ttl
        self._clock = clock
        self._histories: OrderedDict[str, deque] = OrderedDict()
        self._expires: dict[str, float] = {}
        self._lock = Lock()

    def _expire(self):
        for sid, deadline in list(self._expires.items()):
            if deadline <= self._clock():
                self._histories.pop(sid, None)
                self._expires.pop(sid, None)

    def add_message(self, session_id: str, role: str, content: str, **metadata):
        with self._lock:
            self._expire()
            if session_id not in self._histories:
                self._histories[session_id] = deque(maxlen=self._max_size)
                while len(self._histories) > self._max_sessions:
                    evicted, _ = self._histories.popitem(last=False)
                    self._expires.pop(evicted, None)
            self._histories.move_to_end(session_id)
            self._histories[session_id].append({"role": role, "content": content, **metadata})
            self._expires[session_id] = self._clock() + self._ttl

    def get_history(self, session_id: str) -> list[dict]:
        with self._lock:
            self._expire()
            return [entry.copy() for entry in self._histories.get(session_id, [])]

    def clear(self, session_id: str):
        with self._lock:
            self._histories.pop(session_id, None)
            self._expires.pop(session_id, None)

    def session_count(self) -> int:
        with self._lock:
            self._expire()
            return len(self._histories)


dialog_history = DialogHistory()
