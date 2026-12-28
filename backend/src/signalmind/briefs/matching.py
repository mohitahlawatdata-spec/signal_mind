"""What an event means for a member's projects.

Code first finds the components that an event names. The small model then judges the shortlist, one
event at a time, so that nothing in one event can affect what is said about another. A user's own
details go only into the `ranking` task, and the gateway refuses to send that to a model that keeps
its inputs.

The model's words are its own judgement, unlike an event's, which are backed by quotes. So a match
says how sure it is, code lowers that where it can tell, and a sentence with a number that is in
neither the event nor the project is replaced.
"""

import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from signalmind.briefs.components import Component, Found
from signalmind.events import ChangeType, has_address, numbers
from signalmind.llm import (
    Answer,
    BadFormat,
    Call,
    CapReached,
    CutOff,
    Gateway,
    ModelError,
    Refused,
    TimedOut,
)

logger = logging.getLogger(__name__)

Effect = Literal["high", "medium", "low"]
Sure = Literal["clear", "likely", "possible"]

_CALLS_AT_ONCE = 3

EFFECT: Mapping[Effect, float] = {"high": 1.0, "medium": 0.7, "low": 0.3}
_SURE: Mapping[Sure, float] = {"clear": 0.95, "likely": 0.7, "possible": 0.4}
_BY_NAME_ONLY = 0.5
# The pages show this after "Not certain:".
_HOW_SURE: Mapping[Sure, str] = {
    "clear": "",
    "likely": "This is a likely match, not a sure one. ",
    "possible": "This is only a possible match. ",
}
_NEXT_STEPS: Mapping[ChangeType, str] = {
    "security": "Check whether you use an affected version, and read what the source says to do.",
    "deprecation": "Check whether anything you run depends on this, and note the end date.",
    "pricing": "Compare the new price with what you pay today.",
    "release": "Read the release notes and decide whether it is worth a test.",
    "policy": "Read the changed terms and check whether they cover what you do.",
    "update": "Read what changed and check whether it touches something you use.",
    "research": "Read the summary and decide whether the idea fits your work.",
    "other": "Open the source and decide whether to follow it.",
}


class ProjectMatch(Answer):
    project: int
    component: int | None
    effect: Effect
    sure: Sure
    reason: str = Field(max_length=500)
    likely_impact: str = Field(max_length=500)
    uncertainty: str = Field(max_length=500)


class Judgement(Answer):
    matches: list[ProjectMatch] = Field(max_length=30)
    next_step: str = Field(max_length=400)


@dataclass(frozen=True)
class ProjectFacts:
    id: UUID
    name: str = field(repr=False)
    goal: str = field(repr=False)
    constraints: str | None = field(repr=False)
    environment: str | None = field(repr=False)
    components: Sequence[Component] = field(repr=False)


@dataclass(frozen=True)
class Reader:
    job_role: str | None = field(repr=False)
    skill_level: str
    projects: Sequence[ProjectFacts] = field(repr=False)


@dataclass(frozen=True)
class EventFacts:
    """What the model is told about an event: only what passed the checks on claims."""

    title: str
    change_type: ChangeType
    entities: Sequence[str]
    what_changed: str
    who_it_affects: str
    claims: Sequence[Mapping[str, str | None]]
    evidence_limits: str | None

    def as_json(self) -> str:
        return json.dumps(vars(self), ensure_ascii=False, default=list)

    def find(self, component: Component) -> Found | None:
        """Whether the event names a component, unless it is a release that the project has."""
        if self.change_type == "release" and component.has_release(self.title):
            return None
        if any(component.is_in(text) for text in (self.title, *self.entities)):
            return "named"
        told = (self.what_changed, self.who_it_affects, *(str(c["statement"]) for c in self.claims))
        return "mentioned" if any(component.is_in(text) for text in told) else None


@dataclass(frozen=True)
class Match:
    project_id: UUID
    component_id: UUID | None
    reason: str = field(repr=False)
    likely_impact: str = field(repr=False)
    uncertainty: str = field(repr=False)
    relevance: float
    effect: float


@dataclass(frozen=True)
class Verdict:
    matches: Sequence[Match]  # Best first, at most one for each project
    next_step: str = field(repr=False)
    judged: bool


def found_in(event: EventFacts, projects: Sequence[ProjectFacts]) -> dict[UUID, Found]:
    """The components that an event names, by ID."""
    return {
        component.id: found
        for project in projects
        for component in project.components
        if (found := event.find(component))
    }


async def judge_events(
    gateway: Gateway | None,
    reader: Reader,
    events: Mapping[UUID, EventFacts],
    *,
    workspace_id: UUID,
    wait_until: datetime | None,
    job_run_id: UUID | None,
) -> dict[UUID, Verdict]:
    """A verdict for each event. Without a model, matches are by name alone and say so.

    Raises a `ModelError` only if a model may answer again before `wait_until`.
    """
    limit = asyncio.Semaphore(_CALLS_AT_ONCE)
    unusable = gateway is None

    async def judge(event: EventFacts) -> Verdict:
        nonlocal unusable
        async with limit:
            if gateway is None or unusable:
                return _without_model(event, reader.projects)
            try:
                answer = await gateway.run(
                    Call(
                        "ranking",
                        Judgement,
                        {"event": event.as_json()},
                        private=_describe(event, reader),
                        workspace_id=workspace_id,
                        job_run_id=job_run_id,
                    )
                )
            except (BadFormat, CutOff, Refused, TimedOut):
                return _without_model(event, reader.projects)
            except ModelError as error:
                again_at = error.resume_at if isinstance(error, CapReached) else datetime.now(UTC)
                if wait_until and again_at < wait_until:
                    raise
                unusable = True
                logger.warning(
                    "brief ranked without a model", extra={"reason": type(error).__name__}
                )
                return _without_model(event, reader.projects)
        return _check(answer, event, reader.projects)

    results = await asyncio.gather(*map(judge, events.values()), return_exceptions=True)
    verdicts = {}
    for event_id, result in zip(events, results, strict=True):
        if isinstance(result, BaseException):
            raise result
        verdicts[event_id] = result
    return verdicts


def _describe(event: EventFacts, reader: Reader) -> dict[str, str]:
    projects = [
        {
            "project": number,
            "name": project.name,
            "goal": project.goal,
            "constraints": project.constraints,
            "environment": project.environment,
            "components": [
                {
                    "component": index,
                    "name": component.name,
                    "version": component.version,
                    "named_in_event": event.find(component) is not None,
                }
                for index, component in enumerate(project.components, start=1)
            ],
        }
        for number, project in enumerate(reader.projects, start=1)
    ]
    about = {"job": reader.job_role, "skill_level": reader.skill_level}
    return {
        "reader": json.dumps(about, ensure_ascii=False),
        "projects": json.dumps(projects, ensure_ascii=False),
    }


def _check(answer: Judgement, event: EventFacts, projects: Sequence[ProjectFacts]) -> Verdict:
    best: dict[UUID, Match] = {}
    for proposed in answer.matches:
        if not 1 <= proposed.project <= len(projects):
            continue
        project = projects[proposed.project - 1]
        match = _check_match(proposed, event, project)
        if match and (project.id not in best or match.relevance > best[project.id].relevance):
            best[project.id] = match
    known = numbers("\n".join([event.as_json(), *map(_all_text, projects)]))
    return Verdict(
        matches=sorted(best.values(), key=_strength, reverse=True),
        next_step=_usable(answer.next_step, known) or _NEXT_STEPS[event.change_type],
        judged=True,
    )


def _check_match(proposed: ProjectMatch, event: EventFacts, project: ProjectFacts) -> Match | None:
    component, sure = None, proposed.sure
    if proposed.component is not None:
        if not 1 <= proposed.component <= len(project.components):
            return None
        component = project.components[proposed.component - 1]
        if event.change_type == "release" and component.has_release(event.title):
            return None
    if sure == "clear" and (component is None or event.find(component) is None):
        sure = "likely"  # The news does not name it, so it is at least partly a guess.
    if sure == "possible" and proposed.effect == "low":
        return None

    known = numbers(f"{event.as_json()}\n{_all_text(project)}")
    impact = _usable(proposed.likely_impact, known)
    if impact is None:
        return None  # A match that cannot say what could change is not worth showing.
    doubt = _usable(proposed.uncertainty, known) or "No source has tested this in your project."
    return Match(
        project_id=project.id,
        component_id=component.id if component else None,
        reason=_usable(proposed.reason, known) or _plain_reason(project, component),
        likely_impact=impact,
        uncertainty=_HOW_SURE[sure] + doubt,
        relevance=_SURE[sure],
        effect=EFFECT[proposed.effect],
    )


def _without_model(event: EventFacts, projects: Sequence[ProjectFacts]) -> Verdict:
    matches = []
    for project in projects:
        named = [one for one in project.components if event.find(one) == "named"]
        if named:
            matches.append(
                Match(
                    project_id=project.id,
                    component_id=named[0].id,
                    reason=_plain_reason(project, named[0]),
                    likely_impact="We have not worked out what this changes for the project.",
                    uncertainty="We matched this by name only, so it may not matter to you.",
                    relevance=_BY_NAME_ONLY,
                    effect=0.0,
                )
            )
    return Verdict(matches, _NEXT_STEPS[event.change_type], judged=False)


def _plain_reason(project: ProjectFacts, component: Component | None) -> str:
    if component is None:
        return f"It may matter to your project {project.name}."
    return f"Your project {project.name} uses {component.label}."


def _strength(match: Match) -> tuple[float, float]:
    return match.relevance, match.effect


def _all_text(project: ProjectFacts) -> str:
    own = (project.name, project.goal, project.constraints, project.environment)
    return "\n".join([text for text in own if text] + [one.label for one in project.components])


def _usable(text: str, known: set[str]) -> str | None:
    """The sentence, unless it is empty, has a link or gives a number that we never gave it."""
    text = " ".join(text.split())
    return text if text and not has_address(text) and numbers(text) <= known else None
