"""Ready lists (EL-D-021): the read-only API and app/scripts/load_condition_lists.py.

EXAMPLE is a complete file; the texts are only an example of the format.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import yaml
from httpx import AsyncClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.av_condition import AvCondition
from app.models.exercise import Exercise
from app.models.exercise_photo import ExercisePhoto
from app.models.exercise_template import ExerciseTemplate, ExerciseTemplateItem
from app.models.prescription import PrescriptionItem
from app.models.user import User
from app.models.user_permission import UserPermission
from app.schemas.prescription import PrescriptionItemCreate
from app.scripts import load_condition_lists as loader
from app.scripts.load_condition_lists import LoadError, load, retire
from tests.test_exercise_categories import _clinic

pytestmark = pytest.mark.asyncio
URL = f"{settings.API_V1_PREFIX}/condition-lists"
TEMPLATES = f"{settings.API_V1_PREFIX}/exercise-templates"
BACKEND_DIR = Path(__file__).resolve().parents[1]

EXAMPLE = """
key: example-shoulder
name: Example shoulder condition
specialty: Orthopaedic
order: 10
version: 1
summary: One or two sentences about the condition.
red_flags:
  - First point to check
  - Second point to check
sources:
  - title: Example guideline
    organisation: Example society
    year: 2020
    url: https://example.org/guideline
  - title: Example book
phases:
  - order: 1
    name: Early
    timing: Weeks 0 to 6
    goals:
      - Less pain
      - Keep movement
    start_when: First visit
    move_on_when: Pain at rest has settled
    precautions: Stay in a comfortable range
    items:
      - bank_id: CL-HOME-1
        sets: 2
        reps: 10
        hold: 5
        frequency: Twice daily
        note: Slow and easy
      - bank_id: CL-CLINIC-1
        note: Grade as tolerated
  - order: 2
    name: Later
    items:
      - bank_id: CL-SIDE-1
        sets: 3
        reps: 12
        frequency: 3 times daily
      - bank_id: CL-HOME-1
        sets: 3
        reps: 15
        frequency: Daily
"""
KEY = "example-shoulder"


@pytest.fixture
async def bank(db_session: AsyncSession) -> dict[str, uuid.UUID]:
    """Library exercises with a bank id, and no list loaded."""
    await db_session.execute(delete(AvCondition))
    await db_session.execute(delete(Exercise).where(Exercise.bank_key.like("CL-%")))
    rows = {
        "CL-HOME-1": Exercise(title="Pendulum"),
        "CL-CLINIC-1": Exercise(title="Joint mobilisation", rx_mode="BLOCKED"),
        "CL-SIDE-1": Exercise(title="Table slide", requires_side=True),
        "CL-HIDDEN-1": Exercise(title="Old one", rx_mode="HIDDEN"),
    }
    for key, row in rows.items():
        row.id, row.bank_key = uuid.uuid4(), key
    db_session.add_all(rows.values())
    await db_session.commit()
    yield {key: row.id for key, row in rows.items()}
    await db_session.rollback()
    await db_session.execute(delete(AvCondition))
    await db_session.commit()


def _write(directory: Path, change=None, key: str = KEY) -> dict:
    data = yaml.safe_load(EXAMPLE)
    data["key"] = key
    if change:
        change(data)
    (directory / f"{key}.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return data


async def _load(db: AsyncSession, directory: Path, change=None, key: str = KEY) -> list[str]:
    _write(directory, change, key)
    lines = await load(db, directory, only=[key])
    await db.commit()
    db.expire_all()
    return lines


async def _counts(db: AsyncSession) -> list[int]:
    return [
        await db.scalar(select(func.count()).select_from(m))
        for m in (AvCondition, ExerciseTemplate, ExerciseTemplateItem)
    ]


# ------------------------------------------------------------------------ API


async def test_no_lists_is_an_empty_answer(client: AsyncClient, db_session, bank) -> None:
    _id, headers = await _clinic(db_session)
    res = await client.get(URL, headers=headers)
    assert res.status_code == 200 and res.json()["data"] == []


async def test_the_list_is_small_and_ordered(client: AsyncClient, db_session, bank, tmp_path) -> None:
    await _load(db_session, tmp_path)
    await _load(db_session, tmp_path, lambda d: d.update(name="A first one", order=1), key="first")
    _id, headers = await _clinic(db_session)
    data = (await client.get(URL, headers=headers)).json()["data"]
    assert [c["key"] for c in data] == ["first", KEY]
    assert data[1] == {
        "key": KEY,
        "name": "Example shoulder condition",
        "specialty": "Orthopaedic",
        "phases": [
            {"order": 1, "name": "Early", "timing": "Weeks 0 to 6", "exercise_count": 2},
            {"order": 2, "name": "Later", "timing": None, "exercise_count": 2},
        ],
    }


async def test_one_list_with_dose_and_the_callers_photos_only(
    client: AsyncClient, db_session, bank, tmp_path
) -> None:
    await _load(db_session, tmp_path)
    clinic_a, headers_a = await _clinic(db_session)
    clinic_b, headers_b = await _clinic(db_session)
    for clinic, width in ((clinic_a, 111), (clinic_b, 222)):
        db_session.add(
            ExercisePhoto(
                clinic_id=clinic, exercise_id=bank["CL-HOME-1"], angle="front", storage_key=uuid.uuid4().hex,
                content_type="image/jpeg", width=width, height=100, size_bytes=1,
            )
        )
    await db_session.commit()

    a = (await client.get(f"{URL}/{KEY}", headers=headers_a)).json()["data"]
    b = (await client.get(f"{URL}/{KEY}", headers=headers_b)).json()["data"]
    assert (a["version"], a["red_flags"]) == (1, "First point to check\nSecond point to check")
    assert a["sources"][0]["url"] == "https://example.org/guideline"
    assert a["sources"][1] == {"title": "Example book", "organisation": None, "year": None, "url": None}
    early, later = a["phases"]
    assert (early["goals"], early["start_when"]) == ("Less pain\nKeep movement", "First visit")
    assert (early["move_on_when"], early["precautions"]) == ("Pain at rest has settled", "Stay in a comfortable range")
    dose = [(i["exercise"]["title"], i["sets"], i["reps"], i["hold"], i["frequency"], i["note"]) for i in early["items"]]
    assert dose == [
        ("Pendulum", 2, 10, 5, "Twice daily", "Slow and easy"),
        ("Joint mobilisation", 1, 10, 0, "Daily", "Grade as tolerated"),
    ]
    assert early["items"][1]["exercise"]["rx_mode"] == "BLOCKED"
    assert later["items"][0]["exercise"]["requires_side"] is True

    def photos(data):
        return [p["width"] for phase in data["phases"] for i in phase["items"] for p in i["exercise"]["photos"]]

    assert photos(a) == [111, 111] and photos(b) == [222, 222]

    def plain(data):
        for phase in data["phases"]:
            for item in phase["items"]:
                item["exercise"]["photos"] = []
        return data

    assert plain(a) == plain(b)

    # The same exercise shape as a template.
    body = {"name": "T", "items": [{"exercise_id": str(bank["CL-HOME-1"])}]}
    own = (await client.post(TEMPLATES, json=body, headers=headers_a)).json()["data"]
    assert own["items"][0].keys() == early["items"][0].keys()
    assert own["items"][0]["exercise"].keys() == early["items"][0]["exercise"].keys()


async def test_hidden_exercises_are_left_out_and_counted(client: AsyncClient, db_session, bank, tmp_path) -> None:
    await _load(db_session, tmp_path)
    await db_session.execute(update(Exercise).where(Exercise.id == bank["CL-HOME-1"]).values(rx_mode="HIDDEN"))
    await db_session.commit()
    db_session.expire_all()
    _id, headers = await _clinic(db_session)
    phases = (await client.get(f"{URL}/{KEY}", headers=headers)).json()["data"]["phases"]
    assert [([i["exercise"]["title"] for i in p["items"]], p["left_out"]) for p in phases] == [
        (["Joint mobilisation"], 1), (["Table slide"], 1)]
    listed = (await client.get(URL, headers=headers)).json()["data"]
    assert [p["exercise_count"] for p in listed[0]["phases"]] == [1, 1]


async def test_clinics_cannot_write_and_lists_are_not_templates(
    client: AsyncClient, db_session, bank, tmp_path
) -> None:
    await _load(db_session, tmp_path)
    _id, headers = await _clinic(db_session)
    before = await _counts(db_session)
    body = {"name": "Changed", "items": [{"exercise_id": str(bank["CL-HOME-1"])}]}
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        for url in (URL, f"{URL}/{KEY}"):
            assert (await client.request(method, url, json=body, headers=headers)).status_code == 405, (method, url)

    phase_id = await db_session.scalar(select(ExerciseTemplate.id).where(ExerciseTemplate.phase_order == 1))
    listed = (await client.get(TEMPLATES, headers=headers)).json()["data"]
    assert str(phase_id) not in [t["id"] for t in listed]
    assert (await client.get(f"{TEMPLATES}/{phase_id}", headers=headers)).status_code == 404
    assert (await client.put(f"{TEMPLATES}/{phase_id}", json=body, headers=headers)).status_code == 404
    assert (await client.delete(f"{TEMPLATES}/{phase_id}", headers=headers)).status_code == 404
    assert await _counts(db_session) == before


async def test_needs_a_session_and_exercises_view(client: AsyncClient, db_session, bank, tmp_path) -> None:
    await _load(db_session, tmp_path)
    clinic_id, headers = await _clinic(db_session, role=UserRole.THERAPIST)
    for url in (URL, f"{URL}/{KEY}"):
        assert (await client.get(url)).status_code in (401, 403)
        assert (await client.get(url, headers=headers)).status_code == 403
    user_id = await db_session.scalar(select(User.id).where(User.clinic_id == clinic_id))
    db_session.add(UserPermission(
        clinic_id=clinic_id, user_id=user_id, capability_key="exercises.view", scope=CapabilityScope.ALL))
    await db_session.commit()
    for url in (URL, f"{URL}/{KEY}"):
        assert (await client.get(url, headers=headers)).status_code == 200


async def test_unknown_key_is_404(client: AsyncClient, db_session, bank) -> None:
    _id, headers = await _clinic(db_session)
    assert (await client.get(f"{URL}/nothing-here", headers=headers)).status_code == 404


# --------------------------------------------------------------------- loader


async def test_same_version_changes_nothing(db_session, bank, tmp_path) -> None:
    assert await _load(db_session, tmp_path) == [f"+ {KEY}: version 1, 2 phase(s), 4 exercise(s)"]
    ids = set(await db_session.scalars(select(ExerciseTemplate.id).where(ExerciseTemplate.condition_id.is_not(None))))
    before = await _counts(db_session)
    assert await _load(db_session, tmp_path) == [f"= {KEY}: version 1, no change."]

    # Changed text, same version: still nothing, but it says so.
    lines = await _load(db_session, tmp_path, lambda d: d["phases"][0]["items"][0].update(reps=11))
    assert lines == [
        f"= {KEY}: version 1, no change. The file is different from what is loaded: raise the version to load it."]
    assert await _counts(db_session) == before
    assert ids == set(
        await db_session.scalars(select(ExerciseTemplate.id).where(ExerciseTemplate.condition_id.is_not(None))))
    assert await db_session.scalar(select(func.count()).where(ExerciseTemplateItem.reps == 11)) == 0


async def test_higher_version_replaces_the_phases_and_older_is_refused(
    client: AsyncClient, db_session, bank, tmp_path
) -> None:
    await _load(db_session, tmp_path)
    clinic_id, headers = await _clinic(db_session)
    own = (await client.post(
        TEMPLATES, json={"name": "Own", "items": [{"exercise_id": str(bank["CL-HOME-1"])}]}, headers=headers
    )).json()["data"]
    base = f"{settings.API_V1_PREFIX}"
    patient = (await client.post(
        f"{base}/patients", json={"first_name": "Ravi", "last_name": "Rao", "age": 40}, headers=headers)).json()["data"]
    rx = (await client.post(f"{base}/prescriptions", json={
        "patient_id": patient["id"],
        "items": [{"exercise_id": str(bank["CL-HOME-1"]), "sets": 2, "reps": 10, "hold": 5, "frequency": "Twice daily"}],
    }, headers=headers)).json()["data"]
    stored = select(PrescriptionItem.__table__).where(PrescriptionItem.prescription_id == uuid.UUID(rx["id"]))
    rx_before = (await db_session.execute(stored)).all()
    assert len(rx_before) == 1

    def second(d):
        d.update(version=2, name="Renamed")
        d["phases"] = [d["phases"][1] | {"order": 1}]

    assert await _load(db_session, tmp_path, second) == [f"~ {KEY}: version 1 -> 2, 1 phase(s), 2 exercise(s)"]
    data = (await client.get(f"{URL}/{KEY}", headers=headers)).json()["data"]
    assert (data["version"], data["name"], [p["name"] for p in data["phases"]]) == (2, "Renamed", ["Later"])
    left = select(func.count()).select_from(ExerciseTemplate).where(ExerciseTemplate.condition_id.is_not(None))
    assert await db_session.scalar(left) == 1

    assert (await db_session.execute(stored)).all() == rx_before
    assert [t["id"] for t in (await client.get(TEMPLATES, headers=headers)).json()["data"] if not t["is_global"]] == [
        own["id"]]

    with pytest.raises(LoadError) as err:
        await _load(db_session, tmp_path)
    assert err.value.problems == [f"{KEY}.yaml: version 1 is older than the loaded version 2"]


async def test_retire_hides_a_list_until_a_higher_version(client: AsyncClient, db_session, bank, tmp_path) -> None:
    await _load(db_session, tmp_path)
    _id, headers = await _clinic(db_session)
    before = await _counts(db_session)
    assert await retire(db_session, [KEY]) == [f"- {KEY}: retired"]
    await db_session.commit()
    assert (await client.get(URL, headers=headers)).json()["data"] == []
    assert (await client.get(f"{URL}/{KEY}", headers=headers)).status_code == 404
    assert await _counts(db_session) == before
    assert await retire(db_session, [KEY]) == [f"= {KEY}: already retired, no change."]
    assert "It is retired" in (await _load(db_session, tmp_path))[0]
    with pytest.raises(LoadError):
        await retire(db_session, [KEY, "nothing-here"])

    await _load(db_session, tmp_path, lambda d: d.update(version=2))
    assert len((await client.get(URL, headers=headers)).json()["data"]) == 1


def _item(**values):
    return lambda d: d["phases"][0]["items"][0].update(values)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (_item(bank_id="CL-NONE"), "phase 1, CL-NONE: not in the library"),
        (_item(bank_id="CL-TWICE"), "phase 1, CL-TWICE: matches 2 exercises"),
        (_item(bank_id="CL-OWN"), "phase 1, CL-OWN: not in the library"),
        (_item(bank_id="CL-HIDDEN-1"), "phase 1, CL-HIDDEN-1: no longer offered"),
        (_item(bank_id="CL-CLINIC-1"), "phase 1: CL-CLINIC-1 is listed 2 times"),
        (_item(sets=0), "phase 1, exercise 1 (CL-HOME-1), sets: "),
        (_item(sets=21), "exercise 1 (CL-HOME-1), sets: "),
        (_item(reps=201), "exercise 1 (CL-HOME-1), reps: "),
        (_item(reps="10-12"), "exercise 1 (CL-HOME-1), reps: "),
        (_item(hold=601), "exercise 1 (CL-HOME-1), hold: "),
        (_item(hold=-1), "exercise 1 (CL-HOME-1), hold: "),
        (_item(sets=None, frequency=None), "CL-HOME-1: sets, frequency missing"),
        (_item(frequency="Weekly"), "CL-HOME-1: frequency 'Weekly' is not one of: Daily, Twice daily"),
        (_item(frequency="twice Daily"), "CL-HOME-1: frequency 'twice Daily' is not one of"),
        (_item(note="x" * 501), "exercise 1 (CL-HOME-1), note: "),
        (_item(rep=10), "exercise 1 (CL-HOME-1), rep: Extra inputs"),
        (lambda d: d["phases"][1].update(order=1), "phase order 1 is used 2 times"),
        (lambda d: d["phases"][0].update(items=[]), "phase 1, items: "),
        (lambda d: d.update(phases=[]), "phases: "),
        (lambda d: d.update(key="other"), "key is other, but the file is example-shoulder"),
        (lambda d: d.update(version=0), "version: "),
        (lambda d: d.pop("red_flags"), "red_flags: Field required"),
        (lambda d: d.update(red_flags=["", " "]), "red_flags: "),
        (lambda d: d["sources"][0].update(url="javascript:alert(1)"), "source 1, url: "),
    ],
)
async def test_a_problem_stops_the_load(db_session, bank, tmp_path, change, expected) -> None:
    clinic_id, _headers = await _clinic(db_session)
    db_session.add_all([
        Exercise(title="Twin 1", bank_key="CL-TWICE"),
        Exercise(title="Twin 2", bank_key="CL-TWICE"),
        Exercise(title="Clinic's own", bank_key="CL-OWN", clinic_id=clinic_id),
    ])
    await db_session.commit()
    before = await _counts(db_session)
    with pytest.raises(LoadError) as err:
        await _load(db_session, tmp_path, change)
    assert expected in str(err.value)
    await db_session.commit()
    assert await _counts(db_session) == before


# Every optional text of a file: (part of the file, field, limit or None).
OPTIONAL_TEXTS = [
    ("condition", "summary", 4000),
    ("phase", "timing", 200),
    ("phase", "goals", 4000),
    ("phase", "start_when", 4000),
    ("phase", "move_on_when", 4000),
    ("phase", "precautions", 4000),
    ("item", "note", 500),
    ("item", "frequency", None),
    ("source", "organisation", None),
    ("source", "url", None),
]


def _part(data, part: str):
    """The part of a file, or of the checked file, that holds the field."""
    def get(node, name):
        return node[name] if isinstance(node, dict) else getattr(node, name)

    if part == "condition":
        return data
    if part == "source":
        return get(data, "sources")[0]
    phase = get(data, "phases")[0]
    return phase if part == "phase" else get(phase, "items")[0]


async def test_the_list_of_optional_texts_is_complete() -> None:
    models = {
        "condition": loader.ConditionFile, "phase": loader.PhaseFile,
        "item": loader.ItemFile, "source": loader.SourceFile,
    }
    found = {
        (part, name)
        for part, model in models.items()
        for name, prop in model.model_json_schema()["properties"].items()
        if {"string", "null"} <= {option.get("type") for option in prop.get("anyOf", [])}
    }
    assert found == {(part, name) for part, name, _limit in OPTIONAL_TEXTS}


@pytest.mark.parametrize("empty", ["", "  ", None, "missing key"])
@pytest.mark.parametrize(("part", "field", "limit"), OPTIONAL_TEXTS)
async def test_an_empty_optional_text_is_none(tmp_path, part, field, limit, empty) -> None:
    def change(d):
        if empty == "missing key":
            _part(d, part).pop(field)
        else:
            _part(d, part)[field] = empty

    _write(tmp_path, change)
    assert getattr(_part(loader.read_file(tmp_path / f"{KEY}.yaml"), part), field) is None


@pytest.mark.parametrize(("part", "field", "limit"), [t for t in OPTIONAL_TEXTS if t[2]])
async def test_an_optional_text_keeps_its_limit(tmp_path, part, field, limit) -> None:
    _write(tmp_path, lambda d: _part(d, part).update({field: "x" * limit}))
    assert getattr(_part(loader.read_file(tmp_path / f"{KEY}.yaml"), part), field) == "x" * limit
    _write(tmp_path, lambda d: _part(d, part).update({field: "x" * (limit + 1)}))
    with pytest.raises(LoadError) as err:
        loader.read_file(tmp_path / f"{KEY}.yaml")
    assert len(err.value.problems) == 1
    assert f"{field}: String should have at most {limit} characters" in err.value.problems[0]


@pytest.mark.parametrize("empty", ["", "  ", None, [], [""]])
async def test_empty_red_flags_are_refused(tmp_path, empty) -> None:
    _write(tmp_path, lambda d: d.update(red_flags=empty))
    with pytest.raises(LoadError) as err:
        loader.read_file(tmp_path / f"{KEY}.yaml")
    assert err.value.problems == [f"{KEY}.yaml: red_flags: Input should be a valid string"]


async def test_every_problem_of_every_file_comes_at_once(db_session, bank, tmp_path) -> None:
    before = await _counts(db_session)
    _write(tmp_path, key="good")
    _write(tmp_path, _item(sets=0, reps=0), key="bad-dose")
    _write(tmp_path, _item(bank_id="CL-NONE", frequency="Weekly"), key="bad-id")
    (tmp_path / "broken.yaml").write_text("key: [", encoding="utf-8")
    with pytest.raises(LoadError) as err:
        await load(db_session, tmp_path, only=["good", "bad-dose", "bad-id", "broken", "no-file"])
    text = "\n".join(err.value.problems)
    assert len(err.value.problems) == 6, text
    for part in ("bad-dose.yaml: phase 1, exercise 1 (CL-HOME-1), sets", "reps", "CL-NONE: not in the library",
                 "frequency 'Weekly'", "broken.yaml: cannot be read", "no-file.yaml: there is no such file"):
        assert part in text
    await db_session.commit()
    assert await _counts(db_session) == before


async def test_limits_are_those_of_a_prescription() -> None:
    def limits(model, field):
        return sorted(str(m) for m in model.model_fields[field].metadata)

    for field in ("sets", "reps", "hold"):
        assert limits(loader.ItemFile, field) == limits(PrescriptionItemCreate, field)
    defaults = PrescriptionItemCreate(exercise_id=uuid.uuid4()).model_dump()
    assert loader.CLINIC_DOSE == {f: defaults[f] for f in loader.CLINIC_DOSE}


def _run(directory: Path, *args: str, url: str | None = None) -> subprocess.CompletedProcess:
    code = (
        "import sys\nfrom pathlib import Path\n"
        "from app.scripts import load_condition_lists as m\n"
        f"m.LISTS_DIR = Path({str(directory)!r})\n"
        "try:\n    code = m.main(sys.argv[1:])\n"
        "finally:\n    print('engine loaded:', 'app.core.database' in sys.modules)\n"
        "sys.exit(code)\n"
    )
    env = {**os.environ, "DATABASE_URL": url or settings.TEST_DATABASE_URL or settings.DATABASE_URL}
    return subprocess.run(
        [sys.executable, "-c", code, *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)


async def test_command_dry_run_apply_and_retire(db_session, bank, tmp_path) -> None:
    _write(tmp_path)
    before = await _counts(db_session)
    done = _run(tmp_path, "--staging")
    assert done.returncode == 0, done.stderr
    assert f"+ {KEY}: version 1" in done.stdout and "Dry run: nothing written." in done.stdout
    assert await _counts(db_session) == before

    done = _run(tmp_path, "--staging", "--apply")
    assert done.returncode == 2 and "--apply needs --only" in done.stderr
    assert await _counts(db_session) == before

    done = _run(tmp_path, "--staging", "--only", KEY, "--apply")
    assert done.returncode == 0 and "1 list(s). Saved." in done.stdout, done.stderr
    assert await _counts(db_session) == [before[0] + 1, before[1] + 2, before[2] + 4]

    done = _run(tmp_path, "--staging", "--retire", KEY)
    assert done.returncode == 0 and "Dry run" in done.stdout
    active = select(AvCondition.is_active).where(AvCondition.key == KEY)
    assert await db_session.scalar(active) is True
    assert _run(tmp_path, "--staging", "--retire", KEY, "--apply").returncode == 0
    await db_session.commit()
    assert await db_session.scalar(active) is False

    _write(tmp_path, _item(sets=0))
    done = _run(tmp_path, "--staging", "--only", KEY, "--apply")
    assert done.returncode == 1 and "1 problem(s). Nothing written." in done.stderr


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--staging"],
        ["--production"],
        ["--production", "--confirm-db", "postgres.other@db.example.com/postgres"],
        ["--staging", "--production", "--confirm-db", "postgres.twijgohkslvkeqeyntkm@pooler.example.com/postgres"],
    ],
)
async def test_production_is_refused_without_the_exact_confirm(args, tmp_path) -> None:
    url = "postgresql+asyncpg://postgres.twijgohkslvkeqeyntkm:pw@pooler.example.com/postgres"
    for extra in (["--only", KEY], ["--retire", KEY]):
        done = _run(tmp_path, *args, *extra, "--apply", url=url)
        assert done.returncode == 2, done.stderr
        assert "REFUSED" in done.stderr and "pw@" not in done.stderr
        assert "engine loaded: False" in done.stdout


async def test_the_files_in_the_repository_can_be_read() -> None:
    loader.read_files(loader.LISTS_DIR, None)
