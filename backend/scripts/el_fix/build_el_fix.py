"""Build the exercise data of revision elfix20261224: 32 library exercises (EL-D-022).

    python backend/scripts/el_fix/build_el_fix.py "<New exercises for approval 20Dec2026.xlsx>" [--table-out FILE]

Reads the founders' sheet (checked by sha256) and writes
backend/alembic/data/el_fix_20261224.py, the only exercise data the migration
reads. --table-out writes the review table (Markdown).

Name, instruction and "Who does it" come from sheet "Final list", unchanged.
The sheet has no category and no filter tags: they are chosen in TAGS below,
existing values only, the way elnew20261223 tagged the same section.

The same input always gives the same output. Nothing here talks to a database.
Needs openpyxl, which the app itself does not use.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import importlib.util
import sys
import uuid
from pathlib import Path

import openpyxl

BACKEND = Path(__file__).resolve().parents[2]
DATA = BACKEND / "alembic" / "data"
sys.path.insert(0, str(BACKEND / "scripts" / "el_tags"))

import el_rules as rules  # noqa: E402

OUT = DATA / "el_fix_20261224.py"
SOURCE_SHA256 = "ac37e16892cb3861fc07c050fd347b5e7e70c3eb0e741813668ed860d1687d9c"
ROWS = 32
DECIDED = {"ADD": 15, "LEAVE OUT": 35}
MAX_WORDS = 30

# Same namespace as app/services/exercise_categories.py (EL-D-005). Never change.
NAMESPACE = uuid.UUID("6f1c2b8e-4a7d-5e93-9b1f-0c3d5a7e9f21")

RX_MODE = {"Therapist only": "BLOCKED", "With a carer": "CAREGIVER", "Patient": "PATIENT"}
RX_COUNT = {"BLOCKED": 20, "CAREGIVER": 4, "PATIENT": 8}
ASSISTANCE = {"BLOCKED": "Therapist-applied", "CAREGIVER": "Assisted", "PATIENT": "Independent"}

# Added next to the 15 ADD rows of sheet "Your decision".
ALSO = (
    *(f"NMC-WBD-0{n}-v1" for n in range(1744, 1754)),
    *(f"NMC-WBD-0{n}-v1" for n in range(1710, 1714)),
    "FUN-WBD-01769-v1",
    "RES-THO-01942-v1",
    "MAN-THO-01949-v1",
)

GROUPS = ("joint_region", "position", "movement", "equipment", "difficulty", "specialty", "objective", "assistance")

BODY = ("Total body",)
CHILD = ("Paediatrics",)
YOGA = ("Musculoskeletal & orthopaedic", "Chronic pain", "Geriatrics")
DANCE = ("Neurology", "Geriatrics", "Paediatrics")
CHEST = ("Cardiovascular & pulmonary", "Critical care")
PELVIC = ("Women's health", "Pelvic health")
MSK = ("Musculoskeletal & orthopaedic",)
NONE = ("No equipment",)

SKILLS = "Developmental motor skills"
REACTIONS = "Postural reactions"
CONDITION = "Paediatric condition-specific"

# bank id: (category, body_part, joint region, position, equipment, difficulty, specialty, objective).
# Equipment () = the thing used has no value of its own, or (therapist only) none
# is named; the 153 therapist only rows of elnew20261223 are tagged that way.
# Objective () on the 12 reflex activities: an aim would be a treatment claim.
TAGS: dict[str, tuple] = {
    "NMC-WBD-01688-v1": (SKILLS, "Whole body", BODY, "Standing", ("Step",), "Intermediate", CHILD, ("Motor development",)),
    "FUN-WBD-01776-v1": (CONDITION, "Whole body", BODY, "Standing", (), "Intermediate", CHILD, ("Function and daily activities",)),
    "FUN-WBD-01727-v1": ("Paediatric handling & positioning", "Whole body", BODY, "Prone", ("Bolster or wedge",), "Beginner", CHILD, ("Positioning and protection", "Function and daily activities")),
    "NMC-WBD-01754-v1": (SKILLS, "Whole body", BODY, "Sitting", ("Small ball",), "Beginner", CHILD, ()),
    "NMC-WBD-01755-v1": (SKILLS, "Whole body", BODY, "Sitting", (), "Beginner", CHILD, ()),
    "MBP-WBD-02095-v1": ("Therapeutic yoga", "Whole body", BODY, "Squatting", (), "Intermediate", YOGA, ("Strength", "Relaxation")),
    "MBP-WBD-02119-v1": ("Therapeutic yoga", "Whole body", BODY, "Sitting", ("Chair",), "Beginner", YOGA, ("Strength", "Relaxation")),
    "MOB-WRH-02225-v1": ("Stretching", "Hand", ("Wrist", "Hand & fingers"), "Sitting", NONE, "Beginner", MSK, ("Flexibility",)),
    "NMC-HIP-02001-v1": ("Motor control & core", "Hip", ("Hips",), "Supine", NONE, "Intermediate", (*MSK, "Women's health"), ("Motor control",)),
    "AER-WBD-02055-v1": ("Arm and seated", "Whole body", BODY, "Sitting", NONE, "Beginner", DANCE, ("Endurance",)),
    "AER-WBD-02057-v1": ("Stepping and low-impact", "Whole body", BODY, "Standing", NONE, "Beginner", DANCE, ("Endurance", "Balance")),
    "AER-WBD-02062-v1": ("Stepping and low-impact", "Whole body", BODY, "Standing", NONE, "Beginner", DANCE, ("Endurance", "Balance")),
    "MAN-ANK-02071-v1": ("Joint mobilisation", "Ankle & Foot", ("Ankle", "Foot"), "Prone", (), "Intermediate", MSK, ("Range of motion",)),
    "MOB-PEL-02304-v1": ("Range of motion", "Pelvis", ("Core & pelvis",), "Semi-reclined", ("Pillow or cushion",), "Beginner", PELVIC, ("Pregnancy and postnatal recovery", "Circulation and swelling")),
    "FUN-PEL-02313-v1": ("Bed-level & early mobilisation", "Pelvis", ("Core & pelvis",), "Side-lying", ("Bed",), "Beginner", PELVIC, ("Pregnancy and postnatal recovery",)),
    "NMC-WBD-01744-v1": (SKILLS, "Whole body", BODY, "Prone", (), "Beginner", CHILD, ()),
    "NMC-WBD-01745-v1": (SKILLS, "Whole body", BODY, "Four-point kneeling", (), "Beginner", CHILD, ()),
    "NMC-WBD-01746-v1": (SKILLS, "Whole body", BODY, "Standing", (), "Intermediate", CHILD, ()),
    "NMC-WBD-01747-v1": (SKILLS, "Whole body", BODY, "Four-point kneeling", (), "Beginner", CHILD, ()),
    "NMC-WBD-01748-v1": (SKILLS, "Whole body", BODY, "Supine", (), "Intermediate", CHILD, ()),
    "NMC-WBD-01749-v1": (SKILLS, "Whole body", BODY, "Supine", (), "Beginner", CHILD, ()),
    "NMC-WBD-01750-v1": (SKILLS, "Whole body", BODY, "Floor sitting", (), "Beginner", CHILD, ()),
    "NMC-WBD-01751-v1": (SKILLS, "Whole body", BODY, "Supine", (), "Beginner", CHILD, ()),
    "NMC-WBD-01752-v1": (SKILLS, "Whole body", BODY, "Supine", (), "Beginner", CHILD, ()),
    "NMC-WBD-01753-v1": (SKILLS, "Whole body", BODY, "Supine", ("Gym ball",), "Intermediate", CHILD, ()),
    "NMC-WBD-01710-v1": (REACTIONS, "Whole body", BODY, "Prone", ("Gym ball",), "Intermediate", CHILD, ("Balance",)),
    "NMC-WBD-01711-v1": (REACTIONS, "Whole body", BODY, "Floor sitting", (), "Intermediate", CHILD, ("Balance",)),
    "NMC-WBD-01712-v1": (REACTIONS, "Whole body", BODY, "Floor sitting", (), "Intermediate", CHILD, ("Balance",)),
    "NMC-WBD-01713-v1": (REACTIONS, "Whole body", BODY, "Held by carer", (), "Intermediate", CHILD, ("Balance",)),
    "FUN-WBD-01769-v1": (CONDITION, "Whole body", BODY, "Walking", ("Treadmill",), "Intermediate", CHILD, ("Function and daily activities",)),
    "RES-THO-01942-v1": ("Lung expansion", "Thoracic", ("Thoracic",), "In bed", (), "Intermediate", CHEST, ("Breathing",)),
    "MAN-THO-01949-v1": ("Chest physiotherapy", "Thoracic", ("Thoracic",), "In bed", (), "Intermediate", CHEST, ("Breathing",)),
}  # fmt: skip

# Movement comes from the title rules only (EL-D-019). Matches not written:
MOVEMENT_DROP: dict[str, str] = {
    "MBP-WBD-02095-v1": "names a position (deep squat)",
    "NMC-WBD-01748-v1": "names a reflex (TLR flexion), not a joint movement",
}


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, DATA / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stop(why: str) -> None:
    raise SystemExit(f"STOPPED: {why}")


def exercise_id(bank_id: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"exercise:{bank_id}"))


def _sheet(book, name: str) -> list[dict]:
    rows = book[name].iter_rows(values_only=True)
    head = next(rows)
    return [dict(zip(head, row)) for row in rows if row[0]]


def read_rows(path: Path) -> list[dict]:
    """The 32 rows of "Final list", in the order of that sheet."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != SOURCE_SHA256:
        stop(f"{path.name} has sha256 {digest}, expected {SOURCE_SHA256}")
    book = openpyxl.load_workbook(path, data_only=True)
    decision = _sheet(book, "Your decision")
    if collections.Counter(r["Our suggestion"] for r in decision) != DECIDED:
        stop(f"sheet 'Your decision' does not hold {DECIDED}")
    wanted = [r["Exercise ID"] for r in decision if r["Our suggestion"] == "ADD"] + list(ALSO)
    if len(wanted) != ROWS or len(set(wanted)) != ROWS or set(wanted) != set(TAGS):
        stop(f"expected {ROWS} different exercises, the same as in TAGS; got {len(set(wanted))}")
    rows = [r for r in _sheet(book, "Final list") if r["Exercise ID"] in TAGS]
    if [r["Exercise ID"] for r in rows] != list(dict.fromkeys(r["Exercise ID"] for r in rows)) or len(rows) != ROWS:
        stop("an exercise is missing in sheet 'Final list' or is there twice")
    return rows


def build(rows: list[dict]) -> dict:
    new = _load("el_new_20261223")
    domain_of = {c: d for d, c in new.CATEGORIES}
    body_parts = {row[4] for row in new.EXERCISES}
    known = {group: {n for n, _ in values} for group, values in new.VALUES.items()}

    exercises, links = [], []
    for r in rows:
        key, title, text = r["Exercise ID"], r["Exercise name"], r["Instruction in AV Suite"]
        mode = RX_MODE[r["Who does it"]]
        category, body, joints, position, equipment, difficulty, specialty, objective = TAGS[key]
        if title != " ".join(title.split()) or not text or len(text.split()) > MAX_WORDS:
            stop(f"{key}: name with extra spaces, or instruction empty or over {MAX_WORDS} words")
        if body not in body_parts or category not in domain_of:
            stop(f"{key}: unknown body part or category")
        exercises.append((exercise_id(key), key, title, text, body, mode))
        movement = tuple(dict.fromkeys(v for v, _ in rules.title_movements(title)))
        if key in MOVEMENT_DROP:
            if not movement:
                stop(f"{key}: MOVEMENT_DROP without a match")
            movement = ()
        tags = (joints, (position,), movement, equipment, (difficulty,), specialty, objective, (ASSISTANCE[mode],))
        links += [(key, "domain", domain_of[category]), (key, "category", category)]
        for group, names in zip(GROUPS, tags):
            for name in names:
                if name not in known[group]:
                    stop(f"{key}: unknown {group} value {name!r}")
                links.append((key, group, name))
    if collections.Counter(row[5] for row in exercises) != RX_COUNT:
        stop(f"expected {RX_COUNT}")
    if len(set(links)) != len(links):
        stop("a link appears twice")
    return {"SOURCE_SHA256": SOURCE_SHA256, "EXERCISES": exercises, "LINKS": links}


COMMENTS = {
    "SOURCE_SHA256": "sha256 of the founders' sheet (New exercises for approval 20Dec2026.xlsx).",
    "EXERCISES": "(id, bank_key, title, description, body_part, rx_mode)",
    "LINKS": "(bank_key, group, name)",
}


def render(data: dict) -> str:
    out = [
        '"""32 library exercises, 24 Dec 2026 (EL-D-022). Generated by',
        "backend/scripts/el_fix/build_el_fix.py; frozen, do not edit by hand.",
        "Read by revision elfix20261224.",
        '"""',
        "",
        "# ruff: noqa: E501",
    ]
    for name, value in data.items():
        out += ["", f"# {COMMENTS[name]}"]
        if isinstance(value, list):
            out += [f"{name} = ["] + [f"    {row!r}," for row in value] + ["]"]
        else:
            out.append(f"{name} = {value!r}")
    return "\n".join(out) + "\n"


def table(data: dict) -> str:
    """The review table: id, name, who, body part and every tag."""
    tags: dict = collections.defaultdict(lambda: collections.defaultdict(list))
    for key, group, name in data["LINKS"]:
        tags[key][group].append(name)
    head = ["ID", "Name", "Who", "Body part", "domain", "category", *GROUPS]
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for _id, key, title, _text, body, mode in data["EXERCISES"]:
        cells = [key, title, mode, body] + [", ".join(tags[key][g]) or "(empty)" for g in head[4:]]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the exercise data of revision elfix20261224.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--table-out", type=Path)
    args = parser.parse_args(argv)
    data = build(read_rows(args.source))
    args.out.write_text(render(data), encoding="utf-8")
    if args.table_out:
        args.table_out.write_text(table(data), encoding="utf-8")
    print(f"{len(data['EXERCISES'])} exercises, {len(data['LINKS'])} links")
    return 0


if __name__ == "__main__":
    sys.exit(main())
