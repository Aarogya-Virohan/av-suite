"""Schemas of the Control Center store API (/platform/store).

Field names are the column names. Writes send image PATHS; answers carry the
path and the url. Update models are partial: a field that is left out stays as
it is, and null is accepted only where the column can be empty (send
model_dump(exclude_unset=True) to the row).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Union

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.marketplace_store import (
    BLOCKS_MAX,
    LIST_MAX,
    SLUG_PATTERN,
    HeadingBlock,
    ImagePath,
    LinkBlock,
    ListBlock,
    LongText,
    Name120,
    Name255,
    NoteBlock,
    Outcome,
    PostKind,
    PostStatus,
    Question,
    RequiredText,
    SiteItemKind,
    Spec,
    StockState,
    TextBlock,
    ToolGroup,
    ToolState,
    WebUrl,
)

Slug120 = Annotated[str, StringConstraints(max_length=120, pattern=SLUG_PATTERN)]
Slug160 = Annotated[str, StringConstraints(max_length=160, pattern=SLUG_PATTERN)]
ProductKey = Annotated[str, StringConstraints(min_length=1, max_length=80)]
Verb = Annotated[str, StringConstraints(max_length=60)]
Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Short120 = Annotated[str, StringConstraints(max_length=120)]
Short255 = Annotated[str, StringConstraints(max_length=255)]
ButtonLabel = Annotated[str, StringConstraints(max_length=60)]
HsnCode = Annotated[str, StringConstraints(max_length=8)]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
SortOrder = Annotated[int, Field(ge=-(2**31), le=2**31 - 1)]
ReadMinutes = Annotated[int, Field(ge=1, le=2**31 - 1)]
PricePaise = Annotated[int, Field(gt=0, le=10**12)]
GstRate = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]

_PRICE_FIELDS = ("price_paise", "gst_rate", "total_paise")


def _check_price(model) -> None:
    values = [getattr(model, name) for name in _PRICE_FIELDS]
    if all(v is None for v in values):
        return
    if any(v is None for v in values):
        raise ValueError("price_paise, gst_rate and total_paise go together")
    if model.total_paise < model.price_paise:
        raise ValueError("total_paise cannot be less than price_paise")


def _check_window(model) -> None:
    if model.starts_at is not None and model.ends_at is not None and model.ends_at <= model.starts_at:
        raise ValueError("ends_at must be after starts_at")


class _Patch(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- images and blocks ---------------------------------------------------------


class ImageIn(BaseModel):
    path: ImagePath
    alt: Short255 = ""


class PlatformImageOut(BaseModel):
    path: str
    url: str
    alt: str


class ImageBlockIn(BaseModel):
    type: Literal["image"]
    path: ImagePath
    alt: Short255 = ""


class ImageBlockOut(BaseModel):
    type: Literal["image"]
    path: str
    url: str
    alt: str


BlockIn = Annotated[
    Union[HeadingBlock, TextBlock, ListBlock, NoteBlock, ImageBlockIn, LinkBlock],
    Field(discriminator="type"),
]
BlockOut = Annotated[
    Union[HeadingBlock, TextBlock, ListBlock, NoteBlock, ImageBlockOut, LinkBlock],
    Field(discriminator="type"),
]


# --- tool pages (no create) ----------------------------------------------------


class StoreToolUpdate(_Patch):
    # "= None" on a non-optional type: may be left out, but null is refused.
    slug: Slug120 = None
    product_key: ProductKey | None = None
    name: Name255 = None
    tool_group: ToolGroup = None
    verb: Verb | None = None
    summary: LongText = None
    outcomes: list[Outcome] = Field(default=None, max_length=LIST_MAX)
    image_path: ImagePath | None = None
    is_dark: bool = None
    state: ToolState = None
    sort_order: SortOrder = None
    seo_title: Short255 | None = None
    seo_description: LongText | None = None


class StoreToolAdminOut(BaseModel):
    id: uuid.UUID
    slug: str
    product_key: str | None
    name: str
    tool_group: ToolGroup
    verb: str | None
    summary: str
    outcomes: list[Outcome]
    image_path: str | None
    image_url: str | None
    is_dark: bool
    state: ToolState
    sort_order: int
    seo_title: str | None
    seo_description: str | None
    created_at: datetime
    updated_at: datetime


# --- categories and brands -----------------------------------------------------


class StoreCategoryCreate(BaseModel):
    name: Name120
    slug: Slug120
    sort_order: SortOrder = 0
    is_active: bool = True


class StoreCategoryUpdate(_Patch):
    name: Name120 = None
    slug: Slug120 = None
    sort_order: SortOrder = None
    is_active: bool = None


class StoreCategoryAdminOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class StoreBrandCreate(StoreCategoryCreate):
    country_code: CountryCode | None = None


class StoreBrandUpdate(StoreCategoryUpdate):
    country_code: CountryCode | None = None


class StoreBrandAdminOut(StoreCategoryAdminOut):
    country_code: str | None


# --- equipment -------------------------------------------------------------------


class StoreProductCreate(BaseModel):
    slug: Slug160
    name: Name255
    category_id: uuid.UUID
    brand_id: uuid.UUID | None = None
    summary: LongText | None = None
    description: LongText | None = None
    price_paise: PricePaise | None = None
    gst_rate: GstRate | None = None
    total_paise: PricePaise | None = None
    currency: Literal["INR"] = "INR"
    hsn_code: HsnCode | None = None
    images: list[ImageIn] = Field(default_factory=list, max_length=LIST_MAX)
    specs: list[Spec] = Field(default_factory=list, max_length=LIST_MAX)
    stock_state: StockState = "in_stock"
    is_published: bool = False
    sort_order: SortOrder = 0
    seo_title: Short255 | None = None
    seo_description: LongText | None = None

    @model_validator(mode="after")
    def _price(self):
        _check_price(self)
        return self


class StoreProductUpdate(_Patch):
    slug: Slug160 = None
    name: Name255 = None
    category_id: uuid.UUID = None
    brand_id: uuid.UUID | None = None
    summary: LongText | None = None
    description: LongText | None = None
    price_paise: PricePaise | None = None
    gst_rate: GstRate | None = None
    total_paise: PricePaise | None = None
    currency: Literal["INR"] = None
    hsn_code: HsnCode | None = None
    images: list[ImageIn] = Field(default=None, max_length=LIST_MAX)
    specs: list[Spec] = Field(default=None, max_length=LIST_MAX)
    stock_state: StockState = None
    is_published: bool = None
    sort_order: SortOrder = None
    seo_title: Short255 | None = None
    seo_description: LongText | None = None

    @model_validator(mode="after")
    def _price(self):
        sent = self.model_fields_set.intersection(_PRICE_FIELDS)
        if sent:
            if len(sent) != len(_PRICE_FIELDS):
                raise ValueError("Send price_paise, gst_rate and total_paise together")
            _check_price(self)
        return self


class StoreProductAdminOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    category_id: uuid.UUID
    brand_id: uuid.UUID | None
    summary: str | None
    description: str | None
    price_paise: int | None
    gst_rate: float | None
    total_paise: int | None
    currency: str
    hsn_code: str | None
    images: list[PlatformImageOut]
    specs: list[Spec]
    stock_state: StockState
    is_published: bool
    sort_order: int
    seo_title: str | None
    seo_description: str | None
    created_at: datetime
    updated_at: datetime


# --- articles and newsletter issues ----------------------------------------------


class ContentPostCreate(BaseModel):
    kind: PostKind
    slug: Slug160
    title: Name255
    summary: RequiredText
    topic: Topic
    reader: Short120 | None = None
    author_name: Short120 | None = None
    read_minutes: ReadMinutes = 1
    cover_image_path: ImagePath | None = None
    cover_alt: Short255 | None = None
    blocks: list[BlockIn] = Field(default_factory=list, max_length=BLOCKS_MAX)
    questions: list[Question] = Field(default_factory=list, max_length=LIST_MAX)
    seo_title: Short255 | None = None
    seo_description: LongText | None = None
    status: PostStatus = "draft"


class ContentPostUpdate(_Patch):
    kind: PostKind = None
    slug: Slug160 = None
    title: Name255 = None
    summary: RequiredText = None
    topic: Topic = None
    reader: Short120 | None = None
    author_name: Short120 | None = None
    read_minutes: ReadMinutes = None
    cover_image_path: ImagePath | None = None
    cover_alt: Short255 | None = None
    blocks: list[BlockIn] = Field(default=None, max_length=BLOCKS_MAX)
    questions: list[Question] = Field(default=None, max_length=LIST_MAX)
    seo_title: Short255 | None = None
    seo_description: LongText | None = None
    status: PostStatus = None


class ContentPostAdminOut(BaseModel):
    id: uuid.UUID
    kind: PostKind
    slug: str
    title: str
    summary: str
    topic: str
    reader: str | None
    author_name: str | None
    read_minutes: int
    cover_image_path: str | None
    cover_image_url: str | None
    cover_alt: str | None
    blocks: list[BlockOut]
    questions: list[Question]
    seo_title: str | None
    seo_description: str | None
    status: PostStatus
    published_at: datetime | None
    created_by_operator_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


# --- site items ------------------------------------------------------------------


class StoreSiteItemCreate(BaseModel):
    kind: SiteItemKind
    title: Name255
    text: LongText | None = None
    url: WebUrl | None = None
    button_label: ButtonLabel | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    is_active: bool = False
    sort_order: SortOrder = 0

    @model_validator(mode="after")
    def _window(self):
        _check_window(self)
        return self


class StoreSiteItemUpdate(_Patch):
    kind: SiteItemKind = None
    title: Name255 = None
    text: LongText | None = None
    url: WebUrl | None = None
    button_label: ButtonLabel | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    is_active: bool = None
    sort_order: SortOrder = None

    @model_validator(mode="after")
    def _window(self):
        # Only when both are sent; the route checks against the stored row.
        _check_window(self)
        return self


class StoreSiteItemAdminOut(BaseModel):
    id: uuid.UUID
    kind: SiteItemKind
    title: str
    text: str | None
    url: str | None
    button_label: str | None
    starts_at: datetime | None
    ends_at: datetime | None
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


# --- images and newsletter -------------------------------------------------------


class ImageUploadOut(BaseModel):
    path: str
    url: str


class NewsletterCountOut(BaseModel):
    total: int
    active: int
