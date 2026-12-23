"""
Exercise categories: the tag groups and values a library exercise can carry.

Founders' feedback item 1 (23 Oct 2026) asked for 30+ categories. The
eleven groups and the panel order stay as decided for EL-1 (27 Oct). Since
10 Dec 2026 the values come from the founders' exercise bank: Joint/Region
keeps its values (head to toe) except Shoulder girdle, which is switched off,
every other group uses the bank's own vocabulary (decisions 10 Dec 2026). An
exercise can carry several values, also inside one group. A group with no
values (Property of water, Age group) is not seeded and does not show in the
panel.

Every category id is a uuid5 of "<group>:<name>", so the same category has
the same id on every database. VALUES is a copy of VALUES in
alembic/data/el_new_20261223.py: the list of revision eltags20261210 plus the
five values revision elnew20261223 adds or switches on again; a test checks
they match. Values that left the list stay
in the database as inactive rows.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

# Namespace for the category ids. Never change it: ids already stored in
# exercise_category_links depend on it.
CATEGORY_NAMESPACE = uuid.UUID("6f1c2b8e-4a7d-5e93-9b1f-0c3d5a7e9f21")

# (key, label), in the order the filter panel shows the groups.
GROUPS: tuple[tuple[str, str], ...] = (
    ("joint_region", "Joint/Region"),
    ("position", "Position"),
    ("movement", "Movement"),
    ("equipment", "Equipment"),
    ("difficulty", "Difficulty"),
    ("specialty", "Specialty"),
    ("objective", "Objective"),
    ("condition", "Condition"),
    ("water_property", "Property of water"),
    ("assistance", "Assistance"),
    ("age_group", "Age group"),
)

VALUES: dict[str, tuple[str, ...]] = {
    "joint_region": (
        "Facial",
        "TMJ",
        "Vestibular",
        "Cervical",
        "Shoulder",
        "Scapula",
        "Arms",
        "Elbow",
        "Wrist",
        "Hand & fingers",
        "Chest",
        "Thoracic",
        "Back",
        "Lumbar",
        "Core & pelvis",
        "Pelvic floor",
        "Hips",
        "Legs",
        "Knee",
        "Above knee amputation",
        "Below knee amputation",
        "Ankle",
        "Foot",
        "Total body",
    ),
    "position": (
        "Standing",
        "Walking",
        "Running",
        "Step or stairs",
        "Squatting",
        "Kneeling",
        "Four-point kneeling",
        "Sitting",
        "Floor sitting",
        "In wheelchair",
        "Semi-reclined",
        "Supine",
        "Side-lying",
        "Prone",
        "In bed",
        "In water",
        "Held by carer",
    ),
    "movement": (
        "Flexion",
        "Extension",
        "Abduction",
        "Adduction",
        "Horizontal abduction",
        "Horizontal adduction",
        "Internal rotation",
        "External rotation",
        "Rotation",
        "Lateral flexion",
        "Elevation",
        "Depression",
        "Protraction",
        "Retraction",
        "Scaption",
        "Dorsiflexion",
        "Plantarflexion",
        "Inversion",
        "Eversion",
        "Pronation",
        "Supination",
        "Radial deviation",
        "Ulnar deviation",
        "Opposition",
        "Lateral deviation",
    ),
    "equipment": (
        "No equipment",
        "Resistance band",
        "Dumbbell",
        "Cuff weight",
        "Kettlebell",
        "Barbell",
        "Medicine ball",
        "Gym ball",
        "Small ball",
        "Massage ball",
        "Foam roller",
        "Exercise machine",
        "Pulley",
        "Treadmill",
        "Cycle ergometer",
        "Chair",
        "Bench",
        "Table",
        "Bed",
        "Wall",
        "Step",
        "Box",
        "Pillow or cushion",
        "Bolster or wedge",
        "Towel",
        "Strap",
        "Stick",
        "Therapy putty",
        "Fine motor kit",
        "Household items",
        "Toys",
        "Wobble board",
        "Foam pad",
        "BOSU",
        "Rebounder",
        "Cones",
        "Agility ladder",
        "Target card",
        "Mirror box",
        "Breathing device",
        "Tape",
        "Splint or brace",
        "Walking stick",
        "Crutches",
        "Walking frame",
        "Parallel bars",
        "Grab rail",
        "Wheelchair",
        "Pool",
        "Vehicle",
    ),
    "difficulty": (
        "Beginner",
        "Intermediate",
        "Advanced",
    ),
    "specialty": (
        "Musculoskeletal & orthopaedic",
        "Sports",
        "Neurology",
        "Geriatrics",
        "Vestibular",
        "Cardiovascular & pulmonary",
        "Critical care",
        "Women's health",
        "Pelvic health",
        "Men's health",
        "Paediatrics",
        "Hand therapy",
        "Chronic pain",
        "Oncology",
        "Occupational health",
        "Amputee",
    ),
    "objective": (
        "Range of motion",
        "Flexibility",
        "Strength",
        "Power and agility",
        "Endurance",
        "Motor control",
        "Balance",
        "Proprioception",
        "Falls prevention",
        "Posture",
        "Pain relief",
        "Relaxation",
        "Breathing",
        "Dizziness and gaze stability",
        "Nerve mobility",
        "Hand function",
        "Function and daily activities",
        "Return to work or sport",
        "Warm-up",
        "Continence",
        "Pregnancy and postnatal recovery",
        "Circulation and swelling",
        "Tissue healing",
        "Positioning and protection",
        "Support and feedback",
        "Motor development",
    ),
    "condition": (
        "Low back pain",
        "Sciatica",
        "Neck pain and headache",
        "Ankylosing spondylitis",
        "Frozen shoulder",
        "Rotator cuff pain",
        "Tennis elbow",
        "Wrist fracture",
        "Total hip replacement",
        "Knee osteoarthritis",
        "Total knee replacement",
        "Patellofemoral pain",
        "ACL reconstruction",
        "Ankle sprain",
        "Plantar heel pain",
        "Stroke",
        "Parkinson's disease",
        "Vertigo and dizziness",
        "Falls risk and frailty",
        "Fibromyalgia and widespread pain",
    ),
    "water_property": (),
    "assistance": (
        "Independent",
        "Assisted",
        "Therapist-applied",
    ),
    "age_group": (),
}

GROUP_KEYS: tuple[str, ...] = tuple(key for key, _ in GROUPS)

# Panel order: the structure groups (Domain, Category; EL-D-012, seeded by
# revision e7c3a9f1b5d2, see exercise_structure.py) come first, then the
# EL-D-005 groups above. Kept as a literal so this module does not import
# exercise_structure (which imports CATEGORY_NAMESPACE from here).
PANEL_GROUPS: tuple[tuple[str, str], ...] = (("domain", "Domain"), ("category", "Category")) + GROUPS
GROUP_LABELS: dict[str, str] = dict(PANEL_GROUPS)
GROUP_RANK: dict[str, int] = {key: i for i, (key, _) in enumerate(PANEL_GROUPS)}


def category_id(group_key: str, name: str) -> uuid.UUID:
    return uuid.uuid5(CATEGORY_NAMESPACE, f"{group_key}:{name}")


@dataclass(frozen=True)
class CategorySeed:
    id: uuid.UUID
    group_key: str
    name: str
    sort_order: int


def seed_rows() -> list[CategorySeed]:
    rows: list[CategorySeed] = []
    for group_key in GROUP_KEYS:
        for i, name in enumerate(VALUES[group_key]):
            rows.append(CategorySeed(category_id(group_key, name), group_key, name, i))
    return rows
