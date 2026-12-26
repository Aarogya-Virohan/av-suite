"""Load the ready lists of the Exercise Library (conditions, phases, exercises).

Run from backend/:

    python -m app.scripts.load_condition_lists --staging                                  # dry run, every file
    python -m app.scripts.load_condition_lists --staging --only frozen-shoulder --apply
    python -m app.scripts.load_condition_lists --production --confirm-db <user@host/db> \
        --only frozen-shoulder,knee-oa --apply
    python -m app.scripts.load_condition_lists --staging --retire frozen-shoulder --apply

Reads condition_lists/<key>.yaml (the fields are in condition_lists/README.md).
Without --apply nothing is written. --apply needs --only, so a list is loaded
only when it is named.

Every chosen file is checked first and every problem is printed; with one
problem nothing is written. All files are written in one transaction. The same
version again changes nothing. A higher version replaces the phases of that
condition. --retire hides a list from clinics; a higher version brings it back.
Saved prescriptions are never touched.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Optional

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.safety import guard_or_exit  # noqa: E402

# Nothing else of the app is imported here: app.core.database opens the engine,
# and the target check in main() has to run first.

LISTS_DIR = Path(__file__).resolve().parent / "condition_lists"

# What an exercise done by the therapist gets when the file gives no dose: the
# defaults of the prescription API. That dose is never shown (EL-D-020).
CLINIC_DOSE = {"sets": 1, "reps": 10, "hold": 0, "frequency": "Daily"}


class LoadError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ the file


def _lines(value: Any) -> Any:
    """A text, or a list of points, stored one per line. Blank is None."""
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        value = "\n".join(v.strip() for v in value if v.strip())
    if isinstance(value, str):
        return value.strip() or None
    return value


def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _blank(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


Lines = Annotated[str, BeforeValidator(_lines), Field(max_length=4000)]


def _optional_lines(max_length: int):
    # The limit is on the inner text: an empty one is already None here.
    return Annotated[Optional[Annotated[str, Field(max_length=max_length)]], BeforeValidator(_lines)]


OptionalLines = _optional_lines(4000)


def _name(max_length: int):
    return Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=max_length)]


class _Part(BaseModel):
    # An unknown field is a typing mistake; a number in quotes or a range is not a dose.
    model_config = ConfigDict(extra="forbid", strict=True)


class ItemFile(_Part):
    bank_id: _name(32)
    # Same limits as a prescription (PrescriptionItemCreate).
    sets: Optional[int] = Field(default=None, ge=1, le=20)
    reps: Optional[int] = Field(default=None, ge=1, le=200)
    hold: Optional[int] = Field(default=None, ge=0, le=600)
    frequency: Annotated[Optional[str], BeforeValidator(_blank)] = None
    # The note field of the prescription takes 500.
    note: _optional_lines(500) = None


class PhaseFile(_Part):
    order: int = Field(ge=1)
    name: _name(120)
    timing: _optional_lines(200) = None
    goals: OptionalLines = None
    start_when: OptionalLines = None
    move_on_when: OptionalLines = None
    precautions: OptionalLines = None
    items: list[ItemFile] = Field(min_length=1, max_length=50)


class SourceFile(_Part):
    title: _name(500)
    organisation: Annotated[Optional[str], BeforeValidator(_blank)] = None
    year: Optional[int] = Field(default=None, ge=1900, le=2100)
    url: Annotated[
        Optional[Annotated[str, Field(pattern=r"^https?://\S+$")]], BeforeValidator(_blank)
    ] = None


class ConditionFile(_Part):
    key: str = Field(pattern=r"^[a-z0-9]+([-_][a-z0-9]+)*$", max_length=80)
    name: _name(120)
    specialty: _name(80)
    order: int = 0
    version: int = Field(ge=1)
    summary: OptionalLines = None
    red_flags: Lines
    sources: list[SourceFile] = []
    phases: list[PhaseFile] = Field(min_length=1)


def _where(loc: tuple, data: Any) -> str:
    """('phases', 0, 'items', 2, 'sets') -> 'phase 1, exercise 3 (ROM-1), sets'."""
    singular = {"phases": "phase", "items": "exercise", "sources": "source"}
    names: list[str] = []
    node = data
    for part in loc:
        try:
            node = node[part]
        except (KeyError, IndexError, TypeError):
            node = None
        if isinstance(part, int) and names:
            bank_id = node.get("bank_id") if isinstance(node, dict) else None
            names[-1] = f"{singular.get(names[-1], names[-1])} {part + 1}" + (f" ({bank_id})" if bank_id else "")
        else:
            names.append(str(part))
    return ", ".join(names)


def read_file(path: Path) -> ConditionFile:
    """One checked file, or a LoadError with every problem in it."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise LoadError([f"{path.name}: cannot be read: {' '.join(str(exc).split())}"]) from exc
    if not isinstance(data, dict):
        raise LoadError([f"{path.name}: the file needs the fields of a condition"])
    try:
        condition = ConditionFile.model_validate(data)
    except ValidationError as exc:
        raise LoadError(
            [f"{path.name}: {_where(e['loc'], data)}: {e['msg']}" for e in exc.errors()]
        ) from exc

    problems = []
    if condition.key != path.stem:
        problems.append(f"key is {condition.key}, but the file is {path.stem}")
    for order, times in Counter(p.order for p in condition.phases).items():
        if times > 1:
            problems.append(f"phase order {order} is used {times} times")
    for phase in condition.phases:
        for bank_id, times in Counter(i.bank_id for i in phase.items).items():
            if times > 1:
                problems.append(f"phase {phase.order}: {bank_id} is listed {times} times")
    if problems:
        raise LoadError([f"{path.name}: {p}" for p in problems])
    return condition


def read_files(directory: Path, only: list[str] | None) -> list[ConditionFile]:
    if only is None:
        paths = sorted(directory.glob("*.yaml"))
    else:
        paths = [directory / f"{key}.yaml" for key in only]
    conditions: list[ConditionFile] = []
    problems = []
    for path in paths:
        if not path.is_file():
            problems.append(f"{path.name}: there is no such file in {directory.name}/")
            continue
        try:
            conditions.append(read_file(path))
        except LoadError as exc:
            problems += exc.problems
    if problems:
        # The exercises are still checked for the readable files, so that every
        # problem comes in one go.
        raise _Unreadable(problems, conditions)
    return conditions


class _Unreadable(LoadError):
    def __init__(self, problems: list[str], readable: list[ConditionFile]):
        super().__init__(problems)
        self.readable = readable


# -------------------------------------------------------------- the database


async def _find_exercises(db: Any, conditions: list[ConditionFile]) -> dict[str, list[Any]]:
    from sqlalchemy import select

    from app.models.exercise import Exercise

    wanted = {i.bank_id for c in conditions for p in c.phases for i in p.items}
    found: dict[str, list[Any]] = {bank_id: [] for bank_id in wanted}
    rows = await db.execute(
        select(Exercise.id, Exercise.bank_key, Exercise.rx_mode).where(
            Exercise.bank_key.in_(wanted), Exercise.clinic_id.is_(None)
        )
    )
    for row in rows:
        found[row.bank_key].append(row)
    return found


def _item_problems(item: ItemFile, rows: list[Any]) -> list[str]:
    from app.services.exercise_structure import RX_BLOCKED, RX_HIDDEN
    from app.services.prescription_pdf import FREQUENCY_KEYS

    problems = []
    if not rows:
        problems.append("not in the library")
    elif len(rows) > 1:
        problems.append(f"matches {len(rows)} exercises")
    elif rows[0].rx_mode == RX_HIDDEN:
        problems.append("no longer offered (HIDDEN)")
    elif rows[0].rx_mode != RX_BLOCKED:
        missing = [f for f in ("sets", "reps", "frequency") if getattr(item, f) is None]
        if missing:
            problems.append(f"{', '.join(missing)} missing")
    if item.frequency is not None and (
        item.frequency.lower() not in FREQUENCY_KEYS or item.frequency != item.frequency.capitalize()
    ):
        allowed = ", ".join(key.capitalize() for key in FREQUENCY_KEYS)
        problems.append(f"frequency '{item.frequency}' is not one of: {allowed}")
    return problems


def _content(condition: ConditionFile, found: dict[str, list[Any]]) -> tuple[dict, list[dict]]:
    """The values of the condition row and of its phases, ready to store or compare."""
    values = {
        "name": condition.name,
        "specialty": condition.specialty,
        "sort_order": condition.order,
        "summary": condition.summary,
        "red_flags": condition.red_flags,
        "sources": [s.model_dump() for s in condition.sources],
    }
    phases = []
    for phase in sorted(condition.phases, key=lambda p: p.order):
        items = []
        for item in phase.items:
            dose = {f: getattr(item, f) for f in CLINIC_DOSE}
            dose = {f: CLINIC_DOSE[f] if v is None else v for f, v in dose.items()}
            items.append({"exercise_id": found[item.bank_id][0].id, **dose, "note": item.note})
        phases.append(
            {
                "phase_order": phase.order,
                "phase_name": phase.name,
                "timing": phase.timing,
                "goals": phase.goals,
                "start_when": phase.start_when,
                "move_on_when": phase.move_on_when,
                "precautions": phase.precautions,
                "items": items,
            }
        )
    return values, phases


def _stored(row: Any, values: dict, phases: list[dict]) -> tuple[dict, list[dict]]:
    """What the database holds, in the shape of _content."""
    item_fields = ("exercise_id", *CLINIC_DOSE, "note")
    phase_fields = [f for f in phases[0] if f != "items"]
    return (
        {f: getattr(row, f) for f in values},
        [
            {f: getattr(p, f) for f in phase_fields}
            | {"items": [{f: getattr(i, f) for f in item_fields} for i in p.items]}
            for p in row.phases
        ],
    )


async def load(db: Any, directory: Path | None = None, *, only: list[str] | None = None) -> list[str]:
    """Check the files and write them to the session. One line per condition. No commit."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.models.av_condition import AvCondition
    from app.models.exercise_template import ExerciseTemplate, ExerciseTemplateItem

    problems: list[str] = []
    try:
        conditions = read_files(directory or LISTS_DIR, only)
    except _Unreadable as exc:
        problems, conditions = exc.problems, exc.readable

    found = await _find_exercises(db, conditions)
    existing = {
        row.key: row
        for row in await db.scalars(
            select(AvCondition)
            .where(AvCondition.key.in_([c.key for c in conditions]))
            .options(selectinload(AvCondition.phases))
        )
    }
    for condition in conditions:
        name = f"{condition.key}.yaml"
        for phase in condition.phases:
            for item in phase.items:
                for problem in _item_problems(item, found[item.bank_id]):
                    problems.append(f"{name}: phase {phase.order}, {item.bank_id}: {problem}")
        row = existing.get(condition.key)
        if row and condition.version < row.version:
            problems.append(f"{name}: version {condition.version} is older than the loaded version {row.version}")
    if problems:
        raise LoadError(problems)

    lines = []
    for condition in conditions:
        values, phases = _content(condition, found)
        row = existing.get(condition.key)
        if row and row.version == condition.version:
            note = ""
            if not row.is_active:
                note = " It is retired: raise the version to bring it back."
            elif _stored(row, values, phases) != (values, phases):
                note = " The file is different from what is loaded: raise the version to load it."
            lines.append(f"= {condition.key}: version {row.version}, no change.{note}")
            continue

        exercises = sum(len(p["items"]) for p in phases)
        size = f"{len(phases)} phase(s), {exercises} exercise(s)"
        if row:
            lines.append(f"~ {condition.key}: version {row.version} -> {condition.version}, {size}")
            # Out first: the new phases use the same places.
            row.phases.clear()
            await db.flush()
        else:
            lines.append(f"+ {condition.key}: version {condition.version}, {size}")
            row = AvCondition(key=condition.key, phases=[])
            db.add(row)
        for field, value in values.items():
            setattr(row, field, value)
        row.version = condition.version
        row.is_active = True
        for phase in phases:
            fields = {f: v for f, v in phase.items() if f != "items"}
            row.phases.append(
                ExerciseTemplate(
                    clinic_id=None,
                    name=f"{condition.name}: {phase['phase_name']}"[:200],
                    items=[
                        ExerciseTemplateItem(position=position, **item)
                        for position, item in enumerate(phase["items"])
                    ],
                    **fields,
                )
            )
        await db.flush()
    return lines


async def retire(db: Any, keys: list[str]) -> list[str]:
    """Hide lists from clinics. Nothing is deleted. No commit."""
    from sqlalchemy import select

    from app.models.av_condition import AvCondition

    rows = {r.key: r for r in await db.scalars(select(AvCondition).where(AvCondition.key.in_(keys)))}
    unknown = [key for key in keys if key not in rows]
    if unknown:
        raise LoadError([f"{key}: this list is not loaded" for key in unknown])
    lines = []
    for key in keys:
        if rows[key].is_active:
            rows[key].is_active = False
            lines.append(f"- {key}: retired")
        else:
            lines.append(f"= {key}: already retired, no change.")
    await db.flush()
    return lines


async def run(*, apply: bool, only: list[str] | None, retired: list[str] | None) -> list[str]:
    from app.core.database import AsyncSessionLocal, engine

    try:
        async with AsyncSessionLocal() as db:
            lines = await (retire(db, retired) if retired else load(db, only=only))
            if apply:
                await db.commit()
            else:
                await db.rollback()
            return lines
    finally:
        await engine.dispose()


def _keys(value: str) -> list[str]:
    keys = list(dict.fromkeys(k.strip() for k in value.split(",") if k.strip()))
    if not keys:
        raise argparse.ArgumentTypeError("needs at least one key")
    return keys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--staging", action="store_true", help="confirms a staging or local database")
    parser.add_argument("--production", action="store_true", help="needs --confirm-db with the exact target")
    parser.add_argument("--confirm-db", default="", help="user@host/db of the production database")
    parser.add_argument("--only", type=_keys, help="keys to load, separated by commas (default: every file)")
    parser.add_argument("--retire", type=_keys, help="keys to hide from clinics, separated by commas")
    parser.add_argument("--apply", action="store_true", help="write the lists (default: dry run)")
    args = parser.parse_args(argv)
    if args.only and args.retire:
        parser.error("use either --only or --retire, not both")
    if args.apply and not (args.only or args.retire):
        parser.error("--apply needs --only: name the lists to load")

    target = guard_or_exit(
        staging_flag=args.staging,
        production_confirm=(args.confirm_db if args.production else None),
    )
    print(f"target database: {target.fingerprint}" + ("  [PRODUCTION]" if args.production else ""))

    try:
        lines = asyncio.run(run(apply=args.apply, only=args.only, retired=args.retire))
    except LoadError as exc:
        for problem in exc.problems:
            print(f"  ! {problem}", file=sys.stderr)
        print(f"{len(exc.problems)} problem(s). Nothing written.", file=sys.stderr)
        return 1
    for line in lines:
        print(f"  {line}")
    print(f"{len(lines)} list(s). " + ("Saved." if args.apply else "Dry run: nothing written."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
