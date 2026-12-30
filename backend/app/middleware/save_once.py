"""One save, one record (BT-B5).

A save can reach the server while its answer gets lost on the way back. The
person sees "could not reach the server", saves again, and the record is there
twice. The browser therefore sends a random `Idempotency-Key` with every new
record and repeats the key when it never got an answer.

How it works:
- `claim_save` runs before the route. Is there already a finished save with this
  key? Then the route does not run: the person gets the first answer again, or a
  plain sentence when the answer may not be kept or the form was changed.
- Otherwise the key is written in the request's OWN session, together with the
  first row the route writes (`before_flush`). Key and record are committed or
  rolled back together, so a stored key always means "this was saved". Services
  that commit in the middle of a request need no change.
- The answer is added when the request ends. If the server stops in between, the
  key is there without an answer: the person is told that the first save went
  through, and nothing is saved twice.

No key, an unknown key or a route that is not in RULES: everything as without
this file. Stored answers can hold patient data: they are kept for a day, belong
to one person of one clinic (or one public page), and are never logged.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import re
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import delete, event, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.database import get_db
from app.models import SaveOnceKey

logger = logging.getLogger(__name__)

HEADER = b"idempotency-key"
KEEP_FOR = timedelta(hours=24)
# Longer answers are not kept; the person then gets the plain sentence.
MAX_ANSWER_BYTES = 256 * 1024
# A second try waits this long for the first one to finish.
WAIT_SECONDS = 8.0
WAIT_STEP = 0.25
# The first save is committed but its answer is not stored yet: a short moment.
ANSWER_WAIT_SECONDS = 1.5

ALREADY_SAVED = "ALREADY_SAVED"
STILL_SAVING = "STILL_SAVING"
MSG_ALREADY = "Your first save went through. Check the list before you save again."
MSG_STILL = "Your first save is still running. Please wait a moment and try again."

_KEY = re.compile(r"^[A-Za-z0-9_-]{16,80}$")
_ID = r"[0-9a-fA-F-]{32,36}"


@dataclass(frozen=True)
class Rule:
    """One route that creates a record. `needs` is the right the route itself asks for."""

    path: re.Pattern[str]
    needs: str | None
    # False: the answer holds a link with a token or photographs and is never stored.
    keep_answer: bool = True
    message: str = MSG_ALREADY
    # Part of the body that differs in every try and says nothing about the record.
    ignore: re.Pattern[bytes] | None = None


def _rule(path: str, needs: str | None, **kw) -> Rule:
    return Rule(re.compile(f"^{re.escape(settings.API_V1_PREFIX)}{path.replace('{id}', _ID)}$"), needs, **kw)


ADMIN = "admin role"
RULES: tuple[Rule, ...] = (
    _rule("/payments", "payments.record"),
    _rule("/invoices/{id}/payments", "payments.record"),
    _rule("/invoices", "invoices.create"),
    _rule("/packages", "packages.create"),
    _rule("/patients/{id}/packages", "packages.assign"),
    _rule("/patients", "patients.create"),
    _rule("/leads", "leads.create"),
    _rule("/leads/{id}/convert", "leads.convert"),
    _rule("/appointments", "appointments.create"),
    _rule("/treatments", "treatments.create"),
    _rule("/assessments", "assessments.create"),
    _rule("/settings/fee-items", ADMIN),
    _rule("/prescriptions", "prescriptions.create"),
    _rule(
        "/psychosocial/assignments/{id}/share",
        "screening.view",
        keep_answer=False,
        message="The report is already shared, but the link did not reach this page. "
        "Stop that sharing in the patient's list, then share again to get a new link.",
    ),
    _rule("/psychosocial/sessions/{id}/referral-actions", "screening.refer"),
    _rule("/psychosocial/settings/referral-contacts", "screening.configure"),
    _rule(
        "/posture/report",
        "posture.create",
        keep_answer=False,
        message="This report is already saved. Open it from the patient's saved reports.",
    ),
    _rule(
        "/booking/request",
        None,
        message="Your first form reached the clinic. To change something, please call the clinic.",
        # The security check gives a new token for every try.
        ignore=re.compile(rb',?\s*"turnstile_token"\s*:\s*(?:null|"[^"]*")'),
    ),
)


def rule_for(path: str) -> Rule | None:
    return next((r for r in RULES if r.path.match(path)), None)


class _BodyHash:
    """SHA-256 of the body as it is read. The boundary of a multipart form is
    random for every request, so it is left out."""

    # `ignore` is looked for in the first part of the body only, where the form's data is.
    HEAD_BYTES = 128 * 1024

    def __init__(self, content_type: str, ignore: re.Pattern[bytes] | None = None) -> None:
        m = re.search(r'boundary="?([^";]+)"?', content_type) if content_type.startswith("multipart/") else None
        self._skip = m.group(1).encode("latin-1") if m else b""
        self._hash = hashlib.sha256()
        self._tail = b""
        self._ignore = ignore
        self._head = b""
        self.size = 0
        self.done = False

    def feed(self, chunk: bytes, more: bool) -> None:
        self.size += len(chunk)
        if self._ignore:
            self._head += chunk
            if more and len(self._head) < self.HEAD_BYTES:
                return
            chunk, self._head, self._ignore = self._ignore.sub(b"", self._head), b"", None
        if self._skip:
            data = (self._tail + chunk).replace(self._skip, b"")
            keep = len(self._skip) - 1
            self._tail = data[-keep:] if keep else b""
            self._hash.update(data[: len(data) - len(self._tail)])
        else:
            self._hash.update(chunk)
        if not more:
            self._hash.update(self._tail)
            self._tail = b""
            self.done = True

    def value(self) -> str | None:
        return self._hash.hexdigest() if self.done else None


@dataclass
class Claim:
    rule: Rule
    key: str
    method: str
    path: str
    query: str
    body: _BodyHash
    id: str = ""
    clinic_id: uuid.UUID | None = None
    attempt: uuid.UUID = field(default_factory=uuid.uuid4)
    # The key row is in the open transaction / is committed.
    pending: bool = False
    committed: bool = False
    # Undoes _write_with_first_row when the request is over.
    release: Callable[[], None] | None = None


class SavedBefore(Exception):
    """The first save with this key is finished: answer without running the route."""

    def __init__(self, response: Response) -> None:
        super().__init__("saved before")
        self.response = response


def _refuse(code: str, message: str) -> SavedBefore:
    return SavedBefore(JSONResponse(status_code=409, content={"detail": {"code": code, "message": message}}))


async def saved_before_handler(request: Request, exc: SavedBefore) -> Response:
    return exc.response


class SaveOnceMiddleware:
    """Reads the key and keeps the answer. Sits directly inside
    CommitBeforeResponseMiddleware, which commits the stored answer."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        claim = self._claim(scope) if scope["type"] == "http" and scope["method"] == "POST" else None
        if claim is None:
            await self.app(scope, receive, send)
            return
        scope.setdefault("state", {})["save_claim"] = claim

        async def reading() -> Message:
            message = await receive()
            if message["type"] == "http.request" and not claim.body.done:
                claim.body.feed(message.get("body", b""), message.get("more_body", False))
            return message

        start: Message | None = None
        parts: list[bytes] = []

        async def answering(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start" and message["status"] < 400 and (claim.pending or claim.committed):
                start = message  # held back until the answer is stored
                return
            if start is None:
                await send(message)
                return
            parts.append(message.get("body", b""))
            if message.get("more_body", False):
                return
            held, start = start, None
            body = b"".join(parts)
            await _store_answer(scope, claim, held["status"], body)
            await send(held)
            await send({"type": "http.response.body", "body": body})

        try:
            await self.app(scope, reading, answering)
        finally:
            if claim.release:
                claim.release()

    @staticmethod
    def _claim(scope: Scope) -> Claim | None:
        headers = dict(scope["headers"])
        key = headers.get(HEADER, b"").decode("latin-1").strip()
        rule = rule_for(scope["path"]) if _KEY.match(key) else None
        if rule is None:
            return None
        return Claim(
            rule=rule,
            key=key,
            method=scope["method"],
            path=scope["path"],
            query=scope.get("query_string", b"").decode("latin-1"),
            body=_BodyHash(headers.get(b"content-type", b"").decode("latin-1"), rule.ignore),
        )


async def _store_answer(scope: Scope, claim: Claim, status: int, body: bytes) -> None:
    """Never turns a finished save into an error: without a stored answer a second
    try gets the plain sentence."""
    session = scope.get("state", {}).get("db_session")
    if session is None:
        return
    values: dict = {"body_hash": claim.body.value()}
    if claim.rule.keep_answer and len(body) <= MAX_ANSWER_BYTES:
        values.update(status=status, answer=body.decode("utf-8"))
    try:
        async with session.begin_nested():
            await session.execute(
                update(SaveOnceKey)
                .where(SaveOnceKey.id == claim.id, SaveOnceKey.attempt == claim.attempt)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
    except Exception as exc:
        logger.error("Answer of a finished save could not be kept (%s)", type(exc).__name__)


# ------------------------------------------------------------------ before the route


async def claim_save(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    """Dependency of every API route; does nothing unless SaveOnceMiddleware found a key."""
    claim: Claim | None = getattr(request.state, "save_claim", None)
    if claim is None:
        return
    if claim.rule.needs is None:
        owner = f"public?{claim.query}"
    else:
        user_id = getattr(request.state, "user_id", None)
        clinic_id = getattr(request.state, "clinic_id", None)
        if not user_id or not clinic_id:
            return  # the route itself answers 401
        owner = f"{clinic_id}/{user_id}"
        try:
            claim.clinic_id = uuid.UUID(str(clinic_id))
        except ValueError:
            return
    claim.id = hashlib.sha256("\n".join((owner, claim.method, claim.path, claim.key)).encode()).hexdigest()

    try:
        row = await _finished(db, claim)
    except ProgrammingError:
        # The table is not there yet (server newer than its database): as without a key.
        await db.rollback()
        logger.error("save_once_keys is missing; saves are not protected against repeats")
        return
    if row is not None:
        await _answer_again(request, db, claim, row)
    if claim.rule.needs is None:
        # The public form is read after this and can be a slow upload: hold no connection
        # meanwhile. Two at the same moment are still stopped by the primary key.
        await db.rollback()
    _write_with_first_row(db.sync_session, claim)


async def _finished(db: AsyncSession, claim: Claim) -> SaveOnceKey | None:
    """The row of a first save, waiting for one that is still running. The lock is
    held until this request's first commit; while waiting no connection is held."""
    lock = int.from_bytes(bytes.fromhex(claim.id[:16]), "big", signed=True)
    waited = 0.0
    while not await db.scalar(select(func.pg_try_advisory_xact_lock(lock))):
        await db.rollback()
        if waited >= WAIT_SECONDS:
            raise _refuse(STILL_SAVING, MSG_STILL)
        await asyncio.sleep(WAIT_STEP)
        waited += WAIT_STEP

    find = select(SaveOnceKey).where(
        SaveOnceKey.id == claim.id, SaveOnceKey.created_at > datetime.now(timezone.utc) - KEEP_FOR
    )
    row = await db.scalar(find)
    waited = 0.0
    while row is not None and row.answer is None and row.body_hash is None and waited < ANSWER_WAIT_SECONDS:
        # Saved a moment ago, its answer is on the way, or the server stopped in between.
        if row.created_at < datetime.now(timezone.utc) - timedelta(seconds=10):
            break
        await db.rollback()
        await asyncio.sleep(WAIT_STEP)
        waited += WAIT_STEP
        row = await db.scalar(find.execution_options(populate_existing=True))
    return row


async def _answer_again(request: Request, db: AsyncSession, claim: Claim, row: SaveOnceKey) -> None:
    status, answer, body_hash = row.status, row.answer, row.body_hash
    if claim.rule.needs is not None:
        await _check_rights(request, db, claim.rule.needs)
    if not claim.body.done:
        # This route reads its body itself, so it was not read yet. No connection is held meanwhile.
        await db.rollback()
        async for _ in request.stream():
            if claim.body.size > 64 * 1024 * 1024:
                break
    if answer is None or status is None or body_hash is None or claim.body.value() != body_hash:
        raise _refuse(ALREADY_SAVED, claim.rule.message)
    raise SavedBefore(Response(content=answer, status_code=status, media_type="application/json"))


async def _check_rights(request: Request, db: AsyncSession, needs: str) -> None:
    """The same checks as in front of the route: an account that was closed or lost
    the right since the first save does not get the stored answer."""
    from app.core import dependencies as deps

    token = (request.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
    context = await deps.get_authenticated_context(token, db, request)
    if needs == ADMIN:
        await deps.require_admin(context)
        return
    deps.require_capability(needs)(await deps.get_permission_context(context, db))


def _write_with_first_row(session: Session, claim: Claim) -> None:
    def before_flush(sync_session: Session, *_: object) -> None:
        if claim.pending or claim.committed:
            return
        connection = sync_session.connection()
        connection.execute(
            delete(SaveOnceKey).where(
                SaveOnceKey.id == claim.id, SaveOnceKey.created_at <= datetime.now(timezone.utc) - KEEP_FOR
            )
        )
        connection.execute(
            insert(SaveOnceKey)
            .values(id=claim.id, clinic_id=claim.clinic_id, attempt=claim.attempt)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        owner = connection.scalar(select(SaveOnceKey.attempt).where(SaveOnceKey.id == claim.id))
        if owner != claim.attempt:
            # Another request with this key wrote first. Nothing of this one is kept.
            raise _refuse(STILL_SAVING, MSG_STILL)
        claim.pending = True

    def after_rollback(_: Session) -> None:
        # After a savepoint too: the next flush looks the row up again.
        claim.pending = False

    def after_commit(sync_session: Session) -> None:
        # Also called when a savepoint ends; only the real commit counts.
        if claim.pending and not sync_session.in_nested_transaction():
            claim.pending, claim.committed = False, True

    listeners = (("before_flush", before_flush), ("after_rollback", after_rollback), ("after_commit", after_commit))
    for name, fn in listeners:
        event.listen(session, name, fn)

    def release() -> None:
        for name, fn in listeners:
            event.remove(session, name, fn)

    claim.release = release


# ------------------------------------------------------------------ clean-up

# Stored answers can hold patient data, so the server itself deletes them; it does
# not depend on a cron job (app/scripts/daily_jobs.py does the same, if it runs).
CLEAN_EVERY = 60 * 60.0
# The first round comes shortly after the start, never as part of it. The random part
# keeps the workers apart.
CLEAN_FIRST = (5.0, 30.0)
CLEAN_BATCH = 500
# One batch takes milliseconds. Longer means that the database hangs: give the connection back.
CLEAN_TIMEOUT = 15.0


async def delete_old_keys(sessionmaker, *, apply: bool) -> int:
    """Deletes in small transactions of its own. SKIP LOCKED: two cleaners, or a
    cleaner and a save, never wait for each other."""
    old = SaveOnceKey.created_at <= datetime.now(timezone.utc) - KEEP_FOR
    if not apply:
        async with sessionmaker() as session:
            return int(await session.scalar(select(func.count()).select_from(SaveOnceKey).where(old)) or 0)
    batch = select(SaveOnceKey.id).where(old).limit(CLEAN_BATCH).with_for_update(skip_locked=True).cte("batch")
    statement = (
        delete(SaveOnceKey)
        .where(SaveOnceKey.id.in_(select(batch.c.id)))
        .execution_options(synchronize_session=False)
    )
    total = 0
    while True:
        async with asyncio.timeout(CLEAN_TIMEOUT):
            async with sessionmaker() as session:
                count = int((await session.execute(statement)).rowcount or 0)
                await session.commit()
        total += count
        if count < CLEAN_BATCH:
            return total


async def _clean_for_ever(sessionmaker) -> None:
    await asyncio.sleep(random.uniform(*CLEAN_FIRST))
    while True:
        try:
            await delete_old_keys(sessionmaker, apply=True)
        except Exception as exc:
            # Table not there yet, database away, pool busy: the next round tries again. Only the
            # kind of error is logged; the text of a database error can hold data.
            logger.warning("Old save keys could not be deleted (%s); trying again later", type(exc).__name__)
        await asyncio.sleep(CLEAN_EVERY)


@asynccontextmanager
async def cleaning_old_keys(sessionmaker) -> AsyncIterator[None]:
    """Runs the clean-up next to the server, from its start to its shutdown."""
    task = asyncio.create_task(_clean_for_ever(sessionmaker), name="save-once-clean-up")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.wait([task])
