from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from openpyxl import Workbook, load_workbook


class ExcelReporter:
    HEADERS = (
        "timestamp_utc",
        "call_sid",
        "caller_phone",
        "user_phone",
        "axial_code",
        "axial_description",
        "caller_transcript",
        "routed_to_user",
    )

    def __init__(self, file_path: str) -> None:
        self.path = Path(file_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._ensure_file()

    def _ensure_file(self) -> None:
        if self.path.exists():
            return
        wb = Workbook()
        ws = wb.active
        ws.title = "calls"
        ws.append(self.HEADERS)
        wb.save(self.path)

    def append_row(
        self,
        *,
        call_sid: str,
        caller_phone: str,
        user_phone: str,
        axial_code: str,
        axial_description: str,
        caller_transcript: str,
        routed_to_user: bool,
    ) -> None:
        with self._lock:
            wb = load_workbook(self.path)
            ws = wb["calls"]
            ws.append(
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    call_sid,
                    caller_phone,
                    user_phone,
                    axial_code,
                    axial_description,
                    caller_transcript,
                    "yes" if routed_to_user else "no",
                )
            )
            wb.save(self.path)
