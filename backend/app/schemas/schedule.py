from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator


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
    planned_end_date: date | None = None
    duration_days: int | None = Field(default=None, ge=1)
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
        if self.planned_end_date is None and self.duration_days is None:
            raise ValueError("Provide planned_end_date or duration_days.")
        if self.planned_end_date is None and self.duration_days is not None:
            self.planned_end_date = self.planned_start_date + timedelta(
                days=self.duration_days - 1
            )
        if self.planned_end_date < self.planned_start_date:
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        if self.duration_days is not None:
            computed = (self.planned_end_date - self.planned_start_date).days + 1
            if computed != self.duration_days:
                raise ValueError(
                    "duration_days must match inclusive days between planned_start_date and planned_end_date."
                )
        return self


class ActivityUpdateRequest(BaseModel):
    """Request body for updating an existing activity."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    duration_days: int | None = Field(default=None, ge=1)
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
        if (
            self.planned_start_date is not None
            and self.planned_end_date is not None
            and self.duration_days is not None
        ):
            computed = (self.planned_end_date - self.planned_start_date).days + 1
            if computed != self.duration_days:
                raise ValueError(
                    "duration_days must match inclusive days between planned_start_date and planned_end_date."
                )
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

    @computed_field
    @property
    def duration_days(self) -> int:
        return (self.planned_end_date - self.planned_start_date).days + 1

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


class ActivityComparisonItem(BaseModel):
    """Planned vs actual progress and delay breakdown for one scheduled activity."""

    activity_id: int
    name: str
    description: str | None
    planned_start_date: date
    planned_end_date: date
    duration_days: int
    activity_status: str
    expected_progress: float
    actual_progress: float
    progress_source: str
    manager_confirmed_progress: float | None = None
    ai_estimated_progress: float | None = None
    ai_approval_status: str | None = None
    ai_confidence: float | None = None
    progress_gap: float
    variance_days: int
    comparison_status: str
    evidence_count: int
    analysis_count: int
    explanation: str


class ExtractedActivityDraft(BaseModel):
    """Editable planned construction activity extracted from an uploaded schedule."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    planned_start_date: date
    planned_end_date: date | None = None
    duration_days: int | None = Field(default=None, ge=1)
    status: str = Field(default="not_started", min_length=1, max_length=50)

    @field_validator("name", "status")
    @classmethod
    def validate_required_strings(cls, value: str) -> str:
        return _clean_required_text(value, "Field")

    @model_validator(mode="after")
    def normalize_dates_and_duration(self):
        if self.planned_end_date is None and self.duration_days is None:
            raise ValueError("Provide planned_end_date or duration_days.")
        if self.planned_end_date is None and self.duration_days is not None:
            self.planned_end_date = self.planned_start_date + timedelta(
                days=self.duration_days - 1
            )
        if self.planned_end_date < self.planned_start_date:
            raise ValueError("planned_end_date cannot be earlier than planned_start_date.")
        self.duration_days = (self.planned_end_date - self.planned_start_date).days + 1
        return self


class ExtractedMilestoneDraft(BaseModel):
    """Editable milestone extracted from an uploaded schedule."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    planned_date: date
    status: str = Field(default="pending", min_length=1, max_length=50)

    @field_validator("name", "status")
    @classmethod
    def validate_required_strings(cls, value: str) -> str:
        return _clean_required_text(value, "Field")


class ScheduleExtractedPayload(BaseModel):
    """Structured schedule extraction preview stored before manager confirmation."""

    activities: list[ExtractedActivityDraft] = Field(default_factory=list)
    milestones: list[ExtractedMilestoneDraft] = Field(default_factory=list)
    extraction_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ScheduleUploadDraftUpdateRequest(BaseModel):
    """Manager edits to an unapproved schedule extraction preview."""

    activities: list[ExtractedActivityDraft] = Field(default_factory=list)
    milestones: list[ExtractedMilestoneDraft] = Field(default_factory=list)
    extraction_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ScheduleUploadApproveRequest(BaseModel):
    """Manager confirmation payload saving approved activities and milestones as baseline."""

    activities: list[ExtractedActivityDraft] = Field(..., min_length=1)
    milestones: list[ExtractedMilestoneDraft] = Field(default_factory=list)
    replace_existing_baseline: bool = True


class ScheduleUploadResponse(BaseModel):
    """Metadata, version tracking, preview draft, and approval state for an uploaded schedule."""

    id: int
    project_id: int
    version_number: int = 1
    is_current_baseline: bool = False
    uploaded_by_id: int | None
    approved_by_id: int | None
    original_filename: str
    file_type: str
    mime_type: str
    file_size: int
    status: str
    extracted_payload: ScheduleExtractedPayload
    approved_payload: ScheduleExtractedPayload | None = None
    provider_name: str | None = None
    model_name: str | None = None
    error_message: str | None = None
    created_at: datetime
    approved_at: datetime | None = None
    superseded_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ScheduleActivityDiffItem(BaseModel):
    """Comparison row for one activity between two schedule versions."""

    name: str
    change_type: str
    baseline_start_date: date | None = None
    baseline_end_date: date | None = None
    baseline_duration_days: int | None = None
    target_start_date: date | None = None
    target_end_date: date | None = None
    target_duration_days: int | None = None
    duration_delta_days: int | None = None


class ScheduleMilestoneDiffItem(BaseModel):
    """Comparison row for one milestone between two schedule versions."""

    name: str
    change_type: str
    baseline_date: date | None = None
    target_date: date | None = None


class ScheduleVersionComparisonResponse(BaseModel):
    """Structured diff comparing two schedule versions for the same project."""

    project_id: int
    base_version: ScheduleUploadResponse
    target_version: ScheduleUploadResponse
    added_activities: int
    removed_activities: int
    modified_activities: int
    unchanged_activities: int
    activity_diffs: list[ScheduleActivityDiffItem]
    milestone_diffs: list[ScheduleMilestoneDiffItem]


class ProjectScheduleComparisonResponse(BaseModel):
    """Project-wide planned vs actual progress and delay summary."""

    project_id: int
    evaluation_date: date
    total_activities: int
    completed_activities: int
    on_track_activities: int
    at_risk_activities: int
    delayed_activities: int
    not_yet_due_activities: int
    overall_planned_progress: float
    overall_actual_progress: float
    overall_progress_gap: float
    max_delay_days: int
    total_milestones: int
    completed_milestones: int
    overdue_milestones: int
    baseline_approved: bool = False
    current_baseline_version: ScheduleUploadResponse | None = None
    latest_schedule_upload: ScheduleUploadResponse | None = None
    activities: list[ActivityComparisonItem]
