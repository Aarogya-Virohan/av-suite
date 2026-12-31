"""Daily clean-up jobs.

    python -m app.scripts.daily_jobs           dry run: only counts, changes nothing
    python -m app.scripts.daily_jobs --apply   does the work

Each job is one entry in JOBS. A job that fails never stops the others.
Exit code 1 if any job, or any part of a job, failed. Logs hold counts only.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.core.database import AsyncSessionLocal, engine
<<<<<<< HEAD
from app.services.aether_runtime import cleanup_expired
=======
from app.middleware.save_once import delete_old_keys
>>>>>>> origin/dev
from app.services.login_invites import send_unsent
from app.services.request_document_cleanup import run_cleanup
from app.services.subscriptions.reconcile import reconcile

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobOutcome:
    counts: dict[str, int]
    failed: int = 0


@dataclass(frozen=True)
class Job:
    name: str
    run: Callable[[bool], Awaitable[JobOutcome]]


async def _request_document_cleanup(apply: bool) -> JobOutcome:
    result = await run_cleanup(AsyncSessionLocal, apply=apply)
    return JobOutcome(result.as_counts(), failed=result.requests_failed)


async def _aether_cleanup(apply: bool) -> JobOutcome:
    """Apply/count Aether operational retention without exposing row contents."""
    counts = await cleanup_expired(apply=apply)
    return JobOutcome(counts)


async def _subscription_reconciliation(apply: bool) -> JobOutcome:
    counts = await reconcile(apply=apply)  # all zero while payments are off
    failed = counts.pop("errors")
    return JobOutcome(counts, failed=failed)


async def _login_details_mail(apply: bool) -> JobOutcome:
    counts = await send_unsent(apply=apply)  # sends nothing while mail is off
    return JobOutcome(counts, failed=counts["not_sent"])


async def _save_once_cleanup(apply: bool) -> JobOutcome:
    return JobOutcome({"old_keys": await delete_old_keys(AsyncSessionLocal, apply=apply)})


JOBS: list[Job] = [
    Job("request_document_cleanup", _request_document_cleanup),
    Job("aether_cleanup", _aether_cleanup),
    Job("subscription_reconciliation", _subscription_reconciliation),
    Job("login_details_mail", _login_details_mail),
    Job("save_once_cleanup", _save_once_cleanup),
]


async def run_jobs(jobs: list[Job], *, apply: bool) -> int:
    failed = 0
    for job in jobs:
        try:
            outcome = await job.run(apply)
        except Exception as exc:
            logger.error("Job %s failed (%s)", job.name, type(exc).__name__)
            failed += 1
            continue
        logger.info(
            "Job %s done (%s): failed=%d %s",
            job.name,
            "apply" if apply else "dry run",
            outcome.failed,
            " ".join(f"{k}={v}" for k, v in outcome.counts.items()),
        )
        failed += outcome.failed
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Daily clean-up jobs (dry run unless --apply)")
    parser.add_argument("--apply", action="store_true", help="delete for real; without it only counts are shown")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    async def _go() -> int:
        try:
            return await run_jobs(JOBS, apply=args.apply)
        finally:
            await engine.dispose()

    return asyncio.run(_go())


if __name__ == "__main__":
    sys.exit(main())
