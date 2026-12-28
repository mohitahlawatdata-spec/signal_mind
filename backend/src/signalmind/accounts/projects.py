"""The projects that a person describes, so a brief can say what a change means for them."""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select

from signalmind.accounts.auth import OwnWorkspace, SignedIn
from signalmind.accounts.tables import Project, ProjectComponent
from signalmind.db import WorkspaceSession

router = APIRouter(prefix="/projects", tags=["projects"])

MAX_PROJECTS = 20
NO_NUL = r"^[^\x00]*$"  # PostgreSQL text cannot hold a NUL character.

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=NO_NUL)
]
Paragraph = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=NO_NUL)
]
Notes = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=2000, pattern=NO_NUL),
    AfterValidator(lambda text: text or None),
]


class Component(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    version: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, max_length=60, pattern=NO_NUL),
            AfterValidator(lambda text: text or None),
        ]
        | None
    ) = None


def _no_repeats(components: list[Component]) -> list[Component]:
    names = [component.name.lower() for component in components]
    if len(set(names)) < len(names):
        raise ValueError("two components have the same name")
    return components


class ProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    goal: Paragraph
    constraints: Notes | None = None
    environment: Notes | None = None
    components: Annotated[list[Component], Field(max_length=50), AfterValidator(_no_repeats)] = []


class ProjectOut(BaseModel):
    id: UUID
    name: str
    goal: str
    constraints: str | None
    environment: str | None
    components: list[Component]


@router.get("")
async def list_projects(user: SignedIn, session: OwnWorkspace) -> list[ProjectOut]:
    projects = (
        await session.scalars(
            select(Project).where(Project.archived_at.is_(None)).order_by(Project.created_at)
        )
    ).all()
    components = (
        await session.scalars(select(ProjectComponent).order_by(func.lower(ProjectComponent.name)))
    ).all()
    return [_show(project, components) for project in projects]


@router.post("", status_code=201)
async def create_project(new: ProjectIn, user: SignedIn, session: OwnWorkspace) -> ProjectOut:
    count = await session.scalar(select(func.count()).select_from(Project))
    if (count or 0) >= MAX_PROJECTS:
        raise HTTPException(409, f"You can have {MAX_PROJECTS} projects. Delete one first.")
    project = Project(name=new.name, goal=new.goal)
    session.add(project)
    return await _save(session, project, new)


@router.get("/{project_id}")
async def read_project(project_id: UUID, user: SignedIn, session: OwnWorkspace) -> ProjectOut:
    project = await _find(session, project_id)
    return _show(project, await _components(session, project))


@router.put("/{project_id}")
async def change_project(
    project_id: UUID, change: ProjectIn, user: SignedIn, session: OwnWorkspace
) -> ProjectOut:
    return await _save(session, await _find(session, project_id, lock=True), change)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    """Delete a project with its components and the matches found for it."""
    await session.delete(await _find(session, project_id))


async def _find(session: WorkspaceSession, project_id: UUID, *, lock: bool = False) -> Project:
    # Row-level security hides other workspaces' projects, so theirs is "not found" too.
    project = await session.get(Project, project_id, with_for_update=lock)
    if project is None:
        raise HTTPException(404, "There is no such project.")
    return project


async def _components(session: WorkspaceSession, project: Project) -> Sequence[ProjectComponent]:
    rows = await session.scalars(
        select(ProjectComponent)
        .where(ProjectComponent.project_id == project.id)
        .order_by(func.lower(ProjectComponent.name))
    )
    return rows.all()


async def _save(session: WorkspaceSession, project: Project, change: ProjectIn) -> ProjectOut:
    project.name = change.name
    project.goal = change.goal
    project.constraints = change.constraints
    project.environment = change.environment
    await session.flush()

    # Keep the row of a component that stays: past matches refer to its ID.
    wanted = {component.name.lower(): component for component in change.components}
    for row in await _components(session, project):
        component = wanted.pop(row.name.lower(), None)
        if component is None:
            await session.delete(row)
        else:
            row.name, row.version = component.name, component.version
    await session.flush()
    session.add_all(
        ProjectComponent(project_id=project.id, name=component.name, version=component.version)
        for component in wanted.values()
    )
    await session.flush()
    return _show(project, await _components(session, project))


def _show(project: Project, components: Sequence[ProjectComponent]) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        goal=project.goal,
        constraints=project.constraints,
        environment=project.environment,
        components=[
            Component(name=component.name, version=component.version)
            for component in components
            if component.project_id == project.id
        ],
    )
