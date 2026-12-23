"""scripts/backup: which storage buckets are copied and what the restore drill checks.

The real scripts run against folders in tmp_path. Every outside tool (psql, pg_dump,
pg_restore, curl, age, aws) is replaced by the small stand-in below, so nothing here
can reach a database, Supabase or R2.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "backup"
DATE = "2026-12-24"
COPY = f"daily/{DATE}/avsuite-backup-{DATE}.tar.age"

FAKE_TOOL = r'''
import json, os, shutil, sys
from pathlib import Path

tool, args = Path(sys.argv[0]).name, sys.argv[1:]
storage, r2 = Path(os.environ["FAKE_STORAGE"]), Path(os.environ["FAKE_R2"])
after = lambda flag: args[args.index(flag) + 1]
local = lambda p: r2 / p.split("/", 3)[3] if p.startswith("s3://") else Path(p)

if tool == "psql":
    sql = args[-1]
    if "server_version_num" in sql:
        print(160004)
    elif "pg_tables" in sql:
        print(0)
    elif "count(*)" in sql:
        print(1)
    elif "version_num" in sql:
        print("rev1")
elif tool == "pg_dump":
    if args == ["--version"]:
        print("pg_dump (PostgreSQL) 16.4")
    else:
        Path(next(a for a in args if a.startswith("--file="))[7:]).write_text("dump")
elif tool == "pg_restore":
    if args[0] == "--list":
        print("1; 0 1 TABLE DATA public alembic_version postgres")
elif tool == "curl":
    sys.stdin.read()
    url = args[-1]
    if "/object/list/" in url:
        body = json.loads(after("--data-binary"))
        folder = storage / url.rsplit("/", 1)[1] / body["prefix"]
        found = sorted(folder.iterdir()) if folder.is_dir() else []
        page = found[body["offset"] : body["offset"] + body["limit"]]
        print(json.dumps([{"name": f.name, "id": None if f.is_dir() else "x"} for f in page]))
    else:
        shutil.copyfile(storage / url.split("/object/authenticated/")[1], after("--output"))
elif tool == "age":
    if "--decrypt" in args:
        sys.stdout.buffer.write(Path(args[-1]).read_bytes())
    else:
        Path(after("--output")).write_bytes(sys.stdin.buffer.read())
elif tool == "aws":
    args = args[2:]  # --endpoint-url X
    if args[:2] == ["s3", "cp"]:
        local(args[3]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local(args[2]), local(args[3]))
    elif args[:2] == ["s3api", "head-object"]:
        print((r2 / after("--key")).stat().st_size)
    elif args[:2] == ["s3api", "list-objects-v2"]:
        prefix = after("--prefix")
        folder = r2 / prefix
        names = [d.name for d in folder.iterdir()] if folder.is_dir() else []
        print(json.dumps({"CommonPrefixes": [{"Prefix": f"{prefix}{n}/"} for n in names]}))
    else:
        sys.exit("unexpected aws call")
'''


@pytest.fixture
def world(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("psql", "pg_dump", "pg_restore", "curl", "age", "aws"):
        tool = tools / name
        tool.write_text(f"#!{sys.executable}\n{FAKE_TOOL}")
        tool.chmod(0o755)
    for path in ("documents/c1/a.pdf", "exercise-library/x.webp", "exercise-library/y.webp"):
        _put(tmp_path / "storage" / path)
    return tmp_path


def _put(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"file")


def _run(script: str, world: Path) -> subprocess.CompletedProcess:
    env = {
        "PATH": f"{world / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_STORAGE": str(world / "storage"),
        "FAKE_R2": str(world / "r2"),
        "BACKUP_DATE": DATE,
        "PROD_DATABASE_URL": "postgresql://fake@localhost/fake",
        "SUPABASE_URL": "http://localhost",
        "SUPABASE_SERVICE_KEY": "fake",
        "R2_ENDPOINT_URL": "http://localhost",
        "R2_ACCESS_KEY_ID": "fake",
        "R2_SECRET_ACCESS_KEY": "fake",
        "R2_BUCKET": "fake",
        "BACKUP_AGE_PUBLIC_KEY": "age1fake",
        "BACKUP_AGE_PRIVATE_KEY": "AGE-SECRET-KEY-FAKE",
        "DRILL_DATABASE_URL": "postgresql://postgres@localhost:5432/drill",
    }
    return subprocess.run(["bash", str(SCRIPTS / script)], env=env, capture_output=True, text=True, timeout=60)


def _make_copy(world: Path, counts: dict[str, int], files: list[str]) -> None:
    """A backup as it lies in R2, with the given manifest counts and files."""
    manifest = "server_version_num=160004\n" + "".join(f"bucket_{b}_files={n}\n" for b, n in counts.items())
    target = world / "r2" / COPY
    target.parent.mkdir(parents=True)
    with tarfile.open(target, "w") as tar:
        for name, data in [("db.dump", b"dump"), ("manifest.txt", manifest.encode())] + [
            (f"storage/{f}", b"file") for f in files
        ]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


OLD_FILES = ["documents/c1/a.pdf", "exercise-library/x.webp"]
OLD_COUNTS = {"documents": 1, "exercise-library": 1}


def test_marketplace_pictures_are_in_the_backup_and_the_drill_checks_them(world):
    _put(world / "storage/marketplace/products/one.webp")
    _put(world / "storage/marketplace/two.webp")

    backup = _run("backup.sh", world)
    assert backup.returncode == 0, backup.stderr
    with tarfile.open(world / "r2" / COPY) as tar:
        names = tar.getnames()
        manifest = tar.extractfile("./manifest.txt").read().decode()
    assert {"./storage/marketplace/products/one.webp", "./storage/marketplace/two.webp"} <= set(names)
    assert "bucket_marketplace_files=2\n" in manifest

    drill = _run("restore_drill.sh", world)
    assert drill.returncode == 0, drill.stderr
    assert "drill: storage documents = 1 files" in drill.stdout
    assert "drill: storage exercise-library = 2 files" in drill.stdout
    assert "drill: storage marketplace = 2 files" in drill.stdout


def test_a_marketplace_without_pictures_does_not_stop_the_backup(world):
    backup = _run("backup.sh", world)
    assert backup.returncode == 0, backup.stderr
    assert "bucket marketplace: 0 files, 0 bytes" in backup.stdout

    drill = _run("restore_drill.sh", world)
    assert drill.returncode == 0, drill.stderr
    assert "drill: storage marketplace = 0 files" in drill.stdout


def test_the_drill_accepts_a_backup_made_before_marketplace_was_added(world):
    _make_copy(world, OLD_COUNTS, OLD_FILES)
    drill = _run("restore_drill.sh", world)
    assert drill.returncode == 0, drill.stderr
    assert "storage marketplace: skipped, this backup was made before the bucket was added" in drill.stdout


@pytest.mark.parametrize("bucket", ["documents", "exercise-library"])
def test_the_drill_fails_when_an_older_bucket_has_no_count(world, bucket):
    _make_copy(world, {b: n for b, n in OLD_COUNTS.items() if b != bucket}, OLD_FILES)
    drill = _run("restore_drill.sh", world)
    assert drill.returncode != 0
    assert f"bucket {bucket}: no file count in the manifest" in drill.stderr


def test_the_drill_fails_when_a_marketplace_picture_is_missing(world):
    _make_copy(world, {**OLD_COUNTS, "marketplace": 2}, [*OLD_FILES, "marketplace/one.webp"])
    drill = _run("restore_drill.sh", world)
    assert drill.returncode != 0
    assert "bucket marketplace: backup holds 1 files, manifest says 2" in drill.stderr
