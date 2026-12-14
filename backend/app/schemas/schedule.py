from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _clean_required_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be blank.")
    return cleaned


class ActivityCreateRequest(BaseModel):
    """Request body for creating an activity inside a project."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    planned_start_date: date
    planned_end_date: date
    progress: float = Field(default=0.0, ge=0.0, le=100.0, allow_inf_nan=False)
    status: str = Field(default="not_started", min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required_text(value, "Activity name")

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return _clean_required_text(value, "Activity status")

    @model_validator(mode="after")
    def validate_dates(self):
        if self.planned_end_date < self.planned_start_date:
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        return self


class ActivityUpdateRequest(BaseModel):
    """Request body for updating an existing activity."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    progress: float | None = Field(default=None, ge=0.0, le=100.0, allow_inf_nan=False)
    status: str | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required_text(value, "Activity name")

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required_text(value, "Activity status")

    @model_validator(mode="after")
    def validate_non_null_and_dates(self):
        non_nullable = ("name", "planned_start_date", "planned_end_date", "progress", "status")
        for field_name in non_nullable:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        if (
            self.planned_start_date is not None
            and self.planned_end_date is not None
            and self.planned_end_date < self.planned_start_date
        ):
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        return self


class ActivityResponse(BaseModel):
    """Activity details returned by schedule endpoints."""

    id: int
    project_id: int
    name: str
    description: str | None
    planned_start_date: date
    planned_end_date: date
    progress: float
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MilestoneCreateRequest(BaseModel):
    """Request body for creating a project milestone."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    planned_date: date
    actual_date: date | None = None
    status: str = Field(default="pending", min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_required_text(value, "Milestone name")

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return _clean_required_text(value, "Milestone status")


class MilestoneUpdateRequest(BaseModel):
    """Request body for updating an existing project milestone."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    planned_date: date | None = None
    actual_date: date | None = None
    status: str | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required_text(value, "Milestone name")

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required_text(value, "Milestone status")

    @model_validator(mode="after")
    def validate_non_null_fields(self):
        for field_name in ("name", "planned_date", "status"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class MilestoneResponse(BaseModel):
    """Milestone details returned by schedule endpoints."""

    id: int
    project_id: int
    name: str
    description: str | None
    planned_date: date
    actual_date: date | None
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
