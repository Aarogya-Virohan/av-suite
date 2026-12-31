from pydantic import AfterValidator, BaseModel, ConfigDict, computed_field, field_validator
from pydantic_core import PydanticCustomError
import uuid
from typing import Annotated, Optional
from datetime import datetime

from app.services import exercise_media


def text_up_to(limit: int, name: str, trim: bool = False) -> AfterValidator:
    """At most as many letters as the column holds; without it the save ended in a 500 (BT-D7)."""

    def check(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if trim:
            value = value.strip()
        if len(value) > limit:
            raise PydanticCustomError(
                "text_too_long",
                "{name} is too long. Please use at most {limit} characters.",
                {"name": name, "limit": limit},
            )
        return value

    return AfterValidator(check)


# New input only. ExerciseRead keeps plain text, so stored rows always load.
_Title = text_up_to(255, "The exercise name", trim=True)
_BodyPart = text_up_to(100, "The body part", trim=True)
_VideoUrl = text_up_to(1024, "The video link", trim=True)

class ExerciseBase(BaseModel):
    title: str
    description: Optional[str] = None
    body_part: Optional[str] = None
    is_free: bool = False
    video_url: Optional[str] = None

class _ExerciseInput(BaseModel):
    @field_validator("title", check_fields=False)
    @classmethod
    def _title_not_blank(cls, v: Optional[str]) -> str:
        if not v:
            raise PydanticCustomError("title_blank", "Please enter a name for the exercise.")
        return v


class ExerciseCreate(_ExerciseInput, ExerciseBase):
    title: Annotated[str, _Title]
    body_part: Annotated[Optional[str], _BodyPart] = None
    video_url: Annotated[Optional[str], _VideoUrl] = None
    # Category ids (GET /exercises/categories). Omitted or empty: none.
    category_ids: Optional[list[uuid.UUID]] = None

class ExerciseUpdate(_ExerciseInput):
    title: Annotated[Optional[str], _Title] = None
    description: Optional[str] = None
    body_part: Annotated[Optional[str], _BodyPart] = None
    is_free: Optional[bool] = None
    video_url: Annotated[Optional[str], _VideoUrl] = None
    # Omitted: categories unchanged. A list (also empty) replaces them.
    category_ids: Optional[list[uuid.UUID]] = None

class ExerciseCategoryRef(BaseModel):
    """One category an exercise carries (EL-D-005)."""

    id: uuid.UUID
    group_key: str
    name: str

    model_config = ConfigDict(from_attributes=True)


class ExercisePhotoInfo(BaseModel):
    """One of the caller's clinic photos for an exercise. The image itself is
    served by GET /exercises/{id}/photos/{angle}; updated_at changes on every
    upload, so clients can use it to refresh a cached copy."""

    angle: str
    width: int
    height: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ExerciseImages(BaseModel):
    """Library pictures by gender (EL-7); null where there is none."""

    male: Optional[str] = None
    female: Optional[str] = None


class ExerciseRead(ExerciseBase):
    id: uuid.UUID
    clinic_id: Optional[uuid.UUID]
    created_at: datetime
    updated_at: datetime
    # The caller's clinic photos (front, side). Filled by the list and detail
    # endpoints; empty elsewhere (EL-D-004).
    photos: list[ExercisePhotoInfo] = []
    # Categories in filter panel order. Filled by the list, detail, create and
    # update endpoints; empty elsewhere (EL-D-005).
    categories: list[ExerciseCategoryRef] = []
    # Filled by the list, detail, create and update endpoints (EL-7).
    images: ExerciseImages = ExerciseImages()
    # EL-D-013 / EL-D-014. Read-only; set by data migrations only.
    rx_mode: str = "PATIENT"
    requires_side: bool = False

    model_config = ConfigDict(from_attributes=True)

    # Read-only, worked out from video_url (EL-D-003). video_url itself is
    # unchanged, so existing clients keep working.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def image_url(self) -> Optional[str]:
        return exercise_media.image_url(self.video_url)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def demo_video_url(self) -> Optional[str]:
        return exercise_media.demo_video_url(self.video_url)
