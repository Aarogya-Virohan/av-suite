"""Load the inputs for build_el_tags.py.

Two sources:
- the founders' exercise bank (xlsx, path given on the command line);
- the frozen exercise data already in the repo (master list import, the 20 Nov
  structure and description files, the 3 Dec image revision), which together
  give id, title, description, body part and visibility of every global
  exercise as it stands on prod.

Nothing here talks to a database.
"""

from __future__ import annotations

import ast
import csv
import hashlib
import importlib.util
import uuid
from dataclasses import dataclass, field
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
DATA = BACKEND / "alembic" / "data"
VERSIONS = BACKEND / "alembic" / "versions"

BANK_SHEET = "Exercise Bank"
BANK_ID_SHA256 = "ab908dae96ddf2166a3337da24ceffa2f63180ef276ed075484fbf314821635f"


def _module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _literals(path: Path) -> dict:
    """Top-level literal assignments of a Python file, without importing it."""
    out: dict = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            try:
                out[node.target.id] = ast.literal_eval(node.value)
            except ValueError:
                pass
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


def md5_uuid(text: str) -> str:
    return str(uuid.UUID(hashlib.md5(text.encode()).hexdigest()))


@dataclass
class Exercise:
    id: str
    bank_key: str | None
    title: str
    description: str
    body_part: str
    hidden: bool
    bank: dict | None = None  # the bank row, for bank exercises
    category: str = ""


@dataclass
class Bank:
    rows: list[dict]
    by_id: dict[str, dict]
    pathways: list[dict]
    collections: list[dict]
    ladders: list[dict]
    sha_ok: bool
    extra: dict = field(default_factory=dict)


def load_bank(xlsx: Path) -> Bank:
    import openpyxl

    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    raw = list(wb[BANK_SHEET].iter_rows(values_only=True))
    head = raw[0]
    rows = [dict(zip(head, r)) for r in raw[1:] if r and r[0]]
    ids = sorted(str(r["Exercise ID"]) for r in rows)
    sha = hashlib.sha256("\n".join(ids).encode()).hexdigest()

    def sheet(name: str, header_row: int) -> list[dict]:
        data = list(wb[name].iter_rows(values_only=True))
        h = data[header_row]
        return [dict(zip(h, r)) for r in data[header_row + 1:] if r and any(x is not None for x in r)]

    pathways = [r for r in sheet("Condition Pathways", 0) if r.get("Condition") and r.get("Exercise ID")]
    collections = [r for r in sheet("Condition Collections", 1) if r.get("Condition / protocol")]
    ladders = [r for r in sheet("Progression Ladders", 1) if r.get("Exercise ID")]
    return Bank(rows, {r["Exercise ID"]: r for r in rows}, pathways, collections, ladders, sha == BANK_ID_SHA256)


def load_exercises(bank: Bank) -> list[Exercise]:
    """Every global exercise (2871) with its current title, description, body part and visibility."""
    structure = _module(DATA / "el_structure_20nov.py", "el_structure_20nov")
    descriptions = _module(DATA / "el_descriptions_20nov.py", "el_descriptions_20nov")
    master = _literals(VERSIONS / "f4a9c2e7b1d3_import_av_exercise_master_list.py")
    images = _literals(VERSIONS / "20261203_el_images.py")

    title: dict[str, str] = {}
    body: dict[str, str] = {}
    for number, t, b in master["EXERCISES"]:
        i = md5_uuid(f"AV-EX-{number}")
        title[i], body[i] = t, b
    for _sheet, i, new_title, _old in master["RENAMES"]:
        title[i] = new_title
    # Rows that existed before the master list (titles in the image map).
    with (BACKEND / "scripts" / "data" / "el_image_map.csv").open() as fh:
        for row in csv.DictReader(fh):
            title.setdefault(row["exercise_id"], row["title"])
    for i, key, t, b, _cat, _mode, _side in structure.NEW:
        title[i], body[i] = t, b
    for i, new_part, _old in structure.BODY_PART_FIX + descriptions.BODY_PART_FIX:
        body[i] = new_part
    tid, new_title, _old = descriptions.TITLE_FIX
    title[tid] = new_title
    for i, _old_t, new_t, _old_d, _new_d in images["RENAME"]:
        title[i] = new_t
    desc = {i: d for i, d, *_rest in descriptions.DESCRIPTIONS}
    for i, _old_t, _new_t, _old_d, new_d in images["RENAME"]:
        desc[i] = new_d
    hidden = set(descriptions.HIDDEN) | {i for i, _t in images["HIDE"]}

    out: list[Exercise] = []
    for i, cat, key in structure.PROD:
        out.append(Exercise(i, key, title[i], desc.get(i) or "", body.get(i, ""), i in hidden, category=cat))
    for i, key, _t, _b, cat, _mode, _side in structure.NEW:
        out.append(Exercise(i, key, title[i], desc.get(i) or "", body.get(i, ""), i in hidden, category=cat))
    for ex in out:
        if ex.bank_key:
            ex.bank = bank.by_id.get(ex.bank_key)
    return out


def joint_region_linked(ex: Exercise) -> bool:
    """True when revision elreg20261209 gave this exercise a Joint/Region link."""
    reg = _literals(VERSIONS / "20261209_el_region_links.py")["BODY_PART_REGIONS"] if not hasattr(joint_region_linked, "_m") else joint_region_linked._m
    joint_region_linked._m = reg
    return (ex.body_part or "").strip().lower() in reg
