from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProjectCreateRequest(BaseModel):
    """Request body for creating a construction project."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    location: str | None = Field(default=None, max_length=255)
    planned_start_date: date
    planned_end_date: date
    site_latitude: float | None = Field(
        default=None, ge=-90.0, le=90.0, allow_inf_nan=False
    )
    site_longitude: float | None = Field(
        default=None, ge=-180.0, le=180.0, allow_inf_nan=False
    )
    geofence_radius_meters: float = Field(default=100.0, gt=0.0, allow_inf_nan=False)

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        """Trim project name and reject whitespace-only names."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates_and_coordinates(self):
        """Ensure end date is valid and site coordinates are provided as a pair."""
        if self.planned_end_date < self.planned_start_date:
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        has_lat = self.site_latitude is not None
        has_lon = self.site_longitude is not None
        if has_lat != has_lon:
            raise ValueError("Both site_latitude and site_longitude must be provided together.")
        return self


class ProjectUpdateRequest(BaseModel):
    """Partial update body for editable fields on an owned construction project."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    location: str | None = Field(default=None, max_length=255)
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    status: str | None = Field(default=None, min_length=1, max_length=50)
    site_latitude: float | None = Field(
        default=None, ge=-90.0, le=90.0, allow_inf_nan=False
    )
    site_longitude: float | None = Field(
        default=None, ge=-180.0, le=180.0, allow_inf_nan=False
    )
    geofence_radius_meters: float | None = Field(
        default=None, gt=0.0, allow_inf_nan=False
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str | None) -> str | None:
        """Trim updated project name and reject whitespace-only names."""
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status_not_blank(cls, value: str | None) -> str | None:
        """Trim updated project status and reject whitespace-only values."""
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project status cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_non_nullable_and_pairs(self):
        """Ensure non-nullable fields are not cleared and paired values remain valid."""
        non_nullable = (
            "name",
            "planned_start_date",
            "planned_end_date",
            "status",
            "geofence_radius_meters",
        )
        for field_name in non_nullable:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        if (
            self.planned_start_date is not None
            and self.planned_end_date is not None
            and self.planned_end_date < self.planned_start_date
        ):
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        lat_set = "site_latitude" in self.model_fields_set
        lon_set = "site_longitude" in self.model_fields_set
        if lat_set and lon_set and (self.site_latitude is None) != (self.site_longitude is None):
            raise ValueError(
                "Both site_latitude and site_longitude must be set together or cleared together."
            )
        return self


class ProjectLocationUpdateRequest(BaseModel):
    """Request body for configuring or updating a project's site coordinates."""

    location: str | None = Field(default=None, max_length=255)
    site_latitude: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    site_longitude: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)
    geofence_radius_meters: float | None = Field(
        default=None, gt=0.0, allow_inf_nan=False
    )


class ProjectResponse(BaseModel):
    """Project details returned by project endpoints."""

    id: int
    name: str
    description: str | None
    location: str | None
    site_latitude: float | None
    site_longitude: float | None
    geofence_radius_meters: float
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


class AssignedEngineerResponse(BaseModel):
    """Non-sensitive engineer summary included in project assignment listings."""

    id: int
    username: str
    email: str
    role: str

    model_config = ConfigDict(from_attributes=True)


class ProjectAssignmentDetailResponse(BaseModel):
    """Project assignment record including non-sensitive engineer information."""

    id: int
    project_id: int
    engineer_id: int
    assigned_at: datetime
    engineer: AssignedEngineerResponse

    model_config = ConfigDict(from_attributes=True)
