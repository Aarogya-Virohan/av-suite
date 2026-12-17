"""Official translations of the screening questionnaires.

Only official texts go here, never our own. PHQ-9 and GAD-7 translations
come from the publisher's files (https://www.phqscreeners.com) and are keyed
by instrument id + instrument version + language code. Until a file is added
the table is empty and every patient reads the English form.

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
