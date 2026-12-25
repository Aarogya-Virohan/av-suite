"""app/scripts/load_exercise_translations.py (EL-D-023): what it refuses, leaves out, writes and takes out."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.clinic import Clinic
from app.models.exercise import Exercise
from app.models.exercise_translation import ExerciseTranslation
from app.scripts import load_exercise_translations as loader
from app.scripts.load_exercise_translations import LoadError, load, read_file, remove
from app.services.exercise_text_hash import source_hash

pytestmark = pytest.mark.asyncio
BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
async def library(db_session: AsyncSession):
    """Three library exercises (the last without instructions) and one of a clinic."""
    await db_session.execute(delete(ExerciseTranslation))
    clinic = Clinic(name=f"Loader {uuid.uuid4().hex[:6]}")
    db_session.add(clinic)
    await db_session.flush()
    rows = [
        Exercise(id=uuid.uuid4(), title="Bridge", description="Lift the hips.", bank_key="TR-1"),
        Exercise(id=uuid.uuid4(), title="Clam", description="Lift the knee.", bank_key="TR-2"),
        Exercise(id=uuid.uuid4(), title="Walk", description=None),
        Exercise(id=uuid.uuid4(), title="Own", description="Ours.", clinic_id=clinic.id),
    ]
    db_session.add_all(rows)
    await db_session.commit()
    yield rows
    await db_session.rollback()
    await db_session.execute(delete(ExerciseTranslation))
    await db_session.commit()


def _line(ex: Exercise, **over) -> dict:
    return {"id": str(ex.id), "bank_key": ex.bank_key, "title": f"हिंदी {ex.title}",
            "description": f"हिंदी {ex.description}" if ex.description else None,
            "source_hash": source_hash(ex.title, ex.description), "model": "test", **over}


def _write(directory: Path, *lines, lang: str = "hi") -> None:
    text = "".join((x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) + "\n" for x in lines)
    (directory / f"{lang}.jsonl").write_text(text, encoding="utf-8")


async def _stored(db: AsyncSession) -> dict:
    rows = await db.scalars(select(ExerciseTranslation).execution_options(populate_existing=True))
    return {(r.exercise_id, r.lang): (r.title, r.description, r.source_hash, r.id, r.updated_at) for r in rows}


async def _load(db: AsyncSession, directory: Path, lang: str = "hi") -> list[str]:
    report = await load(db, lang, directory)
    await db.commit()
    return report


async def test_load_twice_change_and_remove(db_session, library, tmp_path) -> None:
    bridge, clam, walk, _own = library
    _write(tmp_path, *(_line(e) for e in (bridge, clam, walk)))
    _write(tmp_path, _line(bridge, title="پل"), lang="ur")
    assert await _load(db_session, tmp_path) == ["hi: 3 new, 0 changed, 0 the same, 0 left out"]
    assert await _load(db_session, tmp_path, "ur") == ["ur: 1 new, 0 changed, 0 the same, 0 left out"]
    first = await _stored(db_session)
    assert first[bridge.id, "hi"][:3] == (
        "हिंदी Bridge", "हिंदी Lift the hips.", source_hash("Bridge", "Lift the hips."))
    assert first[walk.id, "hi"][1] is None

    assert await _load(db_session, tmp_path) == ["hi: 0 new, 0 changed, 3 the same, 0 left out"]
    assert await _stored(db_session) == first

    # One new text, one line gone: the row stays the same row, the missing one stays loaded.
    _write(tmp_path, _line(bridge, title="पुल"), _line(clam))
    assert await _load(db_session, tmp_path) == [
        "hi: 0 new, 1 changed, 1 the same, 0 left out",
        "hi: 1 loaded earlier and not in this file, they stay",
    ]
    second = await _stored(db_session)
    assert second[bridge.id, "hi"][0] == "पुल" and second[bridge.id, "hi"][3] == first[bridge.id, "hi"][3]
    assert {k: v for k, v in second.items() if k != (bridge.id, "hi")} == {
        k: v for k, v in first.items() if k != (bridge.id, "hi")}

    assert await remove(db_session, "hi") == ["hi: 3 taken out"]
    await db_session.commit()
    assert set(await _stored(db_session)) == {(bridge.id, "ur")}
    assert await remove(db_session, "hi") == ["hi: 0 taken out"]


async def test_lines_that_do_not_belong_are_left_out_and_listed(db_session, library, tmp_path) -> None:
    bridge, clam, walk, own = library
    unknown = str(uuid.uuid4())
    _write(
        tmp_path,
        _line(bridge),
        _line(bridge, id=unknown),
        _line(own),
        _line(clam, source_hash=source_hash("Clam", "Lift the foot.")),
    )
    assert await _load(db_session, tmp_path) == [
        f"! {unknown} (TR-1): left out, no such exercise",
        f"! {own.id} (no bank id): left out, a clinic's own exercise",
        f"! {clam.id} (TR-2): left out, the English text is different now",
        "hi: 1 new, 0 changed, 0 the same, 3 left out",
    ]
    assert set(await _stored(db_session)) == {(bridge.id, "hi")}
    _write(tmp_path, _line(clam, description=" "))
    assert (await _load(db_session, tmp_path))[0] == f"! {clam.id} (TR-2): left out, the instructions are missing"


@pytest.mark.parametrize("change, problem", [
    ("{broken", "line 2: not valid JSON"),
    ("[1]", "line 2: line: "),
    ({"title": ""}, "line 2: title: "),
    ({"title": "  "}, "line 2: title: "),
    ({"title": "a\0b"}, "line 2: title: "),
    ({"title": None}, "line 2: title: "),
    ({"id": "no-uuid"}, "line 2: id: "),
    ({"source_hash": "abc"}, "line 2: source_hash: "),
    ({"extra": 1}, "line 2: extra: "),
    ("no title", "line 2: title: "),
    ("same id", "line 2: "),
    ("same id in capitals", "line 2: "),
])
async def test_one_bad_line_refuses_the_whole_file(db_session, library, tmp_path, change, problem) -> None:
    bridge, clam, *_ = library
    if change == "no title":
        second = {k: v for k, v in _line(clam).items() if k != "title"}
    elif change == "same id":
        second = _line(bridge)
    elif change == "same id in capitals":
        second = _line(bridge, id=str(bridge.id).upper())
    else:
        second = {**_line(clam), **change} if isinstance(change, dict) else change
    _write(tmp_path, _line(bridge), second)
    with pytest.raises(LoadError) as err:
        await load(db_session, "hi", tmp_path)
    assert len(err.value.problems) == 1 and err.value.problems[0].startswith(f"hi.jsonl: {problem}")
    await db_session.commit()
    assert await _stored(db_session) == {}


async def test_every_problem_is_listed_and_a_missing_or_empty_file_is_refused(tmp_path) -> None:
    _write(tmp_path, "{", "", "[]", "x")
    with pytest.raises(LoadError) as err:
        read_file(tmp_path / "hi.jsonl")
    assert [p.split(":")[1].strip() for p in err.value.problems] == ["line 1", "line 3", "line 4"]
    _write(tmp_path)
    for name, words in (("hi", "no translation in it"), ("ur", "no such file")):
        with pytest.raises(LoadError, match=words):
            read_file(tmp_path / f"{name}.jsonl")


@pytest.mark.parametrize("lang", ["en", "xx", "HI", "hindi", "../hi", ""])
async def test_english_and_unknown_languages_are_refused(db_session, library, tmp_path, lang) -> None:
    for call in (load(db_session, lang, tmp_path), remove(db_session, lang)):
        with pytest.raises(LoadError):
            await call


async def test_line_separators_inside_a_text_do_not_break_a_line(library, tmp_path) -> None:
    _write(tmp_path, _line(library[0], description="एक\u2028दो\x85तीन"))
    assert read_file(tmp_path / "hi.jsonl")[0].description == "एक\u2028दो\x85तीन"


# ------------------------------------------------------------------ the command


def _run(directory: Path, *args: str, url: str | None = None) -> subprocess.CompletedProcess:
    code = (
        "import sys\nfrom pathlib import Path\n"
        "from app.scripts import load_exercise_translations as m\n"
        f"m.FILES_DIR = Path({str(directory)!r})\n"
        "try:\n    code = m.main(sys.argv[1:])\n"
        "finally:\n    print('engine loaded:', 'app.core.database' in sys.modules)\n"
        "sys.exit(code)\n"
    )
    env = {**os.environ, "DATABASE_URL": url or settings.TEST_DATABASE_URL or settings.DATABASE_URL}
    return subprocess.run(
        [sys.executable, "-c", code, *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)


async def _count(db: AsyncSession) -> int:
    await db.commit()
    return await db.scalar(select(func.count()).select_from(ExerciseTranslation))


async def test_command_dry_run_apply_refuse_and_remove(db_session, library, tmp_path) -> None:
    bridge, clam, *_ = library
    _write(tmp_path, _line(bridge), _line(clam))
    await db_session.commit()

    done = _run(tmp_path, "--staging")
    assert done.returncode == 2 and "--lang" in done.stderr

    done = _run(tmp_path, "--staging", "--lang", "hi")
    assert done.returncode == 0, done.stderr
    assert "hi: 2 new" in done.stdout and "Dry run: nothing written." in done.stdout
    assert await _count(db_session) == 0

    done = _run(tmp_path, "--staging", "--lang", "hi", "--apply")
    assert done.returncode == 0 and "Saved." in done.stdout, done.stderr
    assert await _count(db_session) == 2

    _write(tmp_path, _line(bridge, title="पुल"), "{")
    done = _run(tmp_path, "--staging", "--lang", "hi", "--apply")
    assert done.returncode == 1 and "1 problem(s). Nothing written." in done.stderr
    done = _run(tmp_path, "--staging", "--lang", "en", "--apply")
    assert done.returncode == 1 and "Nothing written." in done.stderr

    done = _run(tmp_path, "--staging", "--lang", "hi", "--remove")
    assert done.returncode == 0 and "hi: 2 taken out" in done.stdout and "Dry run" in done.stdout
    assert await _count(db_session) == 2
    done = _run(tmp_path, "--staging", "--lang", "hi", "--remove", "--apply")
    assert done.returncode == 0 and "Saved." in done.stdout
    assert await _count(db_session) == 0


@pytest.mark.parametrize("args", [
    [],
    ["--staging"],
    ["--production"],
    ["--production", "--confirm-db", "postgres.other@db.example.com/postgres"],
    ["--staging", "--production", "--confirm-db", "postgres.twijgohkslvkeqeyntkm@pooler.example.com/postgres"],
])
async def test_production_is_refused_without_the_exact_confirm(args, tmp_path) -> None:
    url = "postgresql+asyncpg://postgres.twijgohkslvkeqeyntkm:pw@pooler.example.com/postgres"
    for extra in ([], ["--remove"]):
        done = _run(tmp_path, *args, "--lang", "hi", *extra, "--apply", url=url)
        assert done.returncode == 2, done.stderr
        assert "REFUSED" in done.stderr and "pw@" not in done.stderr
        assert "engine loaded: False" in done.stdout


async def test_the_folder_ships_a_readme_and_its_files_are_not_ignored_by_git() -> None:
    assert [p.name for p in loader.FILES_DIR.iterdir() if p.suffix != ".jsonl"] == ["README.md"]
    done = subprocess.run(["git", "check-ignore", "-q", str(loader.FILES_DIR / "hi.jsonl")], cwd=BACKEND_DIR)
    assert done.returncode == 1
