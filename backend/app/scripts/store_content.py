"""First content of the marketplace, as Python data (*.json and *.yaml are git-ignored).

Copied from frontend/av-marketplace/data/store.ts. Used by load_store_content.py.
Field names are the column names, except "category" and "brand" of a product (slugs).
"""

from __future__ import annotations

from typing import Any

TOOLS: list[dict[str, Any]] = [
    {
        "slug": "posture",
        "product_key": "posture-tool",
        "name": "Posture Analysis",
        "tool_group": "clinical",
        "verb": "Assess",
        "summary": "Turn a quick look into a measurement your patient can see.",
        "outcomes": [
            {"title": "See it", "text": "Posture recorded the same way at every visit."},
            {"title": "Show it", "text": "A clear report your patient understands."},
            {"title": "Track it", "text": "Compare today with the first visit."},
        ],
        "image_path": "/store/posture.webp",
        "is_dark": False,
        "state": "live",
        "sort_order": 10,
    },
    {
        "slug": "exercise-library",
        "product_key": "exercise-library",
        "name": "Exercise Library",
        "tool_group": "clinical",
        "verb": "Treat",
        "summary": "Send every patient home with a plan they can follow.",
        "outcomes": [
            {"title": "Build", "text": "A home plan in a few minutes."},
            {"title": "Send", "text": "The patient gets it on their phone."},
            {"title": "Adjust", "text": "Change the plan as they recover."},
        ],
        "image_path": "/store/exercise.webp",
        "is_dark": True,
        "state": "live",
        "sort_order": 20,
    },
    {
        "slug": "psychosocial-screening",
        "product_key": "psycho-social-screening",
        "name": "Psychosocial Screening",
        "tool_group": "clinical",
        "verb": "Understand",
        "summary": "Notice the worry or low mood that slows recovery.",
        "outcomes": [
            {"title": "Ask", "text": "Patients answer on their own phone, in their language."},
            {"title": "Notice", "text": "Know who needs a conversation today."},
            {"title": "Follow", "text": "See how things change over the visits."},
        ],
        "image_path": "/store/screening.webp",
        "is_dark": False,
        "state": "live",
        "sort_order": 30,
    },
    {
        "slug": "clinical-decision-support",
        "product_key": None,
        "name": "Clinical Decision Support",
        "tool_group": "clinical",
        "verb": "Decide",
        "summary": "Your findings, read together. You make the call.",
        "outcomes": [
            {"title": "Together", "text": "Findings from your tools in one place."},
            {"title": "Clear", "text": "See the reason behind each suggestion."},
            {"title": "Yours", "text": "The physiotherapist always decides."},
        ],
        "image_path": "/store/cdss.webp",
        "is_dark": True,
        "state": "coming_soon",
        "sort_order": 40,
    },
    {
        "slug": "digital-prescription",
        "product_key": None,
        "name": "Digital Prescription",
        "tool_group": "clinical",
        "verb": "Prescribe",
        "summary": "One clear prescription from the first visit to the last.",
        "outcomes": [
            {"title": "Write", "text": "Assessment, treatment and follow-up in one place."},
            {"title": "Share", "text": "The patient leaves with something they can read."},
            {"title": "Continue", "text": "The next visit starts where this one ended."},
        ],
        "image_path": "/store/rx.webp",
        "is_dark": True,
        "state": "coming_soon",
        "sort_order": 50,
    },
    {
        "slug": "crm",
        "product_key": "crm",
        "name": "CRM",
        "tool_group": "management",
        "verb": "Manage",
        "summary": "Patients, appointments and payments, all in order.",
        "outcomes": [
            {"title": "The diary", "text": "Everyone knows who is coming in."},
            {"title": "The money", "text": "Billed, paid and pending at a glance."},
            {"title": "The team", "text": "Each person sees only what they need."},
        ],
        "image_path": "/store/crmw.webp",
        "is_dark": False,
        "state": "live",
        "sort_order": 60,
    },
]

# No address yet: the website shows these without a link until one is added.
WEBSITES: list[dict[str, Any]] = [
    {
        "kind": "website",
        "title": "Aarogya Virohan",
        "text": "Our main website.",
        "url": None,
        "is_active": True,
        "sort_order": 10,
    },
    {
        "kind": "website",
        "title": "Evidence Sphere",
        "text": "Another website from our team.",
        "url": None,
        "is_active": True,
        "sort_order": 20,
    },
]

# --- samples, only loaded with --with-samples ---

SAMPLE_CATEGORIES: list[dict[str, Any]] = [
    {"slug": "beds", "name": "Beds", "sort_order": 10},
    {"slug": "machines", "name": "Machines", "sort_order": 20},
    {"slug": "vr", "name": "VR", "sort_order": 30},
    {"slug": "exercise", "name": "Exercise", "sort_order": 40},
    {"slug": "walking", "name": "Walking", "sort_order": 50},
]

# The website groups brands by origin. "ZZ" is the ISO code for "no country", so the
# second group counts as international.
SAMPLE_BRANDS: list[dict[str, Any]] = [
    {"slug": "indian-brands", "name": "Indian brands", "country_code": "IN", "sort_order": 10},
    {"slug": "international-brands", "name": "International brands", "country_code": "ZZ", "sort_order": 20},
]

SAMPLE_PRODUCTS: list[dict[str, Any]] = [
    {
        "slug": "powered-treatment-bed",
        "name": "Powered treatment bed",
        "category": "beds",
        "brand": "indian-brands",
        "images": [{"path": "/store/bed.webp", "alt": "Powered treatment bed"}],
        "sort_order": 10,
    },
    {
        "slug": "ultrasound-therapy-unit",
        "name": "Ultrasound therapy unit",
        "category": "machines",
        "brand": "international-brands",
        "images": [{"path": "/store/ultra.webp", "alt": "Ultrasound therapy unit"}],
        "sort_order": 20,
    },
    {
        "slug": "vr-rehab-headset",
        "name": "VR rehab headset",
        "category": "vr",
        "brand": "international-brands",
        "images": [{"path": "/store/vr.webp", "alt": "VR rehab headset"}],
        "sort_order": 30,
    },
    {
        "slug": "resistance-bands",
        "name": "Resistance bands",
        "category": "exercise",
        "brand": "international-brands",
        "images": [{"path": "/store/bands.webp", "alt": "Resistance bands"}],
        "sort_order": 40,
    },
    {
        "slug": "exercise-ball-and-ring",
        "name": "Exercise ball and ring",
        "category": "exercise",
        "brand": "indian-brands",
        "images": [{"path": "/store/eball.webp", "alt": "Exercise ball and ring"}],
        "sort_order": 50,
    },
    {
        "slug": "parallel-bars",
        "name": "Parallel bars",
        "category": "walking",
        "brand": "indian-brands",
        "images": [{"path": "/store/bars.webp", "alt": "Parallel bars"}],
        "sort_order": 60,
    },
    {
        "slug": "foam-roller-set",
        "name": "Foam roller set",
        "category": "exercise",
        "brand": "international-brands",
        "images": [{"path": "/store/roller.webp", "alt": "Foam roller set"}],
        "sort_order": 70,
    },
    {
        "slug": "dumbbell-pair",
        "name": "Dumbbell pair",
        "category": "exercise",
        "brand": "indian-brands",
        "images": [{"path": "/store/dumb.webp", "alt": "Dumbbell pair"}],
        "sort_order": 80,
    },
]

# Newest first.
SAMPLE_POSTS: list[dict[str, Any]] = [
    {
        "kind": "article",
        "slug": "knee-pain-on-stairs",
        "title": "Knee pain on stairs: what to check first",
        "summary": "Stairs load the knee more than level walking. A few simple checks tell you where to begin.",
        "topic": "Clinical",
        "reader": "For physiotherapists",
        "cover_image_path": "/store/knee.webp",
        "cover_alt": "",
        "blocks": [
            {
                "type": "text",
                "text": "Many people first notice knee trouble on the stairs. The knee bends further and carries more load there than on flat ground, so a small problem shows up early.",
            },
            {"type": "heading", "text": "Start with the story"},
            {
                "type": "list",
                "items": [
                    "Is it worse going up or coming down?",
                    "Is the pain at the front, the side or deep inside?",
                    "Did it begin after a fall, a twist or more activity than usual?",
                ],
            },
            {"type": "heading", "text": "Watch before you test"},
            {
                "type": "text",
                "text": "Ask the patient to step down from a low step. Look at the hip, the knee and the foot together. Note what changes when you guide the movement.",
            },
            {
                "type": "note",
                "title": "Refer first",
                "text": "A hot, swollen knee, a locked knee, fever, or being unable to put weight on the leg after an injury needs medical review before exercise.",
            },
            {"type": "heading", "text": "Choose one starting point"},
            {
                "type": "text",
                "text": "Pick the movement that matters most to the patient and measure it. Repeat the same check at the next visit, so you both see the change.",
            },
        ],
        "questions": [
            {
                "question": "Should the patient stop using stairs?",
                "answer": "Not always. Fewer trips, a handrail and a slower pace are often enough while strength improves.",
            },
            {
                "question": "When should I check again?",
                "answer": "Repeat the same step test at each visit, so the results can be compared.",
            },
        ],
    },
    {
        "kind": "article",
        "slug": "home-exercise-patients-do",
        "title": "Home exercise your patient will actually do",
        "summary": "A short plan that gets done beats a long one that stays on paper.",
        "topic": "Clinical",
        "reader": "For physiotherapists",
        "cover_image_path": "/store/exercise.webp",
        "cover_alt": "",
        "blocks": [
            {
                "type": "text",
                "text": "Most patients leave the clinic meaning to exercise. Then the day gets busy. The plan has to fit the day they really have.",
            },
            {"type": "heading", "text": "Keep it short"},
            {
                "type": "text",
                "text": "Begin with two or three exercises. Add more only when these are easy to remember and do.",
            },
            {"type": "heading", "text": "Tie it to a habit"},
            {
                "type": "list",
                "items": [
                    "After brushing in the morning",
                    "While the tea is on the stove",
                    "Before the evening news",
                ],
            },
            {
                "type": "note",
                "title": "Ask this before they leave",
                "text": "“Show me how you will do it at home.” You will see at once what needs explaining again.",
            },
        ],
        "questions": [
            {
                "question": "What if the patient missed a week?",
                "answer": "Ask what got in the way, then make the plan smaller. Starting again matters more than catching up.",
            }
        ],
    },
    {
        "kind": "article",
        "slug": "choosing-a-treatment-bed",
        "title": "Choosing a treatment bed for a small clinic",
        "summary": "Measure the room first. Then think about your back, and the patient who finds it hard to climb.",
        "topic": "Clinic management",
        "reader": "For clinic owners",
        "cover_image_path": "/store/bed.webp",
        "cover_alt": "",
        "blocks": [
            {
                "type": "text",
                "text": "A treatment bed stays with a clinic for years. The right one depends on the room, the patients and the people who work beside it all day.",
            },
            {"type": "heading", "text": "Check these before you compare models"},
            {
                "type": "list",
                "items": [
                    "Space to walk on both sides",
                    "The lowest height, for patients who cannot climb",
                    "The weight it is rated to carry",
                    "Who repairs it, and how soon",
                ],
            },
            {"type": "heading", "text": "Fixed or powered"},
            {
                "type": "text",
                "text": "A fixed bed costs less and has little to repair. A powered bed changes height at the press of a button, which helps both the patient and the therapist.",
            },
        ],
        "questions": [
            {
                "question": "How much space do I need around the bed?",
                "answer": "Enough for you to work from both sides and for a wheelchair to come alongside.",
            }
        ],
    },
    {
        "kind": "newsletter",
        "slug": "newsletter-first-issue",
        "title": "What is new at Aarogya Virohan",
        "summary": "New tools, new equipment and one idea to try in your clinic this month.",
        "topic": "Newsletter",
        "reader": "First issue",
        "cover_image_path": "/store/journal.webp",
        "cover_alt": "",
        "blocks": [
            {
                "type": "text",
                "text": "Welcome to the first issue. Once a month we share what we built, what we learned and one small thing to try.",
            },
            {"type": "heading", "text": "In development"},
            {
                "type": "text",
                "text": "Digital Prescription and Clinical Decision Support are being built now. We will write here when they are ready for clinics.",
            },
            {"type": "heading", "text": "Try this month"},
            {
                "type": "text",
                "text": "Pick one movement for each new patient and measure it at every visit. Show them the first and the latest result side by side.",
            },
        ],
        "questions": [],
    },
]
