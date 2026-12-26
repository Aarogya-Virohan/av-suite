"""D3: one tool = one switch.

The "Tool access" checkbox of a user is the only source for every capability
that belongs to a tool's daily work: exercises.* and prescriptions.* (Exercise
Library), posture.* (Posture Analysis) and screening.assign (Psychosocial
Screening). The switch is stored as one gate key per tool (an ordinary
user_permissions row, so no migration). When the gate is on, the user holds the
whole bundle of that tool; when it is off, none of it. Single rows for the
bundle keys never decide anything, so "tool ticked but 403 inside" and "tool
unticked but still works" cannot happen.

Psychosocial Screening has keys that are decisions about people or the clinic,
not daily work, and stay explicit grants (as before D3): screening.view /
refer (a patient's answers, S-D-036, SRS 3.2), and screening.configure /
aggregates / delete (admin template). They still need the switch: switch off
means none of them either.

This module has no app imports so rbac.py can use it.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Mapping

TOOL_KEYS: tuple[str, ...] = (
    "psycho-social-screening",
    "exercise-library",
    "posture-tool",
    "ai-assistant",
)

# The key whose row is the switch.
TOOL_GATE: Mapping[str, str] = MappingProxyType(
    {
        "exercise-library": "exercises.view",
        "posture-tool": "posture.view",
        "psycho-social-screening": "screening.assign",
        "ai-assistant": "assistant.use",
    }
)

# Scope values are plain strings ("all" / "own") so this file stays import-free.
_EXERCISE_LIBRARY: Mapping[str, str] = MappingProxyType(
    {
        "exercises.view": "all",
        "exercises.create": "all",
        "exercises.edit": "all",
        "exercises.delete": "all",
        "prescriptions.view": "all",
        "prescriptions.create": "all",
        "prescriptions.edit": "own",
        "prescriptions.delete": "own",
    }
)
_POSTURE: Mapping[str, str] = MappingProxyType({"posture.view": "all", "posture.create": "all"})
_SCREENING: Mapping[str, str] = MappingProxyType({"screening.assign": "all"})
_AI_ASSISTANT: Mapping[str, str] = MappingProxyType({"assistant.use": "all"})

# Keys the switch decides alone.
BUNDLES: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "exercise-library": _EXERCISE_LIBRARY,
        "posture-tool": _POSTURE,
        "psycho-social-screening": _SCREENING,
        "ai-assistant": _AI_ASSISTANT,
    }
)

# Screening keys that stay explicit grants but need the switch on.
SCREENING_EXPLICIT: frozenset[str] = frozenset(
    {
        "screening.view",
        "screening.refer",
        "screening.configure",
        "screening.aggregates",
        "screening.delete",
    }
)

# Keys that show a patient's answers (S-D-036). Front desk never holds them.
CLINICAL_KEYS: frozenset[str] = frozenset({"screening.view", "screening.refer"})

# What the switch writes when it is turned on, so the stored rows say the same
# as the resolver. view / refer all: whoever holds "See screening answers" sees
# every screening of the clinic's patients, whoever sent the link (10 Dec 2026).
SCREENING_ON_ROWS: Mapping[str, str] = MappingProxyType(
    {"screening.assign": "all", "screening.view": "all", "screening.refer": "all"}
)

SCREENING_ADMIN_ROWS: Mapping[str, str] = MappingProxyType(
    {
        "screening.view": "all",
        "screening.refer": "all",
        "screening.configure": "all",
        "screening.aggregates": "all",
        "screening.delete": "all",
    }
)

TOOL_OF_KEY: Mapping[str, str] = MappingProxyType(
    {
        **{k: tool for tool, bundle in BUNDLES.items() for k in bundle},
        **{k: "psycho-social-screening" for k in SCREENING_EXPLICIT},
    }
)

# Keys the switch decides alone (API: single rows for these are ignored).
ENFORCED_KEYS: frozenset[str] = frozenset(k for bundle in BUNDLES.values() for k in bundle)


def tool_bundle(tool: str, role: str) -> Mapping[str, str]:
    """Capabilities (key -> scope value) a user holds while `tool` is on."""

    return BUNDLES.get(tool, MappingProxyType({}))


def explicit_keys(tool: str, role: str) -> frozenset[str]:
    """Keys of this tool that stay explicit grants but need the switch on."""

    if tool != "psycho-social-screening":
        return frozenset()
    if role == "front_desk":
        # Front desk never holds screening answers (S-D-036).
        return SCREENING_EXPLICIT - CLINICAL_KEYS
    return SCREENING_EXPLICIT


def rows_when_on(tool: str, role: str) -> Mapping[str, str]:
    """Rows written when the switch is turned on for a role."""

    if tool == "psycho-social-screening":
        rows = dict(SCREENING_ON_ROWS)
        if role == "front_desk":
            for key in CLINICAL_KEYS:
                rows.pop(key, None)
        if role == "admin":
            # Switching off writes none to every screening key; switching on again
            # must bring the admin template back, not only the daily work. A
            # patient's answers are not in it (S-D-044): only the clinic owner
            # gets them back, see core/tool_access.apply_tools.
            rows.update(SCREENING_ADMIN_ROWS)
            for key in CLINICAL_KEYS:
                rows.pop(key, None)
        return rows
    return BUNDLES[tool]
