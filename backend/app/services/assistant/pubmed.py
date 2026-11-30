from __future__ import annotations

import asyncio
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Callable

import httpx

from app.services.assistant.errors import ResearchUnavailable

NCBI_BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MAX_ESEARCH_BYTES = 32 * 1024
MAX_EFETCH_BYTES = 256 * 1024
MAX_ABSTRACT_CHARS = 800
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_UUID = re.compile(r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b", re.I)
_EMAIL = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")
_PHONE = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[ .-]?)?(?:\(?\d{3}\)?[ .-])\d{3}[ .-]\d{4}(?!\w)"
    r"|(?<!\w)\d{3}[ .-]\d{4}(?!\w)"
)
_LONG_DIGIT_SEQUENCE = re.compile(r"(?<!\w)\d{8,}(?!\w)")
_PUBLIC_REFERENCE = re.compile(r"\b(?:doi|pmid)\s*[:#]?\s*[A-Za-z0-9][A-Za-z0-9./_-]*", re.I)
_DOB_DATE = re.compile(
    r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b"
    r"|\b\d{1,2}[-/.]\d{1,2}[-/.](?:\d{2}|(?:19|20)\d{2})\b",
    re.I,
)
_WRITTEN_DATE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?[,]?\s+(?:19|20)\d{2}\b",
    re.I,
)
_PHI_TERMS = re.compile(
    r"\b(date of birth|birth date|dob|born on|phone|telephone|address|"
    r"my patient|this patient|that patient|patient name|patient case|patient-specific)\b",
    re.I,
)
_IDENTIFIER_LABEL = re.compile(
    r"\b(?:mrn|medical\s+record\s+(?:id|identifier|number|no\.?)|"
    r"patient\s+(?:id|identifier|number|no\.?)|record\s+(?:id|identifier|number|no\.?)|"
    r"case\s+(?:id|identifier|number|no\.?))\b",
    re.I,
)
_LABELED_ID = re.compile(
    r"\b(?:id|mrn|record|patient|case)\s*#?[-_ :]*[A-Z0-9]*\d[A-Z0-9_-]{2,}\b",
    re.I,
)
_PERSON_NAME = re.compile(r"\b([A-Z][a-z]{1,30})\s+(?:[A-Z]\.\s+)?([A-Z][a-z'-]{1,30})\b")
_COMMON_GIVEN_NAMES = frozenset({
    "alex", "anita", "arjun", "david", "emily", "james", "jane", "john",
    "michael", "mary", "priya", "rahul", "robert", "sarah", "william",
})
_NON_NAME_INITIALS = frozenset({
    "acute", "adult", "alpha", "autoimmune", "beta", "blood", "breast", "brain",
    "cancer", "chronic", "clinical", "cognitive", "diabetic", "diabetes", "heart",
    "kidney", "lung", "mental", "physical", "primary", "randomized", "secondary",
    "systematic", "type",
})
_NON_NAME_FOLLOWERS = frozenset({
    "care", "condition", "disease", "evidence", "management", "outcomes", "prevalence",
    "research", "review", "study", "studies", "symptoms", "therapy", "treatment", "trials",
})
_MEDICAL_DETAILS = re.compile(
    r"\b(?:cancer|carcinoma|condition|diagnos\w*|disease|disorder|diabetes|diabetic|"
    r"health|infection|injury|medical|medication|neuropathy|patient|prognos\w*|"
    r"symptom\w*|syndrome|therapy|treatment|tumou?r)\b",
    re.I,
)
_SCIENTIFIC_NAME_PAIRS = frozenset({
    "addison disease", "alzheimer disease", "charcot marie", "crohn disease",
    "cushing syndrome", "down syndrome", "graves disease", "hashimoto thyroiditis",
    "hodgkin lymphoma", "huntington disease", "parkinson disease", "tay sachs",
    "wilson disease",
})


def _contains_person_name(query: str) -> bool:
    lower_query = query.lower()
    for match in _PERSON_NAME.finditer(query):
        first, second = match.group(1).lower(), match.group(2).lower()
        pair = f"{first} {second}"
        if pair in _SCIENTIFIC_NAME_PAIRS or first in _NON_NAME_INITIALS:
            continue
        if first in _COMMON_GIVEN_NAMES or _MEDICAL_DETAILS.search(query):
            return True
    # Also catch common given names when user input is lowercased.
    for given_name in _COMMON_GIVEN_NAMES:
        match = re.search(rf"\b{re.escape(given_name)}\s+([a-z][a-z'-]{{1,30}})\b", lower_query)
        if match and match.group(1) not in _NON_NAME_FOLLOWERS:
            return True
    return False


def validate_research_query(query: str) -> str:
    normalized = " ".join(query.split())
    if not 3 <= len(normalized) <= 160:
        raise ValueError("Research query length is outside the allowed range")
    # DOI and PMID values identify public research records, not patients. Remove
    # their labeled forms before checking long digit sequences for identifiers.
    without_public_references = _PUBLIC_REFERENCE.sub(" ", normalized)
    if (
        _UUID.search(normalized)
        or _EMAIL.search(normalized)
        or _PHONE.search(normalized)
        or _LONG_DIGIT_SEQUENCE.search(without_public_references)
        or _DOB_DATE.search(normalized)
        or _WRITTEN_DATE.search(normalized)
        or _PHI_TERMS.search(normalized)
        or _IDENTIFIER_LABEL.search(normalized)
        or _LABELED_ID.search(normalized)
        or _contains_person_name(normalized)
        or normalized.isdecimal()
    ):
        raise ValueError("Research query appears to contain personal or patient information")
    return normalized


@dataclass(frozen=True, slots=True)
class PubMedCitation:
    pmid: str
    title: str
    authors: list[str]
    journal: str
    year: str | None
    doi: str | None
    abstract_excerpt: str

    @property
    def url(self) -> str:
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"


class PubMedClient:
    """Fixed-host E-utilities client with process-local request pacing."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 8.0,
        email: str = "",
        min_interval_seconds: float = 0.34,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> None:
        self._client = client
        self._timeout = httpx.Timeout(timeout_seconds, connect=min(3.0, timeout_seconds))
        self._email = email.strip()[:254]
        self._interval = max(0.34, min_interval_seconds)
        self._clock = clock
        self._sleep = sleep
        self._rate_lock = asyncio.Lock()
        self._last_request_at: float | None = None

    async def _get(self, utility: str, params: dict[str, str], max_bytes: int) -> bytes:
        if utility not in {"esearch.fcgi", "efetch.fcgi"}:
            raise ResearchUnavailable("Research service request is not allowed.")
        query = {"tool": "av_suite_aether", **params}
        if self._email:
            query["email"] = self._email
        async with self._rate_lock:
            now = self._clock()
            if self._last_request_at is not None:
                remaining = self._interval - (now - self._last_request_at)
                if remaining > 0:
                    await self._sleep(remaining)
            self._last_request_at = self._clock()
        url = f"{NCBI_BASE_URL}/{utility}"
        try:
            if self._client is None:
                async with httpx.AsyncClient(follow_redirects=False) as client:
                    return await self._read_bounded(client, url, query, max_bytes)
            else:
                return await self._read_bounded(self._client, url, query, max_bytes)
        except (httpx.TimeoutException, httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
            raise ResearchUnavailable("PubMed could not retrieve research results.") from exc

    async def _read_bounded(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: dict[str, str],
        max_bytes: int,
    ) -> bytes:
        body = bytearray()
        async with client.stream(
            "GET", url, params=params, timeout=self._timeout, follow_redirects=False
        ) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > max_bytes:
                    raise ValueError("NCBI response exceeded size limit")
                body.extend(chunk)
        return bytes(body)

    async def search(self, query: str, *, max_results: int = 3) -> list[PubMedCitation]:
        try:
            term = validate_research_query(query)
            if not 1 <= max_results <= 3:
                raise ValueError("max_results must be from 1 to 3")
        except ValueError as exc:
            raise ResearchUnavailable("PubMed query is invalid or outside the approved scope.") from exc

        esearch = await self._get(
            "esearch.fcgi",
            {"db": "pubmed", "term": term, "retmax": str(max_results), "retmode": "xml"},
            MAX_ESEARCH_BYTES,
        )
        try:
            root = ET.fromstring(esearch)
            ids = [node.text or "" for node in root.findall("./IdList/Id")]
            if len(ids) > max_results or any(not item.isdigit() or len(item) > 12 for item in ids):
                raise ValueError("invalid PubMed identifiers")
        except (ET.ParseError, ValueError) as exc:
            raise ResearchUnavailable("PubMed returned an invalid search response.") from exc
        if not ids:
            return []

        efetch = await self._get(
            "efetch.fcgi",
            {"db": "pubmed", "id": ",".join(ids), "retmode": "xml"},
            MAX_EFETCH_BYTES,
        )
        try:
            root = ET.fromstring(efetch)
            records = []
            allowed_ids = set(ids)
            for article in root.findall(".//PubmedArticle")[:max_results]:
                citation = _parse_article(article)
                if citation and citation.pmid in allowed_ids:
                    records.append(citation)
            return records
        except (ET.ParseError, ValueError) as exc:
            raise ResearchUnavailable("PubMed returned invalid article data.") from exc


def _text(node: ET.Element | None) -> str:
    if node is None:
        return ""
    return " ".join("".join(node.itertext()).split())


def _parse_article(article: ET.Element) -> PubMedCitation | None:
    medline = article.find("./MedlineCitation")
    article_data = medline.find("./Article") if medline is not None else None
    pmid = _text(medline.find("./PMID")) if medline is not None else ""
    if not pmid.isdigit() or len(pmid) > 12 or article_data is None:
        return None
    title = _text(article_data.find("./ArticleTitle"))[:300]
    journal = _text(article_data.find("./Journal/Title"))[:200]
    authors = []
    for author in article_data.findall("./AuthorList/Author")[:3]:
        name = _text(author.find("./CollectiveName")) or " ".join(
            item for item in (_text(author.find("./ForeName")), _text(author.find("./LastName"))) if item
        )
        if name:
            authors.append(name[:100])
    year_text = _text(article_data.find("./Journal/JournalIssue/PubDate/Year"))
    if not year_text:
        year_text = _text(article_data.find("./Journal/JournalIssue/PubDate/MedlineDate"))
    year_match = _YEAR.search(year_text)
    doi = None
    for identifier in article.findall("./PubmedData/ArticleIdList/ArticleId"):
        if identifier.attrib.get("IdType") == "doi":
            doi_value = _text(identifier)
            if 4 <= len(doi_value) <= 100 and not any(ch.isspace() for ch in doi_value):
                doi = doi_value
                break
    abstract_nodes = article_data.findall("./Abstract/AbstractText")
    abstract = " ".join(_text(node) for node in abstract_nodes if _text(node))
    return PubMedCitation(
        pmid=pmid,
        title=title,
        authors=authors,
        journal=journal,
        year=year_match.group(0) if year_match else None,
        doi=doi,
        abstract_excerpt=abstract[:MAX_ABSTRACT_CHARS],
    )
