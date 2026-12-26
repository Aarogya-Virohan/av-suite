from typing import List, Optional

from pydantic import BaseModel

from app.schemas.exercise_template import TemplateItemRead


class PhaseSummary(BaseModel):
    order: int
    name: str
    timing: Optional[str] = None
    # Only the exercises a clinic can put on a prescription today.
    exercise_count: int


class ConditionListSummary(BaseModel):
    key: str
    name: str
    specialty: str
    phases: List[PhaseSummary]


class ConditionSource(BaseModel):
    title: str
    organisation: Optional[str] = None
    year: Optional[int] = None
    url: Optional[str] = None


class PhaseRead(BaseModel):
    order: int
    name: str
    timing: Optional[str] = None
    # Texts with several points have one point per line.
    goals: Optional[str] = None
    start_when: Optional[str] = None
    move_on_when: Optional[str] = None
    precautions: Optional[str] = None
    items: List[TemplateItemRead]
    # Exercises of the list that the library no longer offers.
    left_out: int = 0


class ConditionListRead(BaseModel):
    key: str
    name: str
    specialty: str
    version: int
    summary: Optional[str] = None
    red_flags: Optional[str] = None
    sources: List[ConditionSource] = []
    phases: List[PhaseRead]
