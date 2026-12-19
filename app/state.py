from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock


@dataclass
class CallContext:
    call_sid: str
    caller_phone: str
    turns: int = 0
    transcripts: list[str] = field(default_factory=list)
    routed_to_user: bool = False
    callback_requested: bool = False
    awaiting_callback_details: bool = False
    callback_offered: bool = False
    callback_offer_count: int = 0
    close_confirmation_pending: bool = False
    close_offer_count: int = 0
    last_axial_code: str = ""
    last_axial_description: str = ""
    last_bridge_text: str = ""
    last_bridge_turn: int = 0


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
