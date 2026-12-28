"""The sources that everyone can choose from, with our reading of what each one's terms allow.

Add a source only after checking its current terms, and add its row to docs/source-rights.md.
If the terms are unclear, it goes in that file's second table and not here.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.sources import arxiv, hugging_face
from signalmind.sources.arxiv import arxiv_url
from signalmind.sources.tables import AccessMethod, ContentLevel, Source, SourceKind, SourcePolicy

GITHUB_TERMS = "https://docs.github.com/en/site-policy/github-terms/github-terms-of-service"
ARXIV_TERMS = "https://info.arxiv.org/help/api/tou.html"
HUGGING_FACE_TERMS = "https://huggingface.co/terms-of-service"


@dataclass(frozen=True)
class StarterSource:
    kind: SourceKind
    name: str
    url: str
    access_method: AccessMethod
    may_store: ContentLevel
    model_may_process: bool
    attribution: str
    terms_url: str
    checked_on: date
    keep_days: int | None = None
    poll_minutes: int = 60


def _releases(name: str, repository: str) -> StarterSource:
    """Release notes of a project with an open source licence, through GitHub's API."""
    return StarterSource(
        kind="github_releases",
        name=name,
        url=f"https://github.com/{repository}",
        access_method="api",
        may_store="full_text",
        model_may_process=True,
        attribution=f"{name} contributors, on GitHub",
        terms_url=GITHUB_TERMS,
        checked_on=date(2026, 12, 28),
    )


def _papers(name: str, category: str, *keywords: str) -> StarterSource:
    """Titles and abstracts, which arXiv puts in the public domain. The papers are not."""
    return StarterSource(
        kind="arxiv",
        name=name,
        url=arxiv_url(category, *keywords),
        access_method="api",
        may_store="summary_only",
        model_may_process=True,
        attribution="The paper's authors, on arXiv",
        terms_url=ARXIV_TERMS,
        checked_on=date(2026, 12, 28),
        poll_minutes=arxiv.POLL_MINUTES,
    )


def _trending(name: str, url: str, attribution: str) -> StarterSource:
    return StarterSource(
        kind="hugging_face",
        name=name,
        url=url,
        access_method="api",
        may_store="summary_only",
        model_may_process=True,
        attribution=attribution,
        terms_url=HUGGING_FACE_TERMS,
        checked_on=date(2026, 12, 28),
        poll_minutes=hugging_face.POLL_MINUTES,
    )


STARTER_SOURCES = (
    _releases("Anthropic Python SDK", "anthropics/anthropic-sdk-python"),
    _releases("Google Gen AI Python SDK", "googleapis/python-genai"),
    _releases("LangChain", "langchain-ai/langchain"),
    _releases("LangGraph", "langchain-ai/langgraph"),
    _releases("LlamaIndex", "run-llama/llama_index"),
    _releases("MCP Python SDK", "modelcontextprotocol/python-sdk"),
    _releases("Mistral Python SDK", "mistralai/client-python"),
    _releases("Ollama", "ollama/ollama"),
    _releases("OpenAI Python SDK", "openai/openai-python"),
    _releases("PyTorch", "pytorch/pytorch"),
    _releases("Transformers", "huggingface/transformers"),
    _releases("vLLM", "vllm-project/vllm"),
    # Few words each, because every paper costs model time. The counts are not known yet.
    _papers("arXiv: agents", "cs.AI", "LLM agent", "agent framework"),
    _papers("arXiv: coding with models", "cs.SE", "coding agent", "code generation"),
    _papers("arXiv: retrieval", "cs.IR", "retrieval-augmented"),
    _papers("arXiv: speed and cost", "cs.LG", "LLM inference", "speculative decoding"),
    _trending(
        "Hugging Face: trending models",
        hugging_face.TRENDING_MODELS,
        "The model's publisher, on Hugging Face",
    ),
    _trending(
        "Hugging Face: trending papers",
        hugging_face.TRENDING_PAPERS,
        "The paper's authors, found through Hugging Face",
    ),
)


async def add_starter_sources(engine: AsyncEngine) -> None:
    """Add what is missing and bring the policies up to date. The worker runs this when it starts.

    A source that someone switched off stays off. A user may have added one of these already;
    it then has no policy, so it gets one and is switched on.
    """
    async with system_session(engine) as session:
        for starter in STARTER_SOURCES:
            await session.execute(
                insert(Source)
                .values(kind=starter.kind, name=starter.name, url=starter.url)
                .on_conflict_do_nothing()
            )
            source = (
                await session.scalars(
                    select(Source)
                    .where(Source.kind == starter.kind, Source.url == starter.url)
                    .with_for_update()
                )
            ).one()
            source.name = starter.name
            source.poll_minutes = starter.poll_minutes
            policy = await session.get(SourcePolicy, source.id)
            if policy is None:
                policy = SourcePolicy(source_id=source.id)
                session.add(policy)
                source.enabled = True
            policy.access_method = starter.access_method
            policy.may_store = starter.may_store
            policy.keep_days = starter.keep_days
            policy.model_may_process = starter.model_may_process
            policy.attribution = starter.attribution
            policy.terms_url = starter.terms_url
            policy.checked_on = starter.checked_on
