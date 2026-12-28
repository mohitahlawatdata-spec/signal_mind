"""What is trending on Hugging Face: models and papers, through its Hub API.

A model's card is its author's text under many licences, so it is not read. An item holds only
the facts in the listing. Counts of likes and downloads change all day, so they are left out:
each change would look like an edit.
"""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from signalmind.jobs import JobFailure
from signalmind.sources.arxiv import paper_url
from signalmind.sources.cleaning import one_line
from signalmind.sources.connectors import Batch, FoundItem
from signalmind.sources.fetch import Fetcher, Page
from signalmind.sources.tables import AccessMethod, Source

# The addresses of the two sources, which are the pages that show the same lists.
TRENDING_MODELS = "https://huggingface.co/models?sort=trending"
TRENDING_PAPERS = "https://huggingface.co/papers/trending"

MODELS_API = "https://huggingface.co/api/models?"
PAPERS_API = "https://huggingface.co/api/daily_papers?"
PAGE_SIZE = 50
PAGES = 2
# Four requests in all, four times a day. The limit is 500 in five minutes without an account.
POLL_MINUTES = 6 * 60

MODEL_ID = re.compile(r"[\w.-]+(/[\w.-]+)?", re.ASCII)
ARXIV_ID = re.compile(r"\d{4}\.\d{4,5}", re.ASCII)


class Model(BaseModel):
    id: str
    created_at: datetime | None = Field(None, alias="createdAt")
    author: str | None = None
    pipeline_tag: str | None = None
    library_name: str | None = None
    tags: list[str] = []
    gated: bool | str = False


class PaperAuthor(BaseModel):
    name: str = ""


class PaperDetails(BaseModel):
    id: str
    title: str = ""
    summary: str = ""  # The authors' abstract. `ai_summary`, which is not theirs, is not read.
    authors: list[PaperAuthor] = []
    published_at: datetime | None = Field(None, alias="publishedAt")


class Paper(BaseModel):
    title: str = ""
    paper: PaperDetails


MODELS = TypeAdapter(list[Model])
PAPERS = TypeAdapter(list[Paper])


class HuggingFaceConnector:
    access_method: AccessMethod = "api"

    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher

    async def fetch(self, source: Source) -> Batch:
        if source.url == TRENDING_MODELS:
            return Batch(await self._models(), {})
        if source.url == TRENDING_PAPERS:
            return Batch(await self._papers(), {})
        raise JobFailure("The address is not a Hugging Face list we know", retry=False)

    async def _models(self) -> Sequence[FoundItem]:
        query = {
            "sort": "trendingScore",
            "limit": PAGE_SIZE,
            "expand": ["author", "createdAt", "gated", "library_name", "pipeline_tag", "tags"],
        }
        url: str | None = MODELS_API + urlencode(query, doseq=True)
        found: list[FoundItem] = []
        for _ in range(PAGES):
            if url is None:
                break
            if not url.startswith(MODELS_API):
                raise JobFailure("Hugging Face's next page is somewhere else", retry=False)
            page = await self._get(url)
            found += [_read_model(m) for m in _read(MODELS, page) if MODEL_ID.fullmatch(m.id)]
            url = page.next_url
        return found

    async def _papers(self) -> Sequence[FoundItem]:
        found: list[FoundItem] = []
        for number in range(PAGES):
            query = {"sort": "trending", "limit": PAGE_SIZE, "p": number}
            papers = _read(PAPERS, await self._get(PAPERS_API + urlencode(query)))
            found += [_read_paper(p) for p in papers if ARXIV_ID.fullmatch(p.paper.id)]
            if len(papers) < PAGE_SIZE:
                break
        return found

    async def _get(self, url: str) -> Page:
        page = await self._fetcher.get(url, {})
        assert page is not None  # noqa: S101 - only a saved position can give None
        return page


def _read[T](expected: TypeAdapter[list[T]], page: Page) -> list[T]:
    try:
        return expected.validate_json(page.body)
    except ValidationError:
        raise JobFailure("Hugging Face's answer did not have the expected form") from None


def _read_model(model: Model) -> FoundItem:
    def tagged(prefix: str) -> str:
        values = [tag.removeprefix(prefix) for tag in model.tags if tag.startswith(prefix)]
        # "base_model:quantized:a/b" repeats "base_model:a/b" and says how it was made.
        return ", ".join(sorted(value for value in values if ":" not in value))

    facts: dict[str, Any] = {
        "Task": model.pipeline_tag,
        "Library": model.library_name,
        "Licence": tagged("license:"),
        "Based on": tagged("base_model:"),
        "Access": "on request" if model.gated else None,
    }
    text = "\n".join(f"{name}: {one_line(value)}" for name, value in facts.items() if value)
    return FoundItem(
        external_id=model.id,
        url=f"https://huggingface.co/{model.id}",
        title=model.id,
        authors=[one_line(model.author)] if model.author else (),
        published_at=model.created_at,
        summary=text or None,
    )


def _read_paper(entry: Paper) -> FoundItem:
    paper = entry.paper
    return FoundItem(
        external_id=paper.id,
        # The paper itself, which is also how it is recognised when arXiv lists it too.
        url=paper_url(paper.id),
        title=one_line(paper.title or entry.title) or f"arXiv {paper.id}",
        authors=[name for author in paper.authors if (name := one_line(author.name))],
        published_at=paper.published_at,
        summary=one_line(paper.summary) or None,
    )
