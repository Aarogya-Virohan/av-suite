"""
Upload the approved male / female library pictures (EL-7) and write the SQL
that links them.

    read -s SUPABASE_SECRET_KEY && export SUPABASE_SECRET_KEY
    export SUPABASE_URL=https://<project ref>.supabase.co
    python import_exercise_images.py --root <PRODUCTION_FINAL> --dry-run
    python import_exercise_images.py --root <PRODUCTION_FINAL> --confirm-project <ref> --out <folder>

What it does: converts each JPG in the map to WebP, uploads it to
exercise-library/exercises/<exercise id>/<gender>.webp, then writes SQL files
to run in the Supabase SQL editor. It never connects to the database, never
deletes anything and never touches files outside "exercises/". Running it again
skips files that are already there with the same size.

--dry-run converts and counts; it only reads from storage (and not at all when
the two variables are unset). --limit N takes the first N exercises.
The key is read from the environment only and is never printed.
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image

BUCKET = "exercise-library"
PREFIX = "exercises"
QUALITY = 78
SQL_ROWS_PER_FILE = 1000
GENDERS = ("male", "female")
DEFAULT_MAP = Path(__file__).resolve().parent / "data" / "el_image_map.csv"
RETRIES = 3


class ImportProblem(Exception):
    """Stops the run with a message for the person running it."""


@dataclass(frozen=True)
class Item:
    exercise_id: str
    title: str
    gender: str
    relative_path: str

    @property
    def storage_path(self) -> str:
        return f"{PREFIX}/{self.exercise_id}/{self.gender}.webp"


@dataclass
class Result:
    item: Item
    status: str  # "uploaded", "skipped", "would upload", "converted", "failed"
    size: int = 0
    error: str = ""


def read_map(path: Path, root: Path, limit: int | None = None) -> list[Item]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    items, seen, problems = [], set(), []
    for row in rows:
        try:
            ex_id = str(uuid.UUID(row["exercise_id"]))
        except (KeyError, ValueError):
            problems.append(f"bad exercise id: {row.get('exercise_id')!r}")
            continue
        item = Item(ex_id, row["title"], row["gender"], row["relative_path"])
        if item.gender not in GENDERS:
            problems.append(f"bad gender {item.gender!r} for {ex_id}")
        if (ex_id, item.gender) in seen:
            problems.append(f"two files for {ex_id} {item.gender}")
        seen.add((ex_id, item.gender))
        items.append(item)
    if limit is not None:
        keep = set(list(OrderedDict.fromkeys(i.exercise_id for i in items))[:limit])
        items = [i for i in items if i.exercise_id in keep]
    for item in items:
        source = (root / item.relative_path).resolve()
        if not source.is_relative_to(root.resolve()) or not source.is_file():
            problems.append(f"file not found: {item.relative_path}")
    if problems:
        raise ImportProblem("\n".join(problems[:20]) + f"\n{len(problems)} problem(s); nothing was done.")
    if not items:
        raise ImportProblem("The map has no rows.")
    return items


def to_webp(source: Path, quality: int = QUALITY) -> bytes:
    with Image.open(source) as img:
        out = io.BytesIO()
        img.convert("RGB").save(out, format="WEBP", quality=quality, method=6)
    return out.getvalue()


class Storage:
    def __init__(self, url: str, key: str, transport: httpx.BaseTransport | None = None, pause: float = 1.0):
        self.pause = pause
        self.client = httpx.Client(
            base_url=url.rstrip("/") + "/storage/v1",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=60.0,
            transport=transport,
        )

    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        last = ""
        for attempt in range(RETRIES):
            try:
                resp = self.client.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                last = type(exc).__name__
            else:
                if resp.status_code < 400:
                    return resp
                last = f"HTTP {resp.status_code} {resp.text[:200]}"
                if resp.status_code < 500 and resp.status_code != 429:
                    break
            time.sleep(self.pause * (attempt + 1))
        raise ImportProblem(last)

    def check_bucket(self) -> None:
        info = self._send("GET", f"/bucket/{BUCKET}").json()
        if not info.get("public"):
            raise ImportProblem(f"Bucket {BUCKET} is not public; the app could not show the pictures.")
        allowed = info.get("allowed_mime_types")
        if allowed and "image/webp" not in allowed and "image/*" not in allowed:
            raise ImportProblem(f"Bucket {BUCKET} does not allow image/webp (allowed: {', '.join(allowed)}).")

    def sizes(self, exercise_id: str) -> dict[str, int]:
        resp = self._send(
            "POST", f"/object/list/{BUCKET}", json={"prefix": f"{PREFIX}/{exercise_id}", "limit": 10, "offset": 0}
        )
        return {f["name"]: int((f.get("metadata") or {}).get("size") or -1) for f in resp.json()}

    def upload(self, path: str, data: bytes) -> None:
        self._send(
            "POST",
            f"/object/{BUCKET}/{path}",
            content=data,
            headers={"content-type": "image/webp", "cache-control": "max-age=31536000", "x-upsert": "true"},
        )


def process(items: list[Item], root: Path, storage: Storage | None, dry_run: bool,
            quality: int = QUALITY, workers: int = 6) -> list[Result]:
    groups: OrderedDict[str, list[Item]] = OrderedDict()
    for item in items:
        groups.setdefault(item.exercise_id, []).append(item)

    def one_exercise(group: list[Item]) -> list[Result]:
        try:
            existing = storage.sizes(group[0].exercise_id) if storage else {}
        except ImportProblem as exc:
            return [Result(i, "failed", error=str(exc)) for i in group]
        out = []
        for item in group:
            try:
                data = to_webp(root / item.relative_path, quality)
                if existing.get(f"{item.gender}.webp") == len(data):
                    out.append(Result(item, "skipped", len(data)))
                elif dry_run:
                    out.append(Result(item, "would upload" if storage else "converted", len(data)))
                else:
                    storage.upload(item.storage_path, data)
                    out.append(Result(item, "uploaded", len(data)))
            except Exception as exc:  # unreadable picture, storage error
                out.append(Result(item, "failed", error=f"{type(exc).__name__}: {exc}"))
        return out

    results: list[Result] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, batch in enumerate(pool.map(one_exercise, groups.values()), 1):
            results.extend(batch)
            if n % 100 == 0 or n == len(groups):
                failed = sum(r.status == "failed" for r in results)
                print(f"  {n} / {len(groups)} exercises, {len(results)} files, {failed} failed", flush=True)
    return results


def _q(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def build_sql(items: list[Item], per_file: int = SQL_ROWS_PER_FILE) -> dict[str, str]:
    """{file name: SQL}. Each file can be run again; a row goes in only when
    the exercise is global and still has the expected title."""
    files: dict[str, str] = {}
    total = (len(items) + per_file - 1) // per_file
    for n in range(total):
        chunk = items[n * per_file:(n + 1) * per_file]
        values = ",\n".join(
            f"({_q(i.exercise_id)}, {_q(i.title)}, {_q(i.gender)}, {_q(i.storage_path)})" for i in chunk
        )
        files[f"el_images_{n + 1:02d}_of_{total:02d}.sql"] = f"""-- Exercise pictures, part {n + 1} of {total}: {len(chunk)} rows.
WITH v (id, title, gender, path) AS (VALUES
{values}
), done AS (
  INSERT INTO exercise_images (exercise_id, gender, storage_path)
  SELECT e.id, v.gender, v.path
  FROM v JOIN exercises e ON e.id = v.id::uuid AND e.clinic_id IS NULL AND e.title = v.title
  ON CONFLICT (exercise_id, gender)
  DO UPDATE SET storage_path = EXCLUDED.storage_path, updated_at = now()
  RETURNING 1
)
SELECT (SELECT count(*) FROM done) AS rows_written, {len(chunk)} AS rows_expected;
"""
    exercises = len({i.exercise_id for i in items})
    files["el_images_check.sql"] = f"""-- After all parts. Expected from this run: {len(items)} pictures, {exercises} exercises.
SELECT count(*) AS pictures, count(DISTINCT exercise_id) AS exercises FROM exercise_images;
"""
    return files


def project_ref(url: str) -> str:
    return (urlsplit(url).hostname or "").split(".")[0]


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload exercise library pictures (EL-7).")
    parser.add_argument("--root", required=True, type=Path, help="the PRODUCTION_FINAL folder")
    parser.add_argument("--map", default=DEFAULT_MAP, type=Path)
    parser.add_argument("--out", type=Path, help="folder for the SQL files (needed unless --dry-run)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, help="only the first N exercises")
    parser.add_argument("--confirm-project", help="Supabase project ref the files go to (needed unless --dry-run)")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args(argv)

    try:
        if args.limit is not None and args.limit < 1:
            raise ImportProblem("--limit must be 1 or more.")
        url = os.environ.get("SUPABASE_URL", "").strip()
        key = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
        if not args.dry_run:
            if not url or not key:
                raise ImportProblem("Set SUPABASE_URL and SUPABASE_SECRET_KEY in the environment.")
            if not args.out:
                raise ImportProblem("--out is needed for the SQL files.")
            if args.confirm_project != project_ref(url):
                raise ImportProblem(
                    f"SUPABASE_URL points to project '{project_ref(url)}'. "
                    f"Pass --confirm-project {project_ref(url)} if that is the one you mean."
                )
        if url and not url.startswith("https://"):
            raise ImportProblem("SUPABASE_URL must start with https://")

        items = read_map(args.map, args.root, args.limit)
        exercises = len({i.exercise_id for i in items})
        print(f"Map: {len(items)} pictures for {exercises} exercises.")
        storage = Storage(url, key, transport) if url and key else None
        if storage:
            print(f"Project: {project_ref(url)}  bucket: {BUCKET}")
            storage.check_bucket()
        else:
            print("No SUPABASE_URL / SUPABASE_SECRET_KEY: storage is not read.")

        results = process(items, args.root, storage, args.dry_run, workers=max(1, args.workers))
        counts: dict[str, int] = {}
        for r in results:
            counts[r.status] = counts.get(r.status, 0) + 1
        total = sum(r.size for r in results)
        new = sum(r.size for r in results if r.status in ("uploaded", "would upload", "converted"))
        print("Result: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        print(f"WebP size: {total / 1e6:.1f} MB in all, {new / 1e6:.1f} MB new")
        for r in [r for r in results if r.status == "failed"][:20]:
            print(f"  FAILED {r.item.relative_path}: {r.error}")

        if not args.dry_run:
            done = [r.item for r in results if r.status in ("uploaded", "skipped")]
            if done:
                args.out.mkdir(parents=True, exist_ok=True)
                for old in args.out.glob("el_images_*.sql"):
                    old.unlink()
                for name, sql in build_sql(done).items():
                    (args.out / name).write_text(sql, encoding="utf-8")
                print(f"SQL files for {len(done)} pictures: {args.out}")
        if counts.get("failed"):
            print("Some files failed. Run the same command again; finished files are skipped.")
            return 1
        if args.dry_run:
            print("Dry run: nothing was uploaded, no SQL written.")
        return 0
    except ImportProblem as exc:
        print(f"STOPPED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
