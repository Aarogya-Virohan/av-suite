"""Schemas of the public store API, and the shared pieces the platform API reuses.

Everything is plain text, never HTML. The next lane wraps the answers in
ResponseEnvelope. See docs/marketplace/API_CONTRACT.md.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Union
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StrictBool, StringConstraints, field_validator

SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
TEXT_MAX = 5000
LIST_MAX = 50
BLOCKS_MAX = 100


def _has_space_or_control(value: str) -> bool:
    return any(ch.isspace() or not ch.isprintable() for ch in value)


def _check_url(value: str) -> str:
    if _has_space_or_control(value) or "\\" in value:
        raise ValueError("Enter a web address that starts with http:// or https://")
    parts = urlsplit(value)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ValueError("Enter a web address that starts with http:// or https://")
    return value


def _check_image_path(value: str) -> str:
    """Either /store/<file> (a picture bundled with the website) or a relative
    path in the public bucket "marketplace". "%" is refused because a browser
    reads %2e%2e as "..", and ":" because it can start a scheme (data:)."""
    bundled = value.startswith("/store/")
    rest = value[len("/store/"):] if bundled else value
    segments = rest.split("/")
    if (
        any(part in value for part in ("..", "\\", ":", "%", "?", "#"))
        or not all(ch.isprintable() for ch in value)
        or value != value.strip()
        or any(part in ("", ".") for part in segments)
        or (bundled and len(segments) != 1)
    ):
        raise ValueError("Enter a valid image path")
    return value


WebUrl = Annotated[str, Field(max_length=2000), AfterValidator(_check_url)]
ImagePath = Annotated[str, Field(min_length=1, max_length=500), AfterValidator(_check_image_path)]

LongText = Annotated[str, StringConstraints(max_length=TEXT_MAX)]
RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TEXT_MAX)]
Name120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Name255 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]

ToolGroup = Literal["clinical", "management"]
ToolState = Literal["live", "coming_soon", "hidden"]
StockState = Literal["in_stock", "made_to_order", "out_of_stock"]
PostKind = Literal["article", "newsletter"]
PostStatus = Literal["draft", "published"]
SiteItemKind = Literal["website", "banner"]
BrandOrigin = Literal["indian", "international"]


# --- shared pieces -----------------------------------------------------------


class Image(BaseModel):
    """A picture in a public answer. url is absolute, or starts with /store/."""

    url: str
    alt: str


class Outcome(BaseModel):
    title: Name255
    text: RequiredText


class Spec(BaseModel):
    label: Name120
    value: RequiredText


class Question(BaseModel):
    question: RequiredText
    answer: RequiredText


class HeadingBlock(BaseModel):
    type: Literal["heading"]
    text: RequiredText


class TextBlock(BaseModel):
    type: Literal["text"]
    text: RequiredText


class ListBlock(BaseModel):
    type: Literal["list"]
    items: list[RequiredText] = Field(min_length=1, max_length=LIST_MAX)


class NoteBlock(BaseModel):
    type: Literal["note"]
    title: Name255
    text: RequiredText


class ImageBlock(BaseModel):
    type: Literal["image"]
    url: str
    alt: str


class LinkBlock(BaseModel):
    type: Literal["link"]
    text: RequiredText
    url: WebUrl


PublicBlock = Annotated[
    Union[HeadingBlock, TextBlock, ListBlock, NoteBlock, ImageBlock, LinkBlock],
    Field(discriminator="type"),
]


# --- answers ------------------------------------------------------------------


class StoreToolOut(BaseModel):
    slug: str
    product_key: str | None
    name: str
    group: ToolGroup
    verb: str | None
    summary: str
    outcomes: list[Outcome]
    image: Image | None
    dark: bool
    state: Literal["live", "coming_soon"]  # hidden tools are never listed
    seo_title: str | None
    seo_description: str | None


class StoreCategoryOut(BaseModel):
    slug: str
    name: str


class StoreBrandOut(BaseModel):
    slug: str
    name: str
    origin: BrandOrigin | None  # country_code IN = indian; empty = null


class StoreProductOut(BaseModel):
    slug: str
    name: str
    category: str  # category slug
    brand: str | None  # brand slug
    summary: str | None
    image: Image | None
    price_paise: int | None
    gst_rate: float | None
    total_paise: int | None
    currency: str
    stock_state: StockState
    can_order: bool = False


class StoreProductDetailOut(StoreProductOut):
    description: str | None
    images: list[Image]
    specs: list[Spec]
    seo_title: str | None
    seo_description: str | None


class StoreEquipmentOut(BaseModel):
    categories: list[StoreCategoryOut]
    brands: list[StoreBrandOut]
    products: list[StoreProductOut]


class StorePostOut(BaseModel):
    slug: str
    kind: PostKind
    title: str
    summary: str
    topic: str
    reader: str | None
    author_name: str | None
    minutes: int
    image: Image | None
    published_at: datetime


class StorePostDetailOut(StorePostOut):
    blocks: list[PublicBlock]
    questions: list[Question]
    seo_title: str | None
    seo_description: str | None


class StoreSiteItemOut(BaseModel):
    title: str
    text: str | None
    url: WebUrl | None
    button_label: str | None


class StoreSiteItemsOut(BaseModel):
    websites: list[StoreSiteItemOut]
    banners: list[StoreSiteItemOut]


# --- requests ------------------------------------------------------------------


class NewsletterSignupIn(BaseModel):
    email: EmailStr
    consent: StrictBool

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        value = value.lower()
        if len(value) > 255:
            raise ValueError("Email is too long")
        return value

    @field_validator("consent")
    @classmethod
    def _must_agree(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Consent is needed to sign up")
        return value


class NewsletterUnsubscribeIn(BaseModel):
    token: str = Field(min_length=1, max_length=64)
