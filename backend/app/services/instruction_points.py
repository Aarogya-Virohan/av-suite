"""An exercise instruction cut into its sentences, for a bullet list (EL-D-024).

The Exercise Library cuts the same way: frontend/exercise-library/src/lib/instruction-points.ts.
Change both together; the cases in both tests are the same.
"""

from __future__ import annotations

import re

# Written out, because \s is not the same set in Python and in JavaScript.
_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
_SPACES = re.compile(f"([{_SPACE}]+)")
_LINE_BREAK = re.compile(r"[\r\n]")
_ENDS = (".", "!", "?", "\u0964", "\u06d4", "\u061f")  # . ! ? and the Hindi and Urdu marks
# A dot that ends no sentence: a short form, or a number ("10. ").
_DOT_GOES_ON = re.compile(r"(?:^|\W)(?:e\.g|i\.e|approx|vs|etc|no|\d+)\.$", re.IGNORECASE)
_LIST_MARK = re.compile(r"[-\u2022*]|\d+(?:\)|\.(?!\d))")  # "2.5 kg" is no list mark


def instruction_points(text: str | None) -> list[str]:
    """The points of a text, in order. Fewer than two: print the text as it is."""
    # words at the even places, the white space between them at the odd ones
    parts = _SPACES.split(text or "")
    if parts and not parts[0]:
        parts = parts[2:]
    if parts and not parts[-1]:
        parts = parts[:-2]
    if not parts:
        return []
    if _LIST_MARK.match(parts[0]) or any(
        _LINE_BREAK.search(gap) and _LIST_MARK.match(word) for gap, word in zip(parts[1::2], parts[2::2])
    ):
        return ["".join(parts)]  # the text has its own list

    sentences = [parts[0]]
    last = parts[0]
    for gap, word in zip(parts[1::2], parts[2::2]):
        ends = last.endswith(_ENDS) or _LINE_BREAK.search(gap)
        if ends and not word[0].islower() and not _DOT_GOES_ON.search(last):
            sentences.append(word)
        else:
            sentences[-1] += gap + word
        last = word

    points: list[str] = []
    for sentence in sentences:
        if points and not _SPACES.search(sentence):  # one word: "Hold."
            points[-1] += " " + sentence
        else:
            points.append(sentence)
    return points
