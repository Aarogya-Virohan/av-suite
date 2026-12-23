"""Build the data of revision elnew20261223: 538 new library exercises (EL-D-019).

    python backend/scripts/el_new/build_el_new.py <el_new_538.csv> [--map-out FILE] [--report-out FILE]

Reads the founders' sheet (one CSV, checked by sha256) and the data already
frozen in the repo, and writes:
- backend/alembic/data/el_new_20261223.py, the only file the migration reads;
- --map-out: the picture map for scripts/import_exercise_images.py;
- --report-out: a JSON file with counts, description edits and movement matches.

The same input always gives the same output. Nothing here talks to a database.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import importlib.util
import json
import re
import sys
import uuid
from pathlib import Path
from pprint import pformat

BACKEND = Path(__file__).resolve().parents[2]
DATA = BACKEND / "alembic" / "data"
sys.path.insert(0, str(BACKEND / "scripts" / "el_tags"))

import el_rules as rules  # noqa: E402

OUT = DATA / "el_new_20261223.py"
SOURCE_SHA256 = "4a10b7224a8bf82eeef8b547b05987a75e671a6610c1c3a26203596a0c2f08de"
ROWS = 538
PICTURES = 1055

# Same namespace as app/services/exercise_categories.py (EL-D-005). Never change.
NAMESPACE = uuid.UUID("6f1c2b8e-4a7d-5e93-9b1f-0c3d5a7e9f21")

# CSV columns that hold several values, separated by ", ". Domain and category
# hold one value each, and a domain name can contain a comma.
MULTI = ("joint_region", "position", "equipment", "difficulty", "specialty", "objective", "assistance")
MAX_WORDS = 30

# New values and the value each one follows in the panel (None = first of its
# domain). Categories stay alphabetical inside their domain.
NEW_CATEGORIES: tuple[tuple[str, str, str | None], ...] = (
    ("Neuromuscular Control", "Developmental motor skills", None),
    ("Neuromuscular Control", "Postural reactions", "PNF patterns"),
    ("Functional, Gait & ADL", "Injury-prevention warm-ups", "Hand & fine motor"),
    ("Functional, Gait & ADL", "Paediatric condition-specific", "Injury-prevention warm-ups"),
    ("Functional, Gait & ADL", "Paediatric handling & positioning", "Paediatric condition-specific"),
    ("Functional, Gait & ADL", "Running retraining", "Paediatric handling & positioning"),
    ("Therapist-applied Techniques", "Chest physiotherapy", None),
    ("Therapist-applied Techniques", "NDT-informed handling", "Joint mobilisation"),
    ("Therapist-applied Techniques", "Therapist-assisted stretching", "Taping"),
)
NEW_VALUES: tuple[tuple[str, str, str], ...] = (
    ("position", "Running", "Walking"),
    ("position", "Held by carer", "In water"),
    ("equipment", "Bolster or wedge", "Pillow or cushion"),
    ("equipment", "Toys", "Household items"),
    ("equipment", "Rebounder", "BOSU"),
)
# In the table since d2f6a8c0e4b1, switched off by eltags20261210: same row, on again.
SWITCH_ON = (("equipment", "Toys"),)

# joint_region of the sheet -> body_part. Only values the November bank rows
# use; they file "Legs" (gait and running) under Balance & Gait.
BODY_PART: dict[str, str] = {
    "Total body": "Whole body",
    "Shoulder": "Shoulder",
    "Hips": "Hip",
    "Thoracic": "Thoracic",
    "Cervical": "Neck",
    "Ankle, Foot": "Ankle & Foot",
    "Core & pelvis": "Pelvis",
    "Pelvic floor": "Pelvis",
    "Knee": "Knee",
    "Lumbar": "Lower Back",
    "Legs": "Balance & Gait",
    "Elbow": "Elbow",
    "Wrist, Hand & fingers": "Hand",
    "Arms": "Arms",
}

# Movement matches of el_rules.title_movements that are not written.
MOVEMENT_DROP: dict[str, str] = {
    "FUN-HIP-02216-v1": "names a product (abduction pillow)",
    "FUN-WBD-01730-v1": "names a product (hip abduction pillow)",
    "FUN-WBD-01740-v1": "names a product (hip abduction brace)",
    "FUN-PEL-02310-v1": "names a position (labour position)",
    "MBP-WBD-02120-v1": "names a position (supported resting pose)",
    "NMC-WBD-01696-v1": "names a position (deep squat)",
    "MAN-HIP-02069-v1": "names a position (glide done in flexion)",
    "MAN-CER-02074-v1": "the rule is for the jaw; a neck glide is not lateral deviation",
    "MOB-SHO-02151-v1": "title says horizontal adduction, the rule gives Adduction",
}

# Description edits: (bank id, text to replace, new text). The dose prints in
# the dose table; two rows said the same sentence twice.
EDITS: tuple[tuple[str, str, str], ...] = (
    ("AER-PEL-02323-v1", "Jog on the spot for one minute.", "Jog on the spot."),
    ("AER-SHO-01943-v1", "overhead for 2 minutes, pacing", "overhead, pacing"),
    ("AER-SHO-01944-v1", "overhead for 2 minutes, pacing", "overhead, pacing"),
    ("FUN-PEL-02287-v1", "on a pillow for 10–15 minutes when", "on a pillow when"),
    ("FUN-WBD-01786-v1", "full range 5–10 times.", "full range."),
    ("FUN-WBD-01988-v1", "one leg at a time for 2 seconds.", "one leg at a time."),
    ("FUN-WBD-01992-v1", "pulls and rows, 10 each.", "pulls and rows."),
    ("RES-THO-01938-v1", "make bubbles, 10–15 breaths, then huff.", "make bubbles, then huff."),
    ("STR-PEL-02322-v1", "Hop 10 times on each leg", "Hop on each leg"),
    ("FUN-WBD-01735-v1", "standing frame for the prescribed time, with play", "standing frame, with play"),
    ("FUN-WBD-01976-v1", "Run at an easy pace, stepping to a metronome beat. ", ""),
    ("FUN-WBD-01983-v1", "Run at an easy pace. ", ""),
)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, DATA / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def exercise_id(bank_id: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"exercise:{bank_id}"))


def words(text: str) -> int:
    return len(text.split())


def split(cell: str) -> list[str]:
    return [part for part in cell.split(", ") if part]


def _insert_after(names: list[str], name: str, after: str) -> None:
    names.insert(names.index(after) + 1, name)


def structure() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(domain, category) in panel order, before and after."""
    before = [tuple(row) for row in _load("el_structure_20nov").CATEGORIES]
    after = list(before)
    for domain, name, prev in NEW_CATEGORIES:
        if prev is None:
            at = next(i for i, (d, _) in enumerate(after) if d == domain)
        else:
            at = after.index((domain, prev)) + 1
        after.insert(at, (domain, name))
    return before, after


def values() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    tags = _load("el_tags_20261210")
    before = {g: [n for n, _ in rows] for g, rows in tags.VALUES.items()}
    after = {g: list(names) for g, names in before.items()}
    for group, name, prev in NEW_VALUES:
        _insert_after(after[group], name, prev)
    return before, after


def old_order(group: str, name: str) -> int:
    """sort_order of a value eltags20261210 switched off (it left the order alone)."""
    path = BACKEND / "alembic" / "versions" / "20261210_el_tags.py"
    spec = importlib.util.spec_from_file_location("el_tags_revision", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.BEFORE[group].index(name)


def read_rows(path: Path) -> list[dict]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SOURCE_SHA256:
        raise SystemExit(f"STOPPED: {path.name} has sha256 {digest}, expected {SOURCE_SHA256}")
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    if len(rows) != ROWS or len({r["bank_id"] for r in rows}) != ROWS:
        raise SystemExit(f"STOPPED: expected {ROWS} rows with different bank ids")
    return rows


def descriptions(rows: list[dict]) -> tuple[dict[str, str], list[dict]]:
    text = {r["bank_id"]: r["description"] for r in rows}
    mode = {r["bank_id"]: r["rx_mode"] for r in rows}
    edits = []
    for bank_id, old, new in EDITS:
        before = text[bank_id]
        if mode[bank_id] == "BLOCKED" or before.count(old) != 1:
            raise SystemExit(f"STOPPED: edit does not fit {bank_id}")
        text[bank_id] = before.replace(old, new)
        edits.append({"bank_id": bank_id, "before": before, "after": text[bank_id]})
    for bank_id, value in text.items():
        if not value or words(value) > MAX_WORDS:
            raise SystemExit(f"STOPPED: description of {bank_id} is empty or over {MAX_WORDS} words")
    return text, edits


def build(rows: list[dict]) -> tuple[dict, dict]:
    cat_before, cat_after = structure()
    val_before, val_after = values()
    text, edits = descriptions(rows)
    domain_of = {c: d for d, c in cat_after}

    exercises, links, movements = [], [], []
    for r in rows:
        key = r["bank_id"]
        exercises.append((exercise_id(key), key, r["title"], text[key], BODY_PART[r["joint_region"]], r["rx_mode"]))
        if domain_of.get(r["category"]) != r["domain"]:
            raise SystemExit(f"STOPPED: {key}: {r['category']!r} is not a category of {r['domain']!r}")
        links.append((key, "domain", r["domain"]))
        links.append((key, "category", r["category"]))
        found = list(dict.fromkeys(v for v, _ in rules.title_movements(r["title"])))
        for group in MULTI[:2] + ("movement",) + MULTI[2:]:
            if group == "movement":
                names = [] if key in MOVEMENT_DROP else found
            else:
                names = split(r[group])
            for name in names:
                if name not in val_after[group]:
                    raise SystemExit(f"STOPPED: {key}: unknown {group} value {name!r}")
                links.append((key, group, name))
        if found:
            movements.append({"bank_id": key, "title": r["title"], "matched": found, "dropped": MOVEMENT_DROP.get(key)})
    if len(set(links)) != len(links):
        raise SystemExit("STOPPED: a link appears twice")
    if {m["bank_id"] for m in movements if m["dropped"]} != set(MOVEMENT_DROP):
        raise SystemExit("STOPPED: MOVEMENT_DROP names a row without a match")

    # (group, name, sort_order) of every value whose place changes, both ways.
    order_before = {("category", c): i for i, (_, c) in enumerate(cat_before)}
    order_after = {("category", c): i for i, (_, c) in enumerate(cat_after)}
    for group in val_after:
        order_before.update({(group, n): i for i, n in enumerate(val_before[group])})
        order_after.update({(group, n): i for i, n in enumerate(val_after[group])})
    for group, name in SWITCH_ON:
        order_before[(group, name)] = old_order(group, name)
    new = [(g, n, i) for (g, n), i in order_after.items() if (g, n) not in order_before]
    order = [
        (g, n, order_before[(g, n)], i)
        for (g, n), i in order_after.items()
        if (g, n) in order_before and order_before[(g, n)] != i
    ]
    data = {
        "SOURCE_SHA256": SOURCE_SHA256,
        "CATEGORIES": cat_after,
        "VALUES": {g: [(n, i) for i, n in enumerate(names)] for g, names in val_after.items()},
        "NEW_VALUES": new,
        "SWITCH_ON": list(SWITCH_ON),
        "SORT_ORDER": order,
        "EXERCISES": exercises,
        "LINKS": links,
    }
    count = collections.Counter
    report = {
        "rx_mode": count(r["rx_mode"] for r in rows),
        "body_part": count(f"{r['joint_region']} -> {BODY_PART[r['joint_region']]}" for r in rows),
        "links": count(g for _, g, _ in links),
        "values": {g: count(n for _, k, n in links if k == g) for g in dict.fromkeys(g for _, g, _ in links)},
        "edits": edits,
        "movements": movements,
    }
    return data, report


COMMENTS = {
    "SOURCE_SHA256": "sha256 of the founders' sheet (el_new_538.csv).",
    "CATEGORIES": "(domain, category) in panel order after this revision.",
    "VALUES": "group -> (name, sort_order) after this revision.",
    "NEW_VALUES": "(group, name, sort_order) of the rows this revision adds to exercise_categories.",
    "SWITCH_ON": "(group, name) of rows that exist and are switched on again.",
    "SORT_ORDER": "(group, name, sort_order before, sort_order after) of existing rows that move.",
    "EXERCISES": "(id, bank_key, title, description, body_part, rx_mode)",
    "LINKS": "(bank_key, group, name)",
}


def render(data: dict) -> str:
    out = [
        '"""New library exercises, 23 Dec 2026 (EL-D-019). Generated by',
        "backend/scripts/el_new/build_el_new.py; frozen, do not edit by hand.",
        "Read by revision elnew20261223.",
        '"""',
        "",
        "# ruff: noqa: E501",
    ]
    for name, value in data.items():
        out += ["", f"# {COMMENTS[name]}"]
        if isinstance(value, list):
            out += [f"{name} = ["] + [f"    {row!r}," for row in value] + ["]"]
        else:
            out.append(f"{name} = {pformat(value, width=110, sort_dicts=False)}")
    return "\n".join(out) + "\n"


def picture_map(rows: list[dict]) -> list[list[str]]:
    out = []
    for r in rows:
        genders = r["upload_genders"].split("+")
        for gender in ("male", "female"):
            path = r[f"{gender}_file"]
            if (gender in genders) != bool(path):
                raise SystemExit(f"STOPPED: {r['bank_id']}: upload_genders and {gender}_file disagree")
            if path:
                out.append([exercise_id(r["bank_id"]), r["title"], gender, path, r["bank_id"]])
    if len(out) != PICTURES or len({row[3] for row in out}) != PICTURES:
        raise SystemExit(f"STOPPED: expected {PICTURES} different picture files, got {len(out)}")
    if any(re.search(r"^/|\.\.|\\", row[3]) or not row[3].endswith(f"_{row[2]}.jpg") for row in out):
        raise SystemExit("STOPPED: a picture path is not relative or does not name its gender")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the data of revision elnew20261223.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--map-out", type=Path)
    parser.add_argument("--report-out", type=Path)
    args = parser.parse_args(argv)

    rows = read_rows(args.source)
    data, report = build(rows)
    pictures = picture_map(rows)
    args.out.write_text(render(data), encoding="utf-8")
    if args.map_out:
        with open(args.map_out, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(["exercise_id", "title", "gender", "relative_path", "pipeline_id"])
            writer.writerows(pictures)
    if args.report_out:
        args.report_out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(data['EXERCISES'])} exercises, {len(data['LINKS'])} links, {len(pictures)} pictures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
