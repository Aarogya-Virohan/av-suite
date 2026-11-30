from __future__ import annotations

import asyncio
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from time import monotonic
from typing import AsyncIterator, Callable

from app.services.assistant.errors import (
    SessionExpired,
    SessionNotFound,
    SessionOwnershipError,
)

IDLE_TTL_SECONDS = 15 * 60
ABSOLUTE_TTL_SECONDS = 60 * 60
MAX_RETAINED_MESSAGES = 6


@dataclass(slots=True)
class Conversation:
    id: str
    user_id: str
    clinic_id: str
    created_at: float
    last_access: float
    messages: list[dict[str, str]] = field(default_factory=list)
    patient_refs: dict[str, str] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class InMemoryConversationStore:
    """Single-process, ephemeral conversation store. No disk or DB persistence."""

    def __init__(self, *, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._sessions: dict[str, Conversation] = {}
        self._guard = asyncio.Lock()

    def _expired(self, session: Conversation, now: float) -> bool:
        return (
            now - session.last_access >= IDLE_TTL_SECONDS
            or now - session.created_at >= ABSOLUTE_TTL_SECONDS
        )

    def _prune_expired(self, now: float, preserve_id: str | None = None) -> None:
        for session_id, session in list(self._sessions.items()):
            if (
                session_id != preserve_id
                and self._expired(session, now)
                and not session.lock.locked()
            ):
                self._sessions.pop(session_id, None)

    @asynccontextmanager
    async def turn(
        self,
        *,
        conversation_id: str | None,
        user_id: str,
        clinic_id: str,
    ) -> AsyncIterator[Conversation]:
        now = self._clock()
        async with self._guard:
            self._prune_expired(now, preserve_id=conversation_id)
            if conversation_id is None:
                session_id = secrets.token_urlsafe(32)
                session = Conversation(
                    id=session_id,
                    user_id=user_id,
                    clinic_id=clinic_id,
                    created_at=now,
                    last_access=now,
                )
                self._sessions[session_id] = session
            else:
                session = self._sessions.get(conversation_id)
                if session is None:
                    raise SessionNotFound("Conversation was not found.")
        if session.user_id != user_id or session.clinic_id != clinic_id:
            raise SessionOwnershipError("Conversation does not belong to this user and clinic.")

        async with session.lock:
            now = self._clock()
            if self._expired(session, now):
                async with self._guard:
                    self._sessions.pop(session.id, None)
                raise SessionExpired("Conversation has expired.")
            # Recheck ownership after waiting for the per-session lock.
            if session.user_id != user_id or session.clinic_id != clinic_id:
                raise SessionOwnershipError("Conversation does not belong to this user and clinic.")
            session.last_access = now
            try:
                yield session
            finally:
                session.last_access = self._clock()

    def append_exchange(self, session: Conversation, user_message: str, answer: str) -> None:
        session.messages.extend(
            [{"role": "user", "content": user_message}, {"role": "assistant", "content": answer}]
        )
        session.messages = session.messages[-MAX_RETAINED_MESSAGES:]

    async def clear(self, *, conversation_id: str, user_id: str, clinic_id: str) -> None:
        async with self.turn(
            conversation_id=conversation_id, user_id=user_id, clinic_id=clinic_id
        ) as session:
            session.messages.clear()
            session.patient_refs.clear()


conversation_store = InMemoryConversationStore()
