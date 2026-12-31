"""Load the translated exercise texts of the prescription PDF, one language at a time.

Run from backend/:

    python -m app.scripts.load_exercise_translations --staging --lang hi            # dry run
    python -m app.scripts.load_exercise_translations --staging --lang hi --apply
    python -m app.scripts.load_exercise_translations --production --confirm-db <user@host/db> \
        --lang hi --apply
    python -m app.scripts.load_exercise_translations --staging --lang hi --remove --apply

Reads exercise_translations/<lang>.jsonl (the fields are in
exercise_translations/README.md). Without --apply nothing is written.

The whole file is checked first; with one problem in it nothing is written. A
line that does not belong to a library exercise as it is today is left out and
listed. Everything is written in one transaction. The same file again changes
nothing. A translation that is loaded but not in the file stays.

--remove takes the language out: its exercises print in English again, without
a release. PDFs that are already stored do not change.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Annotated, Any, Optional

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.safety import guard_or_exit  # noqa: E402

# Nothing else of the app is imported here: app.core.database opens the engine,
# and the target check in main() has to run first.

FILES_DIR = Path(__file__).resolve().parent / "exercise_translations"
STORED_FIELDS = ("title", "description", "source_hash")


class LoadError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ the file


def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _blank(value: Any) -> Any:
    return _strip(value) or None if isinstance(value, str) else value


def _storable(value: str) -> str:
    # "\u0000" and half of a surrogate pair are valid JSON, but no database text.
    if "\0" in value or any("\ud800" <= char <= "\udfff" for char in value):
        raise ValueError("has a character the database cannot store")
    return value


Text = Annotated[str, AfterValidator(_storable)]


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    bank_key: Optional[str]
    title: Annotated[Text, BeforeValidator(_strip), Field(min_length=1)]
    description: Annotated[Optional[Text], BeforeValidator(_blank)]
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    model: str


def check_language(lang: str) -> None:
    from app.i18n import DEFAULT_LANGUAGE, language_codes

    if lang == DEFAULT_LANGUAGE:
        raise LoadError(["en: the English texts are in the exercise library itself"])
    if lang not in language_codes():
        raise LoadError([f"{lang}: not a language of app/i18n/registry.json"])


def read_file(path: Path) -> list[Line]:
    """The checked lines, or a LoadError with every problem in the file."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise LoadError([f"{path.name}: there is no such file in {path.parent.name}/"]) from None
    except (OSError, UnicodeDecodeError) as exc:
        raise LoadError([f"{path.name}: cannot be read: {' '.join(str(exc).split())}"]) from exc

    lines: list[Line] = []
    problems: list[str] = []
    first_seen: dict[uuid.UUID, int] = {}
    # Not splitlines(): it also splits at characters that may stand inside a text.
    for number, raw in enumerate(text.split("\n"), 1):
        if not raw.strip():
            continue
        try:
            line = Line.model_validate(json.loads(raw))
        except ValidationError as exc:
            problems += [
                f"line {number}: {'.'.join(map(str, e['loc'])) or 'line'}: {e['msg']}" for e in exc.errors()
            ]
            continue
        except ValueError as exc:
            problems.append(f"line {number}: not valid JSON: {exc}")
            continue
        if line.id in first_seen:
            problems.append(f"line {number}: {line.id} is already on line {first_seen[line.id]}")
        first_seen.setdefault(line.id, number)
        lines.append(line)
    if not lines and not problems:
        problems.append("no translation in it")
    if problems:
        raise LoadError([f"{path.name}: {p}" for p in problems])
    return lines


# -------------------------------------------------------------- the database


def _skip_reason(line: Line, exercise: Any) -> str | None:
    from app.services.exercise_text_hash import source_hash

    if exercise is None:
        return "no such exercise"
    if exercise.clinic_id is not None:
        return "a clinic's own exercise"
    if line.source_hash != source_hash(exercise.title, exercise.description):
        return "the English text is different now"
    if (exercise.description or "").strip() and not line.description:
        return "the instructions are missing"  # the PDF would never print it
    return None


async def load(db: Any, lang: str, directory: Path | None = None) -> list[str]:
    """Check the file and write it to the session. No commit."""
    from sqlalchemy import select

    from app.models.exercise import Exercise
    from app.models.exercise_translation import ExerciseTranslation

    check_language(lang)
    lines = read_file((directory or FILES_DIR) / f"{lang}.jsonl")
    exercises = {
        row.id: row
        for row in await db.execute(
            select(Exercise.id, Exercise.clinic_id, Exercise.title, Exercise.description).where(
                Exercise.id.in_([line.id for line in lines])
            )
        )
    }
    stored = {
        row.exercise_id: row
        for row in await db.scalars(select(ExerciseTranslation).where(ExerciseTranslation.lang == lang))
    }

    new = changed = same = 0
    skipped = []
    for line in lines:
        reason = _skip_reason(line, exercises.get(line.id))
        if reason:
            skipped.append(f"! {line.id} ({line.bank_key or 'no bank id'}): left out, {reason}")
            continue
        values = {field: getattr(line, field) for field in STORED_FIELDS}
        row = stored.get(line.id)
        if row is None:
            db.add(ExerciseTranslation(exercise_id=line.id, lang=lang, **values))
            new += 1
        elif all(getattr(row, field) == value for field, value in values.items()):
            same += 1
        else:
            for field, value in values.items():
                setattr(row, field, value)
            changed += 1
    await db.flush()

    report = [*skipped, f"{lang}: {new} new, {changed} changed, {same} the same, {len(skipped)} left out"]
    others = len(stored.keys() - {line.id for line in lines})
    if others:
        report.append(f"{lang}: {others} loaded earlier and not in this file, they stay")
    return report


async def remove(db: Any, lang: str) -> list[str]:
    """Take one language out. No commit."""
    from sqlalchemy import delete

    from app.models.exercise_translation import ExerciseTranslation

    check_language(lang)
    result = await db.execute(delete(ExerciseTranslation).where(ExerciseTranslation.lang == lang))
    return [f"{lang}: {result.rowcount} taken out"]


async def run(*, lang: str, apply: bool, take_out: bool) -> list[str]:
    from app.core.database import AsyncSessionLocal, engine

    try:
        async with AsyncSessionLocal() as db:
            lines = await (remove(db, lang) if take_out else load(db, lang))
            if apply:
                await db.commit()
            else:
                await db.rollback()
            return lines
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--staging", action="store_true", help="confirms a staging or local database")
    parser.add_argument("--production", action="store_true", help="needs --confirm-db with the exact target")
    parser.add_argument("--confirm-db", default="", help="user@host/db of the production database")
    parser.add_argument("--lang", required=True, help="language code of the file, for example hi")
    parser.add_argument("--remove", action="store_true", help="take the language out instead of loading it")
    parser.add_argument("--apply", action="store_true", help="write to the database (default: dry run)")
    args = parser.parse_args(argv)

    target = guard_or_exit(
        staging_flag=args.staging,
        production_confirm=(args.confirm_db if args.production else None),
    )
    print(f"target database: {target.fingerprint}" + ("  [PRODUCTION]" if args.production else ""))

    try:
        lines = asyncio.run(run(lang=args.lang, apply=args.apply, take_out=args.remove))
    except LoadError as exc:
        for problem in exc.problems:
            print(f"  ! {problem}", file=sys.stderr)
        print(f"{len(exc.problems)} problem(s). Nothing written.", file=sys.stderr)
        return 1
    for line in lines:
        print(f"  {line}")
    print("Saved." if args.apply else "Dry run: nothing written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
