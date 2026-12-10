"""Build the Exercise Library tag data (EL tags, 10 Dec 2026).

    python backend/scripts/el_tags/build_el_tags.py <exercise bank .xlsx> [--out-dir DIR]

Reads the founders' exercise bank and the exercise data already frozen in the
repo, and writes:
- backend/alembic/data/el_tags_20261210.py (values, links, values to switch off);
- <out-dir>/el_tags_review.csv (one row per exercise, every tag with its source);
- <out-dir>/el_tags_report.json (counts and tables for the sign-off document).

The same inputs always give the same output. Nothing here talks to a database.

How a tag is decided:
1. Bank exercises (1656): each bank column is mapped through the crosswalk in
   el_vocab.py. Difficulty comes from the bank level (1-2 Beginner,
   3 Intermediate, 4-5 Advanced) unless the clinical check in
   el_tags_checks.py says otherwise. Condition comes only from the bank's
   condition pathway sheet (direct exercise links).
2. Other exercises (1215): the rules in el_rules.py (description, title, the
   library folder), plus "category agreement": when at least 90% of the bank
   exercises in the same library category (at least 10 of them) carry a
   value, the other exercises of that category get it too.
3. Joint/Region keeps the 25 values it had before, minus
   el_vocab.JOINT_REGION_OFF (switched off); only exercises with no
   Joint/Region link today get one: bank exercises from bank Body region /
   Joint(s), the others from the title.
4. A group where two rules disagree gets no tag; the exercise is listed for a
   clinician. A value carried by fewer than 3 exercises is left out.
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import el_rules as rules  # noqa: E402
import el_tags_checks as checks  # noqa: E402
import el_vocab as vocab  # noqa: E402
from el_source import BACKEND, Bank, Exercise, joint_region_linked, load_bank, load_exercises  # noqa: E402

DATE = "20261210"
DATA_FILE = BACKEND / "alembic" / "data" / f"el_tags_{DATE}.py"

GROUP_ORDER = (
    "joint_region", "position", "movement", "equipment", "difficulty", "specialty",
    "objective", "condition", "water_property", "assistance", "age_group",
)
CONSENSUS_GROUPS = ("objective", "assistance", "age_group", "difficulty")
CONSENSUS_SHARE = 0.9
CONSENSUS_MIN_ROWS = 10
REGION_WORD_SHARE = 0.75
REGION_WORD_MIN_ROWS = 5
MIN_EXERCISES = 3


def old_values() -> dict[str, tuple[str, ...]]:
    """The values of every group before revision eltags20261210 (its frozen BEFORE list).

    Read from the migration and not from app/services/exercise_categories.py,
    which already holds the new values: the output must not depend on it.
    """
    path = BACKEND / "alembic" / "versions" / f"{DATE}_el_tags.py"
    spec = importlib.util.spec_from_file_location(f"el_tags_revision_{DATE}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.BEFORE


def current_joint_regions() -> tuple[str, ...]:
    return tuple(n for n in old_values()["joint_region"] if n not in vocab.JOINT_REGION_OFF)


class Tags:
    """exercise id -> group -> value -> source (first source wins)."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, dict[str, str]]] = collections.defaultdict(lambda: collections.defaultdict(dict))

    def add(self, ex_id: str, group: str, value: str, source: str) -> None:
        self.data[ex_id][group].setdefault(value, source)

    def get(self, ex_id: str, group: str) -> dict[str, str]:
        return self.data.get(ex_id, {}).get(group, {})

    def drop(self, group: str, value: str) -> int:
        n = 0
        for groups in self.data.values():
            if value in groups.get(group, {}):
                del groups[group][value]
                n += 1
        return n


def split_list(value) -> list[str]:
    return [p.strip() for p in str(value or "").split(",") if p.strip()]


def objective_parts(goal: str | None) -> list[str]:
    goal = (goal or "").strip()
    if not goal:
        return []
    if goal in vocab.OBJECTIVE_WHOLE:
        return [goal]
    return split_list(goal)


def map_objective(part: str) -> tuple[str, ...] | None:
    if part in vocab.OBJECTIVE_WHOLE:
        return vocab.OBJECTIVE_WHOLE[part]
    return vocab.OBJECTIVE.get(part)


# ---------------------------------------------------------------------------
# 1. Bank exercises
# ---------------------------------------------------------------------------


def tag_bank(exercises: list[Exercise], tags: Tags, report: dict) -> None:
    unmapped: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    p4_diff: list[dict] = []
    for ex in exercises:
        row = ex.bank
        if row is None:
            continue
        i = ex.id
        for group, column, table in (
            ("position", "Position", vocab.POSITION),
            ("equipment", "Equipment", vocab.EQUIPMENT),
            ("assistance", "Performed by", vocab.ASSISTANCE),
        ):
            raw = (row[column] or "").strip()
            if raw not in table:
                unmapped[group][raw] += 1
                continue
            for value in table[raw]:
                tags.add(i, group, value, f"bank {column}: {raw}")
        raw = (row["Movement"] or "").strip()
        key = raw if raw in vocab.MOVEMENT or raw in vocab.MOVEMENT_NONE else raw.lower()
        if key in vocab.MOVEMENT:
            for value in vocab.MOVEMENT[key]:
                tags.add(i, "movement", value, f"bank Movement: {raw}")
        elif key not in vocab.MOVEMENT_NONE and raw not in vocab.MOVEMENT_NONE:
            unmapped["movement"][raw] += 1
        for part in split_list(row["Specialty"]):
            if part not in vocab.SPECIALTY:
                unmapped["specialty"][part] += 1
                continue
            for value in vocab.SPECIALTY[part]:
                tags.add(i, "specialty", value, f"bank Specialty: {part}")
        for part in split_list(row["Population"]):
            if part not in vocab.AGE_GROUP:
                unmapped["age_group"][part] += 1
                continue
            for value in vocab.AGE_GROUP[part]:
                tags.add(i, "age_group", value, f"bank Population: {part}")
            if part in vocab.POPULATION_TO_SPECIALTY:
                tags.add(i, "specialty", vocab.POPULATION_TO_SPECIALTY[part], f"bank Population: {part}")
        for part in objective_parts(row["Goal"]):
            mapped = map_objective(part)
            if mapped is None:
                unmapped["objective"][part] += 1
                continue
            for value in mapped:
                tags.add(i, "objective", value, f"bank Goal: {part}")
        level = int(row["Level (1-5)"])
        bucket = vocab.DIFFICULTY_BY_LEVEL[level]
        key = row["Exercise ID"]
        if key in checks.DIFFICULTY:
            new, note, sources = checks.DIFFICULTY[key]
            tags.add(i, "difficulty", new, f"clinical check ({'changed' if new != bucket else 'confirmed'}): level {level}")
            p4_diff.append({"bank_key": key, "title": row["Clinical name"], "level": level, "bucket": bucket, "result": new,
                            "note": note, "sources": list(sources)})
        else:
            tags.add(i, "difficulty", bucket, f"bank Level: {level}")
    report["bank_unmapped"] = {g: dict(c) for g, c in unmapped.items() if c}
    report["p4_difficulty"] = p4_diff


def tag_conditions(bank: Bank, exercises: list[Exercise], tags: Tags, report: dict) -> None:
    by_key = {ex.bank_key: ex for ex in exercises if ex.bank_key}
    per: dict[str, set] = collections.defaultdict(set)
    for row in bank.pathways:
        name = row["Condition"]
        value = vocab.CONDITION[name]
        ex = by_key[row["Exercise ID"]]
        tags.add(ex.id, "condition", value, f"bank Condition Pathways: {name}")
        per[value].add(ex.bank_key)
    linked_collections = []
    for row in bank.collections:
        linked_collections.append({"specialty": row.get("Specialty"), "condition": row["Condition / protocol"],
                                   "launch": row.get("Launch phase")})
    report["conditions"] = {
        "pathways": {v: len(k) for v, k in sorted(per.items())},
        "pathway_names": vocab.CONDITION,
        "collections": linked_collections,
    }


# ---------------------------------------------------------------------------
# 2. Other exercises
# ---------------------------------------------------------------------------


def category_consensus(exercises: list[Exercise], tags: Tags, report: dict) -> dict[str, dict[str, list[str]]]:
    rows: dict[str, list[str]] = collections.defaultdict(list)
    for ex in exercises:
        if ex.bank:
            rows[ex.category].append(ex.id)
    out: dict[str, dict[str, list[str]]] = {}
    table = []
    for cat, ids in sorted(rows.items()):
        if len(ids) < CONSENSUS_MIN_ROWS:
            continue
        for group in CONSENSUS_GROUPS:
            counts = collections.Counter(v for i in ids for v in tags.get(i, group))
            agreed = sorted(v for v, n in counts.items() if n / len(ids) >= CONSENSUS_SHARE)
            if agreed:
                out.setdefault(cat, {})[group] = agreed
                table.append({"category": cat, "group": group, "values": agreed, "bank_rows": len(ids),
                              "shares": {v: round(counts[v] / len(ids), 3) for v in agreed}})
    report["category_consensus"] = table
    return out


def region_word_rules(exercises: list[Exercise], report: dict) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    table = []
    bank_rows = [ex.bank for ex in exercises if ex.bank]
    for word, pattern in rules.REGION_BANK_WORDS:
        hits = [r for r in bank_rows if re.search(pattern, r["Clinical name"].lower())]
        counts = collections.Counter(rules.bank_region(r["Body region"], r["Joint(s)"]) for r in hits)
        if not hits:
            table.append({"word": word, "bank_rows": 0, "used": False})
            continue
        top, n = counts.most_common(1)[0]
        used = bool(top) and len(hits) >= REGION_WORD_MIN_ROWS and n / len(hits) >= REGION_WORD_SHARE
        table.append({"word": word, "bank_rows": len(hits), "top": list(top), "share": round(n / len(hits), 3), "used": used})
        if used:
            out[word] = top
    report["region_words"] = table
    return out


def tag_non_bank(exercises: list[Exercise], tags: Tags, consensus, bank_by_id: dict, report: dict) -> None:
    conflicts: list[dict] = []
    cond_hits: dict[str, list[str]] = collections.defaultdict(list)
    for ex in exercises:
        if ex.bank_key:
            continue
        i, title, desc = ex.id, ex.title, ex.description
        folder = (ex.body_part or "").strip().lower()
        # position
        d_value, d_rule = rules.description_position(desc)
        t_values, t_rules = rules.title_position(title)
        if len(t_values) > 1:
            conflicts.append({"id": i, "title": title, "group": "position", "detail": f"title names {sorted(t_values)}"})
        elif d_value and t_values and d_value not in t_values and rules.POSITION_NARROWER.get(d_value) not in t_values:
            conflicts.append({"id": i, "title": title, "group": "position",
                              "detail": f"description says {d_value}, title says {sorted(t_values)[0]}"})
        elif d_value:
            tags.add(i, "position", d_value, f"rule {d_rule}")
        elif t_values:
            tags.add(i, "position", next(iter(t_values)), f"rule {t_rules[0]}")
        # movement
        for value, rule in rules.title_movements(title):
            tags.add(i, "movement", value, f"rule {rule}")
        # equipment
        found, unclear = rules.equipment(title, desc)
        for value, rule in found:
            tags.add(i, "equipment", value, f"rule {rule}")
        if not found and not unclear and desc:
            tags.add(i, "equipment", "No equipment", "rule EQ-NONE (no equipment named in title or description)")
        # specialty
        if folder in rules.FOLDER_SPECIALTY:
            tags.add(i, "specialty", rules.FOLDER_SPECIALTY[folder], f"rule SPEC-FOLDER ({ex.body_part})")
        elif folder == "pelvis" and re.search(rules.PELVIC_FLOOR, title.lower()):
            tags.add(i, "specialty", "Pelvic health", "rule SPEC-PELVIC-FLOOR")
        # age group from folder first
        if folder in rules.FOLDER_AGE:
            tags.add(i, "age_group", rules.FOLDER_AGE[folder], f"rule AGE-FOLDER ({ex.body_part})")
        for rule, pattern, value in rules.OBJECTIVE_WORDS:
            if re.search(pattern, title.lower()):
                tags.add(i, "objective", value, f"rule {rule}")
        for rule, pattern, keys in rules.DIFFICULTY_TWINS:
            if re.search(pattern, title.lower()):
                buckets = {vocab.DIFFICULTY_BY_LEVEL[int(bank_by_id[k]["Level (1-5)"])] for k in keys}
                if len(buckets) == 1:
                    tags.add(i, "difficulty", buckets.pop(), f"rule {rule} (bank {', '.join(keys)})")
        # category agreement
        for group, values in consensus.get(ex.category, {}).items():
            if group == "age_group" and (folder == "paediatric" or "Child" in values):
                # Child-only agreement comes from the bank's paediatric categories; it is
                # never given to an exercise filed under an adult folder.
                continue
            for value in values:
                tags.add(i, group, value, f"category agreement ({ex.category})")
        # condition (every rule went through the clinical check)
        for rule, pattern, value in rules.CONDITION_WORDS:
            if re.search(pattern, title.lower()):
                cond_hits[rule].append(i)
                decision = checks.CONDITION_RULES.get(rule)
                if decision and decision[0]:
                    tags.add(i, "condition", value, f"rule {rule} (clinical check)")
    report["non_bank_conflicts"] = conflicts
    report["condition_rule_hits"] = {r: len(v) for r, v in cond_hits.items()}


# ---------------------------------------------------------------------------
# 3. Joint/Region for exercises without a link
# ---------------------------------------------------------------------------


def tag_regions(exercises: list[Exercise], tags: Tags, word_rules, report: dict) -> list[str]:
    gaps: list[str] = []
    conflicts: list[dict] = []
    for ex in exercises:
        if not ex.body_part or joint_region_linked(ex):
            # Rows with no body_part in the repo data were linked on prod from
            # their own body_part (not readable here): never touched.
            continue
        gaps.append(ex.id)
        if ex.bank:
            for value in rules.bank_region(ex.bank["Body region"], ex.bank["Joint(s)"]):
                tags.add(ex.id, "joint_region", value, f"bank Body region: {ex.bank['Body region']} / Joint(s): {ex.bank['Joint(s)']}")
            continue
        hits, conflict = rules.title_regions(ex.title)
        if conflict:
            conflicts.append({"id": ex.id, "title": ex.title, "group": "joint_region",
                              "detail": f"title names {sorted({v for v, _ in hits})}"})
            continue
        if hits:
            for value, rule in hits:
                tags.add(ex.id, "joint_region", value, f"rule {rule}")
            continue
        t = ex.title.lower()
        for word, pattern in rules.REGION_BANK_WORDS:
            if word in word_rules and re.search(pattern, t):
                for value in word_rules[word]:
                    tags.add(ex.id, "joint_region", value, f"rule JR-BANKWORD-{word} (bank convention)")
                break
    report["region_conflicts"] = conflicts
    return gaps


# ---------------------------------------------------------------------------
# Checks and output
# ---------------------------------------------------------------------------


def enforce_minimum(exercises: list[Exercise], tags: Tags, report: dict) -> None:
    dropped = []
    for group in GROUP_ORDER:
        if group == "joint_region":
            continue
        counts = collections.Counter(v for ex in exercises for v in tags.get(ex.id, group))
        for value, n in sorted(counts.items()):
            if n < MIN_EXERCISES:
                tags.drop(group, value)
                dropped.append({"group": group, "value": value, "exercises": n})
    report["dropped_under_minimum"] = dropped


def progression_review(bank: Bank, report: dict) -> None:
    by = bank.by_id

    def lv(k):
        return int(by[k]["Level (1-5)"])

    inv, same = [], set()
    for r in bank.rows:
        k = r["Exercise ID"]
        e, h = r["Next easier (ID)"], r["Next harder (ID)"]
        if e and lv(e) > lv(k):
            inv.append((e, k, "Next easier"))
        if h and lv(h) < lv(k):
            inv.append((k, h, "Next harder"))
        for n in (e, h):
            if n and lv(n) == lv(k):
                same.add(tuple(sorted((n, k))))
    ladders = collections.defaultdict(list)
    for r in bank.ladders:
        ladders[r["Ladder"]].append((int(r["Step"]), r["Exercise ID"]))
    for name, steps in ladders.items():
        steps.sort()
        for (_, a), (_, b) in zip(steps, steps[1:]):
            if lv(b) < lv(a):
                inv.append((a, b, f"Ladder: {name}"))
    seen, rows = set(), []
    for easier, harder, where in inv:
        if (easier, harder) in seen:
            continue
        seen.add((easier, harder))
        rows.append({
            "easier": easier, "easier_title": by[easier]["Clinical name"], "easier_level": lv(easier),
            "harder": harder, "harder_title": by[harder]["Clinical name"], "harder_level": lv(harder), "where": where,
            "crosses_bucket": vocab.DIFFICULTY_BY_LEVEL[lv(easier)] != vocab.DIFFICULTY_BY_LEVEL[lv(harder)],
        })
    report["progression_inversions"] = sorted(rows, key=lambda x: x["easier"])
    report["progression_same_level_pairs"] = len(same)
    report["progression_links"] = sum(1 for r in bank.rows if r["Next easier (ID)"] or r["Next harder (ID)"])
    report["ladders"] = len(ladders)


def level_content_review(bank: Bank, report: dict) -> None:
    out = []
    for r in bank.rows:
        level = int(r["Level (1-5)"])
        name = r["Clinical name"].lower()
        why = []
        if level >= 4:
            if r["Category"] == "Bed-level & early mobilisation" or r["Position"] in ("In bed", "Edge of bed"):
                why.append("bed-level or early mobilisation at level 4-5")
            if "post-op" in name or "post-operative" in name:
                why.append("post-op at level 4-5")
            if r["Population"] == "Older adult":
                why.append("older adult only at level 4-5")
            if r["Domain"] == "Respiratory & Breathing" or "breath" in name:
                why.append("breathing at level 4-5")
        if level <= 2:
            if r["Contraction type"] == "Plyometric" or re.search(r"\b(jump|jumps|hop|hops|hopping|bounding|pogo|plyometric)\b", name):
                why.append("plyometric or jump at level 1-2")
            if re.search(r"sprint|shuttle|acceleration", name):
                why.append("sprint at level 1-2")
            if "single-leg" in name and "support" not in r["Position"].lower() and "support" not in name and r["Position"] in ("Standing", "In pool", "Walking"):
                why.append("single-leg without support at level 1-2")
            if r["Category"] == "Power & agility" or "power" in (r["Goal"] or "").lower():
                why.append("power at level 1-2")
            if r["Equipment"] in ("Barbell", "Kettlebell", "Plyo box"):
                why.append(f"loaded ({r['Equipment']}) at level 1-2")
        if why:
            out.append({"bank_key": r["Exercise ID"], "title": r["Clinical name"], "level": level, "why": why})
    report["level_content_doubts"] = out


def family_review(bank: Bank, report: dict) -> None:
    """Same family: a variant whose name says it is supported or lighter must not sit above the plain one."""
    fam = collections.defaultdict(list)
    for r in bank.rows:
        fam[r["Family ID"]].append(r)
    easier_marks = re.compile(r"with support|supported|assisted|– wall|– chair|water bottle|– knees\b|arm only|legs only", re.I)
    out = []
    multi = 0
    for fid, rows in fam.items():
        if len(rows) < 2:
            continue
        multi += 1
        for a in rows:
            for b in rows:
                if a is b:
                    continue
                if easier_marks.search(a["Clinical name"]) and not easier_marks.search(b["Clinical name"]) and \
                        a["Equipment"] == b["Equipment"] and int(a["Level (1-5)"]) > int(b["Level (1-5)"]):
                    out.append({"family": fid, "supported": a["Clinical name"], "supported_level": int(a["Level (1-5)"]),
                                "plain": b["Clinical name"], "plain_level": int(b["Level (1-5)"])})
    report["family_doubts"] = out
    report["families_with_variants"] = multi


def write_outputs(exercises, tags: Tags, gaps, out_dir: Path, report: dict, xlsx_sha: str) -> None:
    old = old_values()
    regions = current_joint_regions()
    values: dict[str, list[tuple[str, int]]] = {"joint_region": [(n, i) for i, n in enumerate(regions)]}
    for group in GROUP_ORDER[1:]:
        used = {v for ex in exercises for v in tags.get(ex.id, group)}
        values[group] = [(n, i) for i, n in enumerate([v for v in vocab.VALUES[group] if v in used])]
    unused = {g: [v for v in vocab.VALUES[g] if v not in {n for n, _ in values[g]}] for g in vocab.VALUES}
    deactivate = {g: sorted(set(old.get(g, ())) - {n for n, _ in values[g]}) for g in GROUP_ORDER[1:]}
    deactivate["joint_region"] = sorted(vocab.JOINT_REGION_OFF)

    # Every tag must name a value of its group (a switched-off or empty group gets none).
    for ex in exercises:
        for group in GROUP_ORDER:
            names = {n for n, _ in values[group]}
            stray = sorted(set(tags.get(ex.id, group)) - names)
            assert not stray, f"{ex.id} {group}: {stray} is not a value of the group"

    gap_set = set(gaps)
    bank_links, id_links = [], []
    for ex in exercises:
        for group in GROUP_ORDER:
            for value in sorted(tags.get(ex.id, group)):
                if group == "joint_region":
                    assert ex.id in gap_set
                    id_links.append((ex.id, group, value))
                elif ex.bank_key:
                    bank_links.append((ex.bank_key, group, value))
                else:
                    id_links.append((ex.id, group, value))
    bank_links.sort()
    id_links.sort()
    counts = {}
    for group in GROUP_ORDER:
        counts[group] = {
            "values": len(values[group]),
            "bank_links": sum(1 for _, g, _ in bank_links if g == group),
            "id_links": sum(1 for _, g, _ in id_links if g == group),
        }

    def fmt_list(items, per_line=1):
        return "[\n" + "".join(f"    {item!r},\n" for item in items) + "]"

    lines = [
        '"""Exercise Library tags (generated 10 Dec 2026 by backend/scripts/el_tags/build_el_tags.py).',
        "",
        "Built from the founders' exercise bank (Aarogya_Virohan_Exercise_Bank_19Nov.xlsx,",
        f"sha256 {xlsx_sha}) and the exercise data frozen in",
        "the repo (master list import, el_structure_20nov.py, el_descriptions_20nov.py, revision",
        "elimg20261203). Do not edit by hand: change the script and run it again.",
        "",
        "VALUES      group -> [(name, sort_order)]: the values of every tag group. Joint/Region",
        "            keeps its 25 values minus Shoulder girdle; the other groups use the bank's own",
        "            vocabulary. Property of water and Age group have no values.",
        "BANK_LINKS  [(bank_key, group, value)] for the 1656 bank exercises (exercises.bank_key).",
        "ID_LINKS    [(exercise_id, group, value)] for exercises without a bank_key, and the",
        "            Joint/Region link of exercises that have none today.",
        "DEACTIVATE  group -> [value names in use today that are not in VALUES].",
        "COUNTS      group -> number of values and links, checked by tests/test_el_tags_data.py.",
        "Domain and Category are not part of this file.",
        '"""',
        "",
        f"BANK_SHA256 = {xlsx_sha!r}",
        "",
        "VALUES = {",
    ]
    for group in GROUP_ORDER:
        lines.append(f"    {group!r}: [")
        for n, i in values[group]:
            lines.append(f"        ({n!r}, {i}),")
        lines.append("    ],")
    lines.append("}")
    lines.append("")
    lines.append("DEACTIVATE = {")
    for group in GROUP_ORDER:
        lines.append(f"    {group!r}: {deactivate[group]!r},")
    lines.append("}")
    lines.append("")
    lines.append("COUNTS = {")
    for group in GROUP_ORDER:
        lines.append(f"    {group!r}: {counts[group]!r},")
    lines.append("}")
    lines.append("")
    lines.append("BANK_LINKS = " + fmt_list(bank_links))
    lines.append("")
    lines.append("ID_LINKS = " + fmt_list(id_links))
    lines.append("")
    DATA_FILE.write_text("\n".join(lines))

    # review CSV
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "el_tags_review.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        head = ["exercise_id", "bank_key", "title", "hidden", "body_part", "library_category"]
        for group in GROUP_ORDER:
            head += [group, f"{group}_source"]
        w.writerow(head)
        for ex in sorted(exercises, key=lambda e: (e.bank_key is None, e.bank_key or "", e.title.lower(), e.id)):
            row = [ex.id, ex.bank_key or "", ex.title, "yes" if ex.hidden else "", ex.body_part, ex.category]
            for group in GROUP_ORDER:
                t = tags.get(ex.id, group)
                row += ["; ".join(sorted(t)), "; ".join(f"{v}: {t[v]}" for v in sorted(t))]
            w.writerow(row)

    # coverage
    visible = [ex for ex in exercises if not ex.hidden]
    coverage = {}
    for group in GROUP_ORDER:
        tagged = [ex for ex in exercises if tags.get(ex.id, group)]
        coverage[group] = {
            "tagged": len(tagged),
            "tagged_visible": sum(1 for ex in tagged if not ex.hidden),
            "bank_tagged": sum(1 for ex in tagged if ex.bank_key),
            "non_bank_tagged": sum(1 for ex in tagged if not ex.bank_key),
        }
    per_value = {g: collections.Counter(v for ex in exercises for v in tags.get(ex.id, g)) for g in GROUP_ORDER}
    report.update({
        "xlsx_sha256": xlsx_sha,
        "exercises": len(exercises),
        "visible": len(visible),
        "hidden": len(exercises) - len(visible),
        "bank": sum(1 for ex in exercises if ex.bank_key),
        "non_bank": sum(1 for ex in exercises if not ex.bank_key),
        "joint_region_gaps": len(gaps),
        "joint_region_gaps_visible": sum(1 for ex in exercises if ex.id in gap_set and not ex.hidden),
        "values": {g: [n for n, _ in values[g]] for g in GROUP_ORDER},
        "unused_vocab": {g: v for g, v in unused.items() if v},
        "per_value": {g: dict(sorted(c.items())) for g, c in per_value.items()},
        "deactivate": deactivate,
        "counts": counts,
        "coverage": coverage,
    })
    (out_dir / "el_tags_report.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=list))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--out-dir", type=Path, default=Path("el_tags_out"))
    args = ap.parse_args(argv)
    xlsx_sha = hashlib.sha256(args.xlsx.read_bytes()).hexdigest()
    bank = load_bank(args.xlsx)
    if not bank.sha_ok:
        print("The bank's Exercise ID list does not match the expected 1656 IDs; stopping.", file=sys.stderr)
        return 2
    exercises = load_exercises(bank)
    assert len(exercises) == 2871 and sum(1 for e in exercises if e.bank_key) == 1656
    report: dict = {}
    tags = Tags()
    tag_bank(exercises, tags, report)
    tag_conditions(bank, exercises, tags, report)
    consensus = category_consensus(exercises, tags, report)
    tag_non_bank(exercises, tags, consensus, bank.by_id, report)
    word_rules = region_word_rules(exercises, report)
    gaps = tag_regions(exercises, tags, word_rules, report)
    progression_review(bank, report)
    level_content_review(bank, report)
    family_review(bank, report)
    report["p4_for_clinician"] = {k: {"question": q, "sources": list(src), "title": bank.by_id[k]["Clinical name"],
                                      "level": int(bank.by_id[k]["Level (1-5)"])} for k, (q, src) in checks.DIFFICULTY_FOR_CLINICIAN.items()}
    report["p4_condition_rules"] = {k: {"keep": keep, "note": note, "sources": list(src)} for k, (keep, note, src) in checks.CONDITION_RULES.items()}
    report["p4_searches"] = checks.SEARCHES
    enforce_minimum(exercises, tags, report)
    write_outputs(exercises, tags, gaps, args.out_dir, report, xlsx_sha)
    print(f"wrote {DATA_FILE.relative_to(BACKEND.parent)} and {args.out_dir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
