"""Confirmation gate for sensitive, destructive, or outbound actions."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass
class ConfirmationRequest:
    id: str
    action: str
    summary: str
    details: dict[str, Any]
    created_at: str
    status: str = "pending"  # pending | approved | denied | expired
    decision_note: str = ""
    _event: threading.Event = field(default_factory=threading.Event, repr=False)


class ConfirmationGate:
    """Blocks sensitive actions until the user explicitly approves or denies them."""

    def __init__(self, on_change: Callable[[list[dict[str, Any]]], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._requests: dict[str, ConfirmationRequest] = {}
        self._on_change = on_change

    def _serialize(self, req: ConfirmationRequest) -> dict[str, Any]:
        return {
            "id": req.id,
            "action": req.action,
            "summary": req.summary,
            "details": req.details,
            "created_at": req.created_at,
            "status": req.status,
            "decision_note": req.decision_note,
        }

    def list_pending(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                self._serialize(r)
                for r in self._requests.values()
                if r.status == "pending"
            ]

    def create_request(
        self, action: str, summary: str, details: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        req = ConfirmationRequest(
            id=str(uuid.uuid4())[:8],
            action=action,
            summary=summary,
            details=details or {},
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        with self._lock:
            self._requests[req.id] = req
        self._notify()
        return self._serialize(req)

    def wait_for_decision(self, req_id: str, timeout: float = 120.0) -> bool:
        with self._lock:
            req = self._requests.get(req_id)
        if not req:
            return False
        signaled = req._event.wait(timeout=timeout)
        with self._lock:
            if not signaled and req.status == "pending":
                req.status = "expired"
                self._notify_unlocked()
                return False
            return req.status == "approved"

    def resolve(self, req_id: str, approved: bool, note: str = "") -> dict[str, Any] | None:
        with self._lock:
            req = self._requests.get(req_id)
            if not req:
                return None
            req.status = "approved" if approved else "denied"
            req.decision_note = note
            req._event.set()
            data = self._serialize(req)
        self._notify()
        return data

    def resolve_latest_pending(self, approved: bool, note: str = "") -> dict[str, Any] | None:
        with self._lock:
            pending = [r for r in self._requests.values() if r.status == "pending"]
            if not pending:
                return None
            latest = pending[-1]
        return self.resolve(latest.id, approved=approved, note=note)

    def _notify_unlocked(self) -> None:
        if self._on_change:
            pending = [
                self._serialize(r)
                for r in self._requests.values()
                if r.status == "pending"
            ]
            self._on_change(pending)

    def _notify(self) -> None:
        if self._on_change:
            self._on_change(self.list_pending())
