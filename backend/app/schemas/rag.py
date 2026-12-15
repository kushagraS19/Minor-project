from pydantic import BaseModel, ConfigDict


class RagSynchronizeResponse(BaseModel):
    """Summary counts returned after synchronizing a project's RAG documents."""

    project_id: int
    total_documents: int
    created: int
    updated: int
    skipped: int
    deleted: int

    model_config = ConfigDict(from_attributes=True)
