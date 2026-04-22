import uuid

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import CurrentUser, DbSession
from app.schemas.common import ListResponse, StandardResponse
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate

router = APIRouter(tags=["projects"])


@router.post("", response_model=StandardResponse[ProjectResponse], status_code=201)
async def create_project(
    project: ProjectCreate,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ProjectResponse]:
    """Create a new project.

    If a description is provided, a vector embedding is generated asynchronously
    (text-embedding-3-small, 1536d) and stored in description_embedding for use
    in the resurface engine's project matching.

    Requires: Bearer JWT.
    Returns: 201 Created with the new project.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 8 (Projects Engine)")


@router.get("", response_model=ListResponse[ProjectResponse])
async def list_projects(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None, description="Filter by status: active|paused|done"),
) -> ListResponse[ProjectResponse]:
    """List all projects for the current user, paginated.

    Results are sorted by last activity descending.
    All results are strictly scoped to the authenticated user.

    Requires: Bearer JWT.
    Returns: Paginated list of projects.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 8 (Projects Engine)")


@router.get("/{project_id}", response_model=StandardResponse[ProjectResponse])
async def get_project(
    project_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ProjectResponse]:
    """Fetch a single project by ID.

    Returns 404 if the project does not exist.
    Returns 403 if the project belongs to another user.

    Requires: Bearer JWT.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 8 (Projects Engine)")


@router.patch("/{project_id}", response_model=StandardResponse[ProjectResponse])
async def update_project(
    project_id: uuid.UUID,
    update: ProjectUpdate,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ProjectResponse]:
    """Update project fields: name, description, status.

    If description changes, description_embedding is regenerated asynchronously
    to keep the resurface engine's project matching up to date.
    Only fields present in the request body are modified (partial update).

    Requires: Bearer JWT.
    Returns: Updated project.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 8 (Projects Engine)")


@router.delete("/{project_id}", response_model=StandardResponse[dict])
async def delete_project(
    project_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[dict]:
    """Soft-delete a project. Associated content items and conversations are preserved.

    Requires: Bearer JWT.
    Returns: 200 with empty data on success.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 8 (Projects Engine)")
