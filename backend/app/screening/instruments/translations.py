"""Official translations of the screening questionnaires.

Only official texts go here, never our own. PHQ-9 and GAD-7 translations
come from the publisher's files (https://www.phqscreeners.com) and are keyed
by instrument id + instrument version + language code. Hindi (hi) is filled
in for PHQ-9 and GAD-7 (end of this file). Every other language has no entry
and its patients read the English form.

Adding one: copy the official wording into an ``InstrumentTranslation`` and
register it in ``TRANSLATIONS``. A translation is used only if it is complete
(instructions, every item, every response option, the difficulty question and
its options). A part-filled one is ignored, so a questionnaire never mixes two
languages.

Scoring never reads this file. It works from item ids and numeric values,
which are the same in every language.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from app.i18n import offered_codes

from app.screening.types import Instrument, Item, ResponseOption


@dataclass(frozen=True)
class InstrumentTranslation:
    instructions: str
    # item id -> text
    items: dict[str, str]
    # value -> label, for the instrument's shared response options
    options: dict[int, str]
    # item id -> (value -> label), for items that carry their own options
    item_options: dict[str, dict[int, str]] = field(default_factory=dict)
    # The publisher's own licence line in that language, if it has one.
    licence_note: str | None = None


# (instrument_id, instrument_version, language code) -> official translation.
TRANSLATIONS: dict[tuple[str, str, str], InstrumentTranslation] = {}


def _labels_complete(options: tuple[ResponseOption, ...], labels: dict[int, str]) -> bool:
    return all(labels.get(o.value, "").strip() for o in options)


def is_complete(instrument: Instrument, tr: InstrumentTranslation) -> bool:
    if not tr.instructions.strip():
        return False
    if not _labels_complete(instrument.options, tr.options):
        return False
    for item in instrument.items:
        if not tr.items.get(item.id, "").strip():
            return False
        if item.options is not None and not _labels_complete(item.options, tr.item_options.get(item.id, {})):
            return False
    return True


def localized(instrument: Instrument, lang: str | None) -> tuple[Instrument, str]:
    """(instrument to show, language of its text).

    Returns the English instrument itself when there is no complete official
    translation in ``lang``. Ids, values, scales and bands are untouched.
    """
    code = (lang or "en").lower()
    if code == "en" or code not in offered_codes():
        return instrument, "en"
    tr = TRANSLATIONS.get((instrument.id, instrument.version, code))
    if tr is None or not is_complete(instrument, tr):
        return instrument, "en"
    items = tuple(
        replace(
            item,
            text=tr.items[item.id],
            options=(
                tuple(ResponseOption(o.value, tr.item_options[item.id][o.value]) for o in item.options)
                if item.options is not None
                else None
            ),
        )
        for item in instrument.items
    )
    return (
        replace(
            instrument,
            instructions=tr.instructions,
            options=tuple(ResponseOption(o.value, tr.options[o.value]) for o in instrument.options),
            items=items,
            licence_note=tr.licence_note if tr.licence_note and tr.licence_note.strip() else instrument.licence_note,
        ),
        code,
    )


# ---------------------------------------------------------------------------
# Hindi (hi): PHQ-9 and GAD-7, official "Hindi for India" texts from
# https://www.phqscreeners.com, read on 18 Dec 2026 (the instruments' own
# version). Copied word for word, stored in Unicode NFC.
#
# Two notes, both recorded in docs/screening/Decisions.md (S-D-042):
# - gad7_4: one typo of the published file is corrected ("मे" -> "में").
# - The official Hindi GAD-7 has no difficulty question. gad7_difficulty uses
#   the official Hindi PHQ-9 difficulty question and its options, which ask the
#   same thing as the English GAD-7 one.
# ---------------------------------------------------------------------------
_HI_LICENCE = (
    "Drs. Robert L. Spitzer, Janet B.W. Williams, Kurt Kroenke और सहयोगियों "
    "द्वारा Pfizer Inc से शैक्षणिक अनुदान की मदद से विकसित। अनुवादन, "
    "प्रतिलिपी तैयार करने, प्रकाशित करने और वितरण के लिये अनुमति की "
    "आवश्यकता नहीं है।"
)

_HI_DIFFICULTY = (
    "अगर आपने किन्हीं समस्याओं पर निशान लगाया है, तो बतायें कि इन समस्याओं "
    "ने आपके लिए काम करना, घर पर चीज़ों की देखभाल करना, या दूसरे लोगों के "
    "साथ मेल-जोल रखना कितना मुश्किल किया है?"
)

_HI_DIFFICULTY_OPTIONS: dict[int, str] = {
    0: "बिल्कुल मुश्किल नहीं",
    1: "थोड़ा-बहुत मुश्किल",
    2: "बहुत मुश्किल",
    3: "बेहद मुश्किल",
}

TRANSLATIONS[("phq9", "1.0.0", "hi")] = InstrumentTranslation(
    instructions=(
        "पिछले 2 सप्ताहों में, आप इन समस्याओं में से किसी से भी कितनी बार "
        "परेशान रहे/रही हैं?"
    ),
    items={
        "phq9_1": "कुछ करने में बहुत कम दिलचस्पी या मज़ा आना",
        "phq9_2": "उदास, अवसादग्रस्त या निराश महसूस करना",
        "phq9_3": "नींद आने या सोये रहने में परेशानी, या फिर बहुत अधिक सोना",
        "phq9_4": "थकान महसूस करना या बहुत कम ऊर्जा होना",
        "phq9_5": "भूख कम लगना या ज़्यादा खाना",
        "phq9_6": (
            "अपने बारे में बुरा महसूस करना - या ऐसा महसूस करना कि आप नाकाम इंसान "
            "हैं और आपने खुद को और अपने परिवार को नीचा दिखाया है"
        ),
        "phq9_7": "अखबार पढ़ने या टेलीविज़न देखने जैसी चीज़ों पर ध्यान देने में परेशानी",
        "phq9_8": (
            "इतना धीमे चलना-फिरना या बोलना कि लोगों का ध्यान जाये? या इसका उल्टा - "
            "इतना अस्थिर या बेचैन होना कि आप सामान्य से काफ़ी ज़्यादा हिलते-डुलते "
            "और चलते-फिरते रहे हैं"
        ),
        "phq9_9": (
            "ऐसे विचार कि आप मर जाते तो अच्छा होता या किसी ढंग से ख़ुद को नुक्सान "
            "पहुंचाना"
        ),
        "phq9_difficulty": _HI_DIFFICULTY,
    },
    options={
        0: "बिल्कुल नहीं",
        1: "कई दिन",
        2: "आधे से अधिक दिन",
        3: "लगभग हर दिन",
    },
    item_options={"phq9_difficulty": _HI_DIFFICULTY_OPTIONS},
    licence_note=_HI_LICENCE,
)

TRANSLATIONS[("gad7", "1.0.0", "hi")] = InstrumentTranslation(
    instructions=(
        "पिछले 2 सप्ताहों के दौरान, आप निम्नलिखित समस्याओं से कितनी बार परेशान "
        "हुए?"
    ),
    items={
        "gad7_1": "बेचैनी, चिंता या तनाव महसूस करना",
        "gad7_2": "चिंता रोकने या नियंत्रित कर सकने में असफल रहना",
        "gad7_3": "विभिन्न चीज़ों के लिए बहुत ज्यादा चिंता करना",
        "gad7_4": "आराम करने में परेशानी",
        "gad7_5": "इतनी ज्यादा बेचैनी, कि स्थिर बैठना मुश्किल हो जाता है",
        "gad7_6": "आसानी से चिढ़ना या खिजना",
        "gad7_7": "डर महसूस होना कि शायद कुछ बहुत बुरा हो सकता है",
        "gad7_difficulty": _HI_DIFFICULTY,
    },
    options={
        0: "बिल्कुल नहीं",
        1: "कई दिनों तक",
        2: "आधे से ज्यादा दिनों तक",
        3: "लगभग रोज़ाना",
    },
    item_options={"gad7_difficulty": _HI_DIFFICULTY_OPTIONS},
    licence_note=_HI_LICENCE,
)

