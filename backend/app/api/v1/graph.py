import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import CurrentUser, DbSession
from app.schemas.common import ListResponse, StandardResponse
from app.schemas.graph import GraphEdgeResponse, GraphNodeResponse, GraphSearchRequest

router = APIRouter(tags=["graph"])


@router.get("/nodes", response_model=ListResponse[GraphNodeResponse])
async def list_graph_nodes(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    project_id: uuid.UUID | None = Query(None),
    action_type: str | None = Query(None, description="READ|EXPERIMENT|IMPLEMENT|SHARE"),
    date_from: datetime | None = Query(None),
    date_to: datetime | None = Query(None),
) -> ListResponse[GraphNodeResponse]:
    """List graph nodes for the current user with optional filters.

    For graphs with 500+ nodes, use cursor-based pagination via the page parameter.
    Results are sorted by created_at descending.
    All results are strictly scoped to the authenticated user.

    Requires: Bearer JWT.
    Returns: Paginated list of graph nodes.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 3 (Knowledge Graph)")


@router.get("/nodes/{node_id}", response_model=StandardResponse[GraphNodeResponse])
async def get_graph_node(
    node_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[GraphNodeResponse]:
    """Fetch a single graph node with its direct neighbours.

    The response includes the node's edges and up to 10 directly connected nodes.
    Returns 404 if the node does not exist.
    Returns 403 if the node belongs to another user.

    Requires: Bearer JWT.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 3 (Knowledge Graph)")


@router.get("/edges", response_model=ListResponse[GraphEdgeResponse])
async def list_graph_edges(
    current_user: CurrentUser,
    db: DbSession,
    source_node_id: uuid.UUID | None = Query(None),
    target_node_id: uuid.UUID | None = Query(None),
    edge_type: str | None = Query(None, description="semantic|shared_concept|shared_tag|shared_project"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> ListResponse[GraphEdgeResponse]:
    """List graph edges with optional source/target/type filters.

    All results are strictly scoped to the authenticated user.

    Requires: Bearer JWT.
    Returns: Paginated list of graph edges.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 3 (Knowledge Graph)")


@router.post("/search", response_model=ListResponse[GraphNodeResponse])
async def search_graph(
    request: GraphSearchRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> ListResponse[GraphNodeResponse]:
    """Vector similarity search over graph nodes using a natural language query.

    The query is embedded using text-embedding-3-small (1536d) and compared
    against content_embedding using cosine similarity via pgvector HNSW index.
    Results are ranked by similarity score descending.

    Requires: Bearer JWT.
    Returns: Top-k most similar graph nodes above the threshold.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 3 (Knowledge Graph)")
