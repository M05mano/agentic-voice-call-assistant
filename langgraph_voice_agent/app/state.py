from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock


@dataclass
class CallContext:
    call_sid: str
    caller_phone: str
    turns: int = 0
    transcripts: list[str] = field(default_factory=list)
    awaiting_callback_details: bool = False
    callback_requested: bool = False


class InMemoryCallStore:
    def __init__(self) -> None:
        self._data: dict[str, CallContext] = {}
        self._lock = Lock()

    def get_or_create(self, call_sid: str, caller_phone: str) -> CallContext:
        with self._lock:
            if call_sid not in self._data:
                self._data[call_sid] = CallContext(call_sid=call_sid, caller_phone=caller_phone)
            return self._data[call_sid]

    def delete(self, call_sid: str) -> None:
        with self._lock:
            self._data.pop(call_sid, None)
