"""scripts/import_exercise_images.py against a fake storage and a real table."""

from __future__ import annotations

import csv
import json
import re
import uuid
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exercise import Exercise
from app.models.exercise_image import ExerciseImage
from scripts import import_exercise_images as imp

URL = "https://abcref.supabase.co"
KEY = "sb_secret_test_value_never_printed"


class FakeStorage:
    def __init__(self, public=True, allowed=None, fail=()):
        self.files: dict[str, bytes] = {}
        self.writes = 0
        self.public, self.allowed, self.fail = public, allowed, set(fail)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/storage/v1")
        assert request.headers["apikey"] == KEY
        if path == "/bucket/exercise-library":
            return httpx.Response(200, json={"public": self.public, "allowed_mime_types": self.allowed})
        if path == "/object/list/exercise-library":
            prefix = json.loads(request.content)["prefix"] + "/"
            return httpx.Response(200, json=[
                {"name": p.removeprefix(prefix), "metadata": {"size": len(d)}}
                for p, d in self.files.items() if p.startswith(prefix)
            ])
        assert request.method == "POST" and path.startswith("/object/exercise-library/exercises/")
        key = path.removeprefix("/object/exercise-library/")
        if key.rsplit("/", 1)[-1] in self.fail:
            return httpx.Response(400, json={"message": "nope"})
        self.files[key] = request.content
        self.writes += 1
        return httpx.Response(200, json={})


def _setup(tmp_path: Path, rows):
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = tmp_path / "final"
    mapping = tmp_path / "map.csv"
    with open(mapping, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["exercise_id", "title", "gender", "relative_path", "pipeline_id"])
        for ex_id, title, gender in rows:
            rel = f"A folder (x, y) [{str(ex_id)[:6]}]/pic_{gender}.jpg"
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (320, 200), (20, 90, 160)).save(root / rel, "JPEG")
            writer.writerow([ex_id, title, gender, rel, "X"])
    return root, mapping


def _env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", URL)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", KEY)


def _run(root, mapping, store, *extra):
    return imp.main(["--root", str(root), "--map", str(mapping), *extra], transport=httpx.MockTransport(store))


def test_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    root, mapping = _setup(tmp_path, [(uuid.uuid4(), "A", "male")])
    _env(monkeypatch)
    store = FakeStorage()
    assert _run(root, mapping, store, "--dry-run", "--out", str(tmp_path / "sql")) == 0
    assert store.writes == 0 and not (tmp_path / "sql").exists()
    out = capsys.readouterr()
    assert "would upload 1" in out.out and KEY not in out.out + out.err


def test_real_run_needs_the_project_confirmed(tmp_path, monkeypatch, capsys):
    root, mapping = _setup(tmp_path, [(uuid.uuid4(), "A", "male")])
    _env(monkeypatch)
    store = FakeStorage()
    for extra in ([], ["--confirm-project", "wrong"]):
        assert _run(root, mapping, store, "--out", str(tmp_path / "sql"), *extra) == 2
    assert store.writes == 0
    assert KEY not in capsys.readouterr().err


@pytest.mark.parametrize("store", [FakeStorage(public=False), FakeStorage(allowed=["image/jpeg"])])
def test_unusable_bucket_stops_before_any_upload(tmp_path, monkeypatch, store):
    root, mapping = _setup(tmp_path, [(uuid.uuid4(), "A", "male")])
    _env(monkeypatch)
    assert _run(root, mapping, store, "--confirm-project", "abcref", "--out", str(tmp_path / "sql")) == 2
    assert store.writes == 0


def test_upload_limit_and_rerun_skips(tmp_path, monkeypatch, capsys):
    a, b = uuid.uuid4(), uuid.uuid4()
    root, mapping = _setup(tmp_path, [(a, "A", "male"), (a, "A", "female"), (b, "B", "male")])
    _env(monkeypatch)
    store = FakeStorage()
    args = ("--confirm-project", "abcref", "--out", str(tmp_path / "sql"))
    assert _run(root, mapping, store, *args, "--limit", "1") == 0
    assert sorted(store.files) == [f"exercises/{a}/female.webp", f"exercises/{a}/male.webp"]
    assert store.files[f"exercises/{a}/male.webp"][8:12] == b"WEBP"
    assert _run(root, mapping, store, *args) == 0
    assert store.writes == 3
    assert "skipped 2, uploaded 1" in capsys.readouterr().out
    sql = (tmp_path / "sql" / "el_images_01_of_01.sql").read_text()
    assert sql.count("exercises/") == 3


def test_failed_files_stay_out_of_the_sql(tmp_path, monkeypatch):
    a = uuid.uuid4()
    root, mapping = _setup(tmp_path, [(a, "A", "male"), (a, "A", "female")])
    _env(monkeypatch)
    store = FakeStorage(fail={"female.webp"})
    assert _run(root, mapping, store, "--confirm-project", "abcref", "--out", str(tmp_path / "sql")) == 1
    sql = (tmp_path / "sql" / "el_images_01_of_01.sql").read_text()
    assert "male.webp" in sql and "female.webp" not in sql


def test_missing_file_or_double_row_stops(tmp_path):
    a = uuid.uuid4()
    root, mapping = _setup(tmp_path, [(a, "A", "male"), (a, "A", "male")])
    with pytest.raises(imp.ImportProblem, match="two files"):
        imp.read_map(mapping, root)
    root, mapping = _setup(tmp_path / "b", [(a, "A", "male")])
    next(root.rglob("*.jpg")).unlink()
    with pytest.raises(imp.ImportProblem, match="file not found"):
        imp.read_map(mapping, root)


@pytest.mark.asyncio
async def test_generated_sql_is_idempotent_and_guarded(db_session: AsyncSession):
    ex = Exercise(clinic_id=None, title="Child's pose (x)", body_part="Hip", is_free=True)
    other = Exercise(clinic_id=None, title="Renamed since", body_part="Hip", is_free=True)
    db_session.add_all([ex, other])
    await db_session.flush()
    items = [
        imp.Item(str(ex.id), "Child's pose (x)", "male", "a"),
        imp.Item(str(ex.id), "Child's pose (x)", "female", "b"),
        imp.Item(str(other.id), "Old title", "male", "c"),
        imp.Item(str(uuid.uuid4()), "Gone", "male", "d"),
    ]
    sql = imp.build_sql(items, per_file=3)
    assert sorted(sql) == ["el_images_01_of_02.sql", "el_images_02_of_02.sql", "el_images_check.sql"]
    for _ in range(2):
        written = []
        for name in sorted(sql):
            if "_of_" in name:
                written.append((await db_session.execute(text(sql[name]))).one())
        assert [tuple(r) for r in written] == [(2, 3), (0, 1)]
    count = await db_session.scalar(
        select(func.count()).select_from(ExerciseImage).where(ExerciseImage.exercise_id.in_([ex.id, other.id]))
    )
    assert count == 2


def test_committed_map_is_consistent():
    with open(imp.DEFAULT_MAP, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 4369 and len({r["exercise_id"] for r in rows}) == 2196
    assert len({(r["exercise_id"], r["gender"]) for r in rows}) == len(rows)
    assert {r["gender"] for r in rows} == {"male", "female"}
    assert all(re.fullmatch(r"[^/]+/[^/]+_(male|female)\.jpg", r["relative_path"]) for r in rows)
    assert not any(r["pipeline_id"].startswith(("ex-", "AV-NEW-0001")) for r in rows)
