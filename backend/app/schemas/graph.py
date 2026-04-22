import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class GraphNodeResponse(BaseModel):
    """API response shape for a single graph node.

    A graph node is created for every content item that completes the AI pipeline.
    It stores the processed summary, extracted entities, action type, and
    both content and intent vector embeddings.

    edge_count is the number of edges connected to this node.
    neighbours is populated only on single-node GET requests.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    content_item_id: uuid.UUID
    summary: str | None
    entities: dict | None  # JSON: {topics, tools, people, frameworks, domains}
    action_type: str | None  # READ | EXPERIMENT | IMPLEMENT | SHARE
    edge_count: int = 0
    created_at: datetime


class GraphEdgeResponse(BaseModel):
    """API response shape for a single graph edge.

    edge_type values: semantic | shared_concept | shared_tag | shared_project
    weight is the confidence score (0.0–1.0) — higher = stronger connection.
    shared_entity is populated for shared_concept edges (the entity name).
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    source_node_id: uuid.UUID
    target_node_id: uuid.UUID
    edge_type: str
    weight: float
    shared_entity: str | None
    created_at: datetime


class GraphSearchRequest(BaseModel):
    """Request body for vector similarity search over graph nodes.

    query is embedded with the same model as content (text-embedding-3-small, 1536d).
    top_k controls how many results to return (default 10, max 50).
    threshold is the minimum cosine similarity score (default 0.75).
    """

    query: str
    top_k: int = 10
    threshold: float = 0.75
    project_id: uuid.UUID | None = None
    action_type: str | None = None
