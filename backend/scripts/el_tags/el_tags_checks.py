"""Results of the clinical check (P4) read by build_el_tags.py.

Only exercises or rules that met a doubt trigger are here. Each entry keeps
the outcome, a one-line note in our own words and the sources read (URLs
only, no copied text). Sources: clinical guidelines, professional bodies,
peer-reviewed papers, university or hospital leaflets.
"""

from __future__ import annotations

_POWER = (
    "https://pmc.ncbi.nlm.nih.gov/articles/PMC7589697",
    "https://ora.ox.ac.uk/objects/uuid:11b8cc99-d9fc-4ef7-84db-51dc025a5694",
    "https://pubmed.ncbi.nlm.nih.gov/37328359/",
)
_WATER = (
    "https://pmc.ncbi.nlm.nih.gov/articles/PMC6371164",
    "https://pmc.ncbi.nlm.nih.gov/articles/PMC11102618/",
)
_VOR = (
    "https://pmc.ncbi.nlm.nih.gov/articles/PMC2952034/",
    "https://pmc.ncbi.nlm.nih.gov/articles/PMC4968039/",
)

# bank Exercise ID -> (difficulty to write, note, sources). An entry whose
# difficulty equals the bucket of the bank level confirms the bank value.
DIFFICULTY: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "STR-KNE-00802-v1": (
        "Beginner",
        "Fast movement against a light load is a recognised, safe way to train power in older and frail adults; level 2 fits.",
        _POWER,
    ),
    "STR-SHO-00804-v1": (
        "Beginner",
        "Same pattern as fast sit-to-stand: low-load, fast concentric work suits older adults early on; level 2 fits.",
        _POWER,
    ),
    "BAL-WBD-01575-v1": (
        "Beginner",
        "Water slows movement and lowers the fear and risk of falling, so single-leg stance in the pool is an early balance task; level 2 fits.",
        _WATER,
    ),
    "BAL-FAC-01041-v1": (
        "Advanced",
        "Gaze exercises progress from sitting to standing to walking, and head-turn practice while walking comes late in the programme; level 4 fits.",
        _VOR,
    ),
    "BAL-FAC-01045-v1": (
        "Intermediate",
        "VOR x2 is brought in after x1 but done sitting first; level 3 fits. The bank's link that calls it the harder step after VOR x1 walking is the part in doubt.",
        _VOR,
    ),
}

# Bank level kept, question left for a clinician: bank Exercise ID -> (question, sources read).
DIFFICULTY_FOR_CLINICIAN: dict[str, tuple[str, tuple[str, ...]]] = {
    "STR-LUM-00561-v1": (
        "Core ladder: the bank puts Front plank against a wall (level 1) after Dead bug (level 3). "
        "Should the wall plank come earlier in the ladder, or is its level too low?",
        (
            "https://www.uwinnipeg.ca/athletic-therapy-centre/docs/basic-core-exercises.pdf",
            "https://www.sussex.ac.uk/sport/documents/dead-bug.pdf",
        ),
    ),
    "STR-SHO-00422-v1": (
        "Shoulder external rotation ladder: Side-lying external rotation with a dumbbell (level 2) is listed as the harder step "
        "after Standing external rotation with a band and towel roll (level 3). Rehab protocols bring both in during the same phase. "
        "Which comes first, and should both have the same level?",
        (
            "https://www.massgeneral.org/assets/mgh/pdf/orthopaedics/sports-medicine/physical-therapy/rehabilitation-protocol-for-bankart-repair.pdf",
            "https://sport-med.ucalgary.ca/sites/default/files/FINAL - Post-op Shoulder Rehabilitation Protocol.pdf",
        ),
    ),
    "BAL-FAC-01045-v1": (
        "Gaze stabilisation ladder: VOR x2 sitting (level 3) is listed as the harder step after VOR x1 walking (level 4). "
        "Sources support the levels; should the ladder run VOR x1 sitting, standing, walking, then VOR x2?",
        _VOR,
    ),
}

# Non-bank condition rules (el_rules.CONDITION_WORDS): rule id -> (keep, note, sources).
CONDITION_RULES: dict[str, tuple[bool, str, tuple[str, ...]]] = {
    "COND-PD-AMPLITUDE": (
        True,
        "Large-amplitude movement training (the LSVT BIG approach) is a Parkinson's-specific method with trial evidence.",
        ("https://pubmed.ncbi.nlm.nih.gov/28980476/", "https://pmc.ncbi.nlm.nih.gov/articles/PMC7897809"),
    ),
    "COND-PD-CUES": (
        True,
        "External cueing for gait and turning is a core recommendation in Parkinson's physiotherapy guidance.",
        ("https://pmc.ncbi.nlm.nih.gov/articles/PMC9046970", "https://pubmed.ncbi.nlm.nih.gov/17133526/"),
    ),
    "COND-STROKE-CIMT": (
        True,
        "Constraint-induced movement therapy is recommended for arm recovery after stroke in national guidance.",
        (
            "https://www.strokebestpractices.ca/recommendations/stroke-rehabilitation-delivery/1-initial-stroke-rehabilitation-screening-and-assessment",
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC6469541",
        ),
    ),
    "COND-STROKE-MIRROR": (
        True,
        "Mirror therapy is listed as an option for arm weakness after stroke (it is also used for some pain conditions).",
        (
            "https://www.strokebestpractices.ca/recommendations/stroke-rehabilitation-delivery/1-initial-stroke-rehabilitation-screening-and-assessment",
            "https://australian.physio/node/1038",
        ),
    ),
    "COND-STROKE-AFFECTED": (
        True,
        "Training weight through the affected leg and even weight-bearing in sit-to-stand are stroke rehabilitation goals.",
        ("https://cochranelibrary.com/cdsr/doi/10.1002/14651858.CD007232.pub4", "https://pmc.ncbi.nlm.nih.gov/articles/PMC3976795"),
    ),
}

# Searches run for the check above (for the sign-off document).
SEARCHES = 9
PAGES_READ = 0  # search result abstracts were enough; no page was opened in full
