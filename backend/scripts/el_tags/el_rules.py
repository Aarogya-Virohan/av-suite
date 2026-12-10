"""Tag rules for exercises that are not in the bank (input of build_el_tags.py).

Each rule returns (value, rule id). A rule only fires on clear wording; when
two rules disagree inside one group the exercise gets no tag in that group and
is listed for a clinician (see build_el_tags.py).
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Joint/Region (the values in build_el_tags.current_joint_regions). Used for
# exercises without a Joint/Region link only.
# ---------------------------------------------------------------------------


def bank_region(body_region: str | None, joints: str | None) -> tuple[str, ...]:
    """Bank "Body region" + "Joint(s)" -> current Joint/Region values."""
    r = (body_region or "").strip()
    j = (joints or "").strip().lower()
    if r == "Whole body":
        if j in ("lower limb",):
            return ("Legs",)
        if j in ("upper limb",):
            return ("Arms",)
        if j in ("head and eyes", "inner ear"):
            return ("Vestibular",)
        if j == "spine":
            return ("Back",)
        if j in ("trunk and pelvis", "pelvis and trunk", "trunk"):
            return ("Core & pelvis",)
        if j == "residual limb":
            return ()
        return ("Total body",)
    if r == "Shoulder girdle":
        return ("Shoulder",)
    if r == "Hip":
        return ("Hips",)
    if r == "Knee":
        return ("Knee",)
    if r == "Lumbar":
        return ("Lumbar",)
    if r == "Thoracic":
        return ("Chest",) if j in ("thorax", "ribs") else ("Thoracic",)
    if r == "Neck":
        return ("Cervical",)
    if r == "Pelvis":
        return ("Pelvic floor",) if j == "pelvic floor" else ("Core & pelvis",)
    if r == "Head & face":
        if j in ("face",):
            return ("Facial",)
        if j.startswith("temporomandibular"):
            return ("TMJ",)
        if j in ("head and eyes", "inner ear"):
            return ("Vestibular",)
        return ()
    if r == "Elbow & forearm":
        return ("Elbow",)
    if r == "Upper arm":
        return ("Arms",)
    if r == "Wrist & hand":
        if j == "wrist":
            return ("Wrist",)
        if j in ("hand", "fingers", "thumb", "thumb (cmc)", "fingers (mcp/ip)", "fingers (mcp, ip)"):
            return ("Hand & fingers",)
        return ("Wrist", "Hand & fingers")
    if r == "Ankle & foot":
        if j in ("ankle", "talocrural", "subtalar"):
            return ("Ankle",)
        if j in ("foot", "toes", "midfoot", "first mtp"):
            return ("Foot",)
        return ("Ankle", "Foot")
    return ()


# Anatomical words in a title -> region. A title naming two different regions
# gets no region (conflict).
REGION_WORDS: tuple[tuple[str, str, str], ...] = (
    ("JR-ANKLE", r"\bankle|\bdorsiflexion|\bplantarflexion|\bcalf\b|\bheel raise|\bheel walking|\btoe walking", "Ankle"),
    ("JR-FOOT", r"\bfoot\b|\btoes?\b|\barch\b", "Foot"),
    ("JR-KNEE", r"\bknee\b(?!-to-wall)|\bquad(riceps)?\b|\bhamstring curl", "Knee"),
    ("JR-HIP", r"\bhip\b|\bglute|\bclamshell", "Hips"),
    ("JR-SHOULDER", r"\bshoulder|\bscapular?\b", "Shoulder"),
    ("JR-NECK", r"\bneck\b|\bcervical|\bchin tuck", "Cervical"),
    ("JR-WRIST", r"\bwrist", "Wrist"),
    ("JR-HAND", r"\bhand\b|\bfingers?\b|\bgrasp|\bgrip\b|\bpinch", "Hand & fingers"),
    ("JR-ELBOW", r"\belbow", "Elbow"),
    ("JR-ARM", r"\bupper-limb\b|\bupper limb\b|\barm\b", "Arms"),
    ("JR-BREATH", r"\bbreath|\bhuff\b|\bcough|\binspiratory|\bexpiratory|\bthoracic expansion|\bsegmental expansion|\bsecretion", "Chest"),
    ("JR-VESTIB", r"\bhead turns\b|\bgaze\b|\bvor\b|\bvisual conflict", "Vestibular"),
    ("JR-PELVICFLOOR", r"\bpelvic floor", "Pelvic floor"),
)

# Words whose region the bank fixes the same way in most rows. The share is
# measured on the bank in build_el_tags.py; a word is used only when one region
# set covers at least 75% of at least 5 bank rows.
REGION_BANK_WORDS: tuple[tuple[str, str], ...] = (
    ("squat", r"\bsquat"),
    ("sit-to-stand", r"sit-to-stand|chair rise"),
    ("stair", r"\bstair"),
    ("jump", r"\bjump"),
    ("reach", r"\breach"),
    ("transfer", r"\btransfer"),
    ("throw", r"\bthrow|\btoss\b"),
    ("crawl", r"\bcrawl|\banimal walk"),
    ("walk", r"\bwalk"),
    ("step", r"\bstep"),
    ("march", r"\bmarch"),
    ("turn", r"\bturn"),
    ("cycl", r"\bcycl|\bergomet"),
)


def title_regions(title: str) -> tuple[list[tuple[str, str]], bool]:
    """[(value, rule)], conflict flag."""
    t = title.lower()
    hits: list[tuple[str, str]] = []
    for rule, pattern, value in REGION_WORDS:
        if re.search(pattern, t):
            hits.append((value, rule))
    values = {v for v, _ in hits}
    # Breathing with arm elevation and similar: Chest wins over the limb that moves with it.
    if "Chest" in values and len(values) > 1:
        hits = [h for h in hits if h[0] == "Chest"]
        values = {"Chest"}
    if "Vestibular" in values and len(values) > 1:
        hits = [h for h in hits if h[0] == "Vestibular"]
        values = {"Vestibular"}
    if "Pelvic floor" in values and len(values) > 1:
        hits = [h for h in hits if h[0] == "Pelvic floor"]
        values = {"Pelvic floor"}
    # Ankle and foot together is one area (the current mapping links "Ankle & Foot" to both).
    if len(values) > 1 and values != {"Ankle", "Foot"}:
        return hits, True
    return hits, False


# ---------------------------------------------------------------------------
# Position: first sentence of the description, then words in the title.
# ---------------------------------------------------------------------------


def description_position(description: str) -> tuple[str | None, str]:
    s = re.split(r"(?<=[.!?])\s", description.strip(), maxsplit=1)[0].lower()
    if re.match(r"^(lie|lying)\b", s):
        if re.search(r"on your back|face up", s):
            return "Supine", "POS-D-LIE-BACK"
        if re.search(r"face down|on your (stomach|front)", s):
            return "Prone", "POS-D-LIE-FRONT"
        if re.search(r"on your side|on the side|on one side", s):
            return "Side-lying", "POS-D-LIE-SIDE"
        return None, ""
    if re.match(r"^(sit|sitting)\b", s):
        if re.search(r"\bor stand", s):
            return None, ""
        if re.search(r"on the floor|long sitting|cross-legged", s):
            return "Floor sitting", "POS-D-SIT-FLOOR"
        if "wheelchair" in s:
            return "In wheelchair", "POS-D-SIT-WHEELCHAIR"
        return "Sitting", "POS-D-SIT"
    if re.match(r"^(stand|standing)\b", s):
        if re.search(r"\bor sit", s):
            return None, ""
        if re.search(r"\bon a (low )?step\b|bottom of|top of|at the bottom|at the top", s):
            return "Step or stairs", "POS-D-STAND-STEP"
        return "Standing", "POS-D-STAND"
    if re.match(r"^(walk|run|jog)\b", s):
        return "Walking", "POS-D-WALK"
    if re.match(r"^(start )?on (your )?hands and knees|^(start )?on all fours", s):
        return "Four-point kneeling", "POS-D-HANDS-KNEES"
    if re.match(r"^(kneel|half-kneel)", s):
        return "Kneeling", "POS-D-KNEEL"
    return None, ""


TITLE_POSITION: tuple[tuple[str, str, str], ...] = (
    ("POS-T-SEATED", r"\(seated\)|\bseated\b|\bin sitting\b|\bsitting\b", "Sitting"),
    ("POS-T-STANDING", r"\bstanding\b|\bin standing\b", "Standing"),
    ("POS-T-SUPINE", r"\bsupine\b", "Supine"),
    ("POS-T-PRONE", r"\bprone\b", "Prone"),
    ("POS-T-SIDELYING", r"\bside-?lying\b", "Side-lying"),
    ("POS-T-QUADRUPED", r"\bquadruped\b", "Four-point kneeling"),
    ("POS-T-KNEELING", r"\bhalf-kneeling\b|\bkneeling\b", "Kneeling"),
)


# A description value that is a narrower form of the title value is not a conflict.
POSITION_NARROWER: dict[str, str] = {"Floor sitting": "Sitting", "In wheelchair": "Sitting", "Step or stairs": "Standing"}


def title_position(title: str) -> tuple[set[str], list[str]]:
    t = title.lower()
    values, rules = set(), []
    for rule, pattern, value in TITLE_POSITION:
        if re.search(pattern, t):
            values.add(value)
            rules.append(rule)
    return values, rules


# ---------------------------------------------------------------------------
# Movement: words in the title, and the bank's own movement for exercises the
# bank also has (squat = extension, row = extension + retraction, ...).
# ---------------------------------------------------------------------------

MOVEMENT_WORDS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("MOV-T-HORIZ-ABD", r"horizontal abduction", ("Horizontal abduction",)),
    ("MOV-T-ER", r"external rotation", ("External rotation",)),
    ("MOV-T-IR", r"internal rotation", ("Internal rotation",)),
    ("MOV-T-ROT", r"(?<!external )(?<!internal )\brotation\b", ("Rotation",)),
    ("MOV-T-SIDEBEND", r"side-?bend|lateral flexion", ("Lateral flexion",)),
    ("MOV-T-DF", r"dorsiflexion", ("Dorsiflexion",)),
    ("MOV-T-PF", r"plantarflexion", ("Plantarflexion",)),
    ("MOV-T-FLEX", r"(?<!dorsi)(?<!plantar)(?<!lateral )\bflexion\b", ("Flexion",)),
    ("MOV-T-EXT", r"\bextension\b", ("Extension",)),
    ("MOV-T-ABD", r"(?<!horizontal )\babduction\b", ("Abduction",)),
    ("MOV-T-ADD", r"\badduction\b", ("Adduction",)),
    ("MOV-T-INV", r"\binversion\b", ("Inversion",)),
    ("MOV-T-EV", r"\beversion\b", ("Eversion",)),
    ("MOV-T-PRON", r"\bpronation\b", ("Pronation",)),
    ("MOV-T-SUP", r"\bsupination\b", ("Supination",)),
    ("MOV-T-RAD", r"radial deviation", ("Radial deviation",)),
    ("MOV-T-ULN", r"ulnar deviation", ("Ulnar deviation",)),
    ("MOV-T-OPP", r"\bopposition\b", ("Opposition",)),
    ("MOV-T-PROT", r"\bprotraction\b|\bprotrusion\b", ("Protraction",)),
    ("MOV-T-RETR", r"\bretraction\b|\bretrusion\b", ("Retraction",)),
    ("MOV-T-SCAP", r"\bscaption\b", ("Scaption",)),
    ("MOV-T-DEP", r"\bdepression\b|\bjaw opening\b|\bopening\b.*\bjaw\b", ("Depression",)),
    ("MOV-T-JAWCLOSE", r"\bjaw closing\b|\bclosing\b.*\bjaw\b", ("Elevation",)),
    ("MOV-T-LATDEV", r"lateral (jaw )?deviation|lateral glide", ("Lateral deviation",)),
    # Named exercises, movement as the bank records it for the same exercise.
    ("MOV-B-SQUAT", r"\bsquat|\blunge|deadlift|\bbridge\b|hip thrust|leg press|step-up|sit-to-stand|chair rise", ("Extension",)),
    ("MOV-B-PRESS", r"chest press|push-up(?! plus)", ("Horizontal adduction",)),
    ("MOV-B-ROW", r"\brow\b", ("Extension", "Retraction")),
    ("MOV-B-FACEPULL", r"face pull", ("External rotation", "Retraction")),
    ("MOV-B-SHPRESS", r"shoulder press", ("Elevation",)),
    ("MOV-B-SHRUG", r"\bshrug", ("Elevation",)),
    ("MOV-B-HEELRAISE", r"heel raise|calf raise|soleus raise", ("Plantarflexion",)),
    ("MOV-B-CURL", r"biceps curl|hammer curl|reverse curl\b|(?<!reverse )wrist curl|hamstring curl|curl-up", ("Flexion",)),
    ("MOV-B-REVWRIST", r"reverse wrist curl", ("Extension",)),
    ("MOV-B-TRICEPS", r"triceps", ("Extension",)),
    ("MOV-B-SERRATUS", r"serratus punch|push-up plus|scapular protraction", ("Protraction",)),
    ("MOV-B-PRONEY", r"prone y\b", ("Flexion", "Abduction")),
    ("MOV-B-PULLAPART", r"pull-apart", ("Horizontal abduction",)),
    ("MOV-B-SLR", r"straight leg raise", ("Flexion",)),
    ("MOV-B-CLAM", r"(?<!reverse )clamshell", ("External rotation",)),
    ("MOV-B-REVCLAM", r"reverse clamshell", ("Internal rotation",)),
    ("MOV-B-QUADSET", r"quad set|arc quad|terminal knee extension|leg extension", ("Extension",)),
    ("MOV-B-LATRAISE", r"lateral raise", ("Abduction",)),
    ("MOV-B-FRONTRAISE", r"front raise", ("Flexion",)),
    ("MOV-B-ANKLEPUMP", r"ankle pumps?", ("Dorsiflexion", "Plantarflexion")),
)


def title_movements(title: str) -> list[tuple[str, str]]:
    t = title.lower()
    out: list[tuple[str, str]] = []
    for rule, pattern, values in MOVEMENT_WORDS:
        if re.search(pattern, t):
            for v in values:
                out.append((v, rule))
    # "Reverse wrist curl" matched the curl rule too: extension only.
    if any(r == "MOV-B-REVWRIST" for _, r in out):
        out = [(v, r) for v, r in out if r != "MOV-B-CURL"]
    return out


# ---------------------------------------------------------------------------
# Equipment: words in title + description. "No equipment" only when no
# equipment word and no unclear object word is found.
# ---------------------------------------------------------------------------

EQUIPMENT_WORDS: tuple[tuple[str, str, str], ...] = (
    ("EQ-RUBBERBAND", r"rubber[- ]band", "Household items"),
    ("EQ-BAND", r"(?<!rubber )(?<!rubber-)\bband\b|\bbands\b|theraband|\bbanded\b", "Resistance band"),
    ("EQ-DUMBBELL", r"dumbbell", "Dumbbell"),
    ("EQ-KETTLEBELL", r"kettlebell", "Kettlebell"),
    ("EQ-BARBELL", r"barbell|landmine", "Barbell"),
    ("EQ-CABLE", r"\bcable\b|\bpulley\b", "Pulley"),
    ("EQ-PUTTY", r"\bputty\b", "Therapy putty"),
    ("EQ-FOAMROLLER", r"foam roller", "Foam roller"),
    ("EQ-STRAP", r"\bstrap\b|\bbelt\b", "Strap"),
    ("EQ-TOWEL", r"\btowel\b", "Towel"),
    ("EQ-STICK", r"\bstick\b|\bdowel\b|\bwand\b", "Stick"),
    ("EQ-MEDBALL", r"medicine ball", "Medicine ball"),
    ("EQ-GYMBALL", r"gym ball|exercise ball|stability ball|swiss ball", "Gym ball"),
    ("EQ-SMALLBALL", r"(?<!medicine )(?<!gym )(?<!exercise )(?<!stability )\bball\b", "Small ball"),
    ("EQ-PILLOW", r"\bpillow|\bcushion", "Pillow or cushion"),
    ("EQ-TREADMILL", r"treadmill", "Treadmill"),
    ("EQ-CYCLE", r"\bcycling\b|\bbike\b|ergometr|ergometer", "Cycle ergometer"),
    ("EQ-CHAIR", r"(hold|holding|behind|beside|back of|hands on|using|facing) (a |the |your )?(sturdy |firm |high-backed )?(chair|stool)|chair-supported|chair for support|sit-to-stand|chair rise|stand-to-sit", "Chair"),
    ("EQ-BENCH", r"\bbench\b", "Bench"),
    ("EQ-TABLE", r"\btable\b", "Table"),
    ("EQ-BED", r"\bbed\b", "Bed"),
    ("EQ-WALL", r"\bwall\b", "Wall"),
    ("EQ-STEP", r"\b(a|the|onto|on|off|of|low|small|bottom|first|aerobic) step\b(?! (length|initiation|forward|back|sideways|to|with|and|away))|step-ups?\b|step-downs?\b|\blow-step\b|\bstep down\b|\bstairs?\b|\bstep box\b", "Step"),
    ("EQ-BOX", r"\bbox\b", "Box"),
    ("EQ-HOUSEHOLD", r"\bcup\b|\bbottle\b|(?<!open )\bbook\b|\bshelf\b|light object|\bobject\b|\bhammer\b|\btin\b|\bcan of\b", "Household items"),
    ("EQ-WOBBLE", r"wobble board", "Wobble board"),
    ("EQ-FOAMPAD", r"foam pad|\bcushion surface", "Foam pad"),
    ("EQ-CONES", r"\bcones?\b", "Cones"),
    ("EQ-LADDER", r"agility ladder|\bladder\b", "Agility ladder"),
    ("EQ-CARD", r"\bcard\b|business card", "Target card"),
    ("EQ-MIRRORBOX", r"mirror therapy|mirror box", "Mirror box"),
    ("EQ-BREATHDEVICE", r"inspiratory muscle training|expiratory muscle training|\btrainer\b|spirometer", "Breathing device"),
    ("EQ-CRUTCH", r"crutch", "Crutches"),
    ("EQ-CANE", r"\bcane\b|walking stick", "Walking stick"),
    ("EQ-FRAME", r"walking frame|\bwalker\b|rollator", "Walking frame"),
    ("EQ-RAIL", r"grab rail", "Grab rail"),
)

# Words that name an object we cannot map: no equipment tag is written, and
# "No equipment" is not written either.
EQUIPMENT_UNCLEAR = (
    r"\bweight\b|\bweights\b|\bloaded\b|\bload\b|\bslider|\blaser|\bmetronome|\bplate\b|\bobstacle|\bhurdle|"
    r"\btoy\b|\btoys\b|\btarget\b|\bpartner\b|\badult's\b|\brail\b|\bcorner\b|\bdoorway\b|\bdoor\b|\bmachine\b|"
    r"\bpad\b|\bmat\b|\bbar\b|\broll\b|\brolled\b|\bsplint\b|\bbrace\b|\bfloat\b|\bnoodle\b|\bpool\b|\bwater\b|"
    r"\bline\b|\btape\b|\bmarker|\bbeanbag|\bblock\b|\bsheet\b|\bstraw\b|\bdevice\b|\bpen\b|\bpencil\b"
)


def equipment(title: str, description: str) -> tuple[list[tuple[str, str]], bool]:
    """[(value, rule)], unclear flag."""
    text = f"{title} . {description}".lower()
    out: list[tuple[str, str]] = []
    for rule, pattern, value in EQUIPMENT_WORDS:
        if re.search(pattern, text):
            out.append((value, rule))
    unclear = bool(re.search(EQUIPMENT_UNCLEAR, text))
    return out, unclear


# ---------------------------------------------------------------------------
# Specialty from the library folder (exercises.body_part) the exercise was
# filed under in the AV master list.
# ---------------------------------------------------------------------------

FOLDER_SPECIALTY: dict[str, str] = {
    "neuro": "Neurology",
    "sports": "Sports",
    "paediatric": "Paediatrics",
    "older adult": "Geriatrics",
    "cardiopulmonary": "Cardiovascular & pulmonary",
    "respiratory": "Cardiovascular & pulmonary",
    "vestibular": "Vestibular",
    "post-op rehab": "Musculoskeletal & orthopaedic",
    "hand": "Hand therapy",
    "shoulder": "Musculoskeletal & orthopaedic",
    "hip": "Musculoskeletal & orthopaedic",
    "knee": "Musculoskeletal & orthopaedic",
    "lower back": "Musculoskeletal & orthopaedic",
    "neck": "Musculoskeletal & orthopaedic",
    "elbow": "Musculoskeletal & orthopaedic",
    "ankle & foot": "Musculoskeletal & orthopaedic",
    "jaw": "Musculoskeletal & orthopaedic",
    "thoracic": "Musculoskeletal & orthopaedic",
    "upper back": "Musculoskeletal & orthopaedic",
    "legs": "Musculoskeletal & orthopaedic",
    "mobility & flexibility": "Musculoskeletal & orthopaedic",
}
# Pelvis folder: pelvic floor exercises -> Pelvic health; the rest stays untagged.
PELVIC_FLOOR = r"pelvic floor|down-training"

# Age group has no values (decision 10 Dec 2026), so no folder gives one.
FOLDER_AGE: dict[str, str] = {}

# ---------------------------------------------------------------------------
# Condition: only where the title names a method used for one condition.
# Every one of these goes through the clinical check (P4).
# ---------------------------------------------------------------------------

CONDITION_WORDS: tuple[tuple[str, str, str], ...] = (
    ("COND-PD-AMPLITUDE", r"large-amplitude", "Parkinson's disease"),
    ("COND-PD-CUES", r"external cues|with cues|cadence cue", "Parkinson's disease"),
    ("COND-STROKE-CIMT", r"constraint-induced", "Stroke"),
    ("COND-STROKE-MIRROR", r"mirror therapy", "Stroke"),
    ("COND-STROKE-AFFECTED", r"affected-side|symmetry cue", "Stroke"),
)

# ---------------------------------------------------------------------------
# Objective words in the title.
# ---------------------------------------------------------------------------

OBJECTIVE_WORDS: tuple[tuple[str, str, str], ...] = (
    ("OBJ-T-STRETCH", r"\bstretch\b", "Flexibility"),
    ("OBJ-T-ROM", r"active rom\b|\brom\b", "Range of motion"),
    ("OBJ-T-BALANCE", r"\bbalance\b|\bstance\b|weight shift", "Balance"),
    ("OBJ-T-BREATH", r"\bbreathing\b|\bbreath\b", "Breathing"),
    ("OBJ-T-VESTIB", r"\bgaze\b|\bvor\b|habituation", "Dizziness and gaze stability"),
    ("OBJ-T-PFLOOR", r"pelvic floor (contraction|quick contractions|endurance holds)", "Continence"),
    ("OBJ-T-ISOMETRIC", r"\bisometric\b", "Strength"),
)

# ---------------------------------------------------------------------------
# Difficulty of a non-bank exercise from the bank's own copy of the same drill
# (same exercise, other name). Used only when every listed bank row has the
# same difficulty.
# ---------------------------------------------------------------------------

DIFFICULTY_TWINS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("DIFF-TWIN-SQUATJUMP", r"^squat jump", ("STR-WBD-00766-v1",)),
    ("DIFF-TWIN-BOXJUMP", r"^box jump", ("STR-WBD-00767-v1",)),
    ("DIFF-TWIN-BROADJUMP", r"^broad jump", ("STR-WBD-00768-v1",)),
    ("DIFF-TWIN-LATBOUND", r"^lateral bound", ("STR-WBD-00769-v1",)),
    ("DIFF-TWIN-DEPTHJUMP", r"^depth jump", ("STR-WBD-00773-v1",)),
    ("DIFF-TWIN-SLLATHOP", r"^single-leg lateral hop", ("STR-KNE-00771-v1",)),
    ("DIFF-TWIN-POGO", r"^double-leg pogo", ("STR-ANK-00776-v1",)),
)
