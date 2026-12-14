from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProjectCreateRequest(BaseModel):
    """Request body for creating a construction project."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    location: str | None = Field(default=None, max_length=255)
    planned_start_date: date
    planned_end_date: date

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        """Trim project name and reject whitespace-only names."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates(self):
        """Ensure planned_end_date is not earlier than planned_start_date."""
        if self.planned_end_date < self.planned_start_date:
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        return self


class ProjectResponse(BaseModel):
    """Project details returned by project endpoints."""

    id: int
    name: str
    description: str | None
    location: str | None
    planned_start_date: date
    planned_end_date: date
    status: str
    created_by_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectAssignmentCreateRequest(BaseModel):
    """Request body for assigning a site engineer to a project."""

    engineer_id: int = Field(..., gt=0)


class ProjectAssignmentResponse(BaseModel):
    """Project assignment record returned after assigning an engineer."""

    id: int
    project_id: int
    engineer_id: int
    assigned_at: datetime

    model_config = ConfigDict(from_attributes=True)
