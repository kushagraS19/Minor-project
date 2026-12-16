from datetime import date, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class AdminChartDatum(BaseModel):
    """Single labeled value used by Admin overview charts."""

    label: str
    value: float


class AdminProjectProgressDatum(BaseModel):
    """Project-level progress chart entry computed from authoritative records."""

    project_id: int
    name: str
    status: str
    overall_progress: float
    activity_count: int


class AdminOverviewResponse(BaseModel):
    """Platform-wide counts and chart datasets derived from PostgreSQL."""

    total_users: int
    total_project_managers: int
    total_site_engineers: int
    total_super_admins: int
    total_projects: int
    active_projects: int
    total_activities: int
    total_evidences: int
    total_analyses: int
    pending_manager_reviews: int
    delayed_activities: int
    users_by_role: list[AdminChartDatum]
    projects_by_status: list[AdminChartDatum]
    evidence_uploads_over_time: list[AdminChartDatum]
    analyses_by_status: list[AdminChartDatum]
    project_progress_overview: list[AdminProjectProgressDatum]


class AdminUserRef(BaseModel):
    id: int
    username: str
    email: str


class AdminProjectRef(BaseModel):
    id: int
    name: str


class AdminScheduleVersionRef(BaseModel):
    id: int
    version_number: int
    status: str
    is_current_baseline: bool
    approved_at: datetime | None = None


class AdminUserItem(BaseModel):
    id: int
    username: str
    email: str
    role: str
    created_at: datetime
    owned_projects_count: int
    assigned_projects: list[AdminProjectRef]


class AdminProjectItem(BaseModel):
    id: int
    name: str
    description: str | None = None
    location: str | None = None
    status: str
    planned_start_date: date
    planned_end_date: date
    site_latitude: float | None = None
    site_longitude: float | None = None
    geofence_radius_meters: float
    created_at: datetime
    owner: AdminUserRef
    assigned_engineers: list[AdminUserRef]
    overall_progress: float
    activity_count: int
    milestone_count: int
    evidence_count: int
    current_schedule_version: AdminScheduleVersionRef | None = None


class AdminScheduleItem(BaseModel):
    id: int
    project_id: int
    project_name: str
    version_number: int
    is_current_baseline: bool
    status: str
    original_filename: str
    file_type: str
    file_size: int
    uploaded_by: AdminUserRef | None = None
    approved_by: AdminUserRef | None = None
    created_at: datetime
    approved_at: datetime | None = None
    superseded_at: datetime | None = None
    extracted_payload: dict[str, Any]
    approved_payload: dict[str, Any] | None = None


class AdminEvidenceItem(BaseModel):
    id: int
    project_id: int
    project_name: str
    activity_id: int
    activity_name: str
    uploaded_by: AdminUserRef
    original_filename: str
    media_type: str
    mime_type: str
    file_size: int
    captured_at: datetime
    uploaded_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    gps_accuracy_meters: float | None = None
    distance_meters: float | None = None
    location_verification_status: str
    review_status: str
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    ai_processing_status: str | None = None


class AdminAnalysisItem(BaseModel):
    job_id: int
    project_id: int
    project_name: str
    activity_id: int
    activity_name: str
    evidence_id: int
    evidence_filename: str
    requested_by: AdminUserRef
    status: str
    provider_name: str
    failure_reason: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    observed_stage: str | None = None
    overall_confidence: float | None = None
    ai_estimated_progress: float | None = None
    ai_approval_status: str | None = None
    approved_progress_percentage: float | None = None
    reviewed_at: datetime | None = None
    result_payload: dict[str, Any] | None = None


class AdminProgressItem(BaseModel):
    id: int
    project_id: int
    project_name: str
    activity_id: int
    activity_name: str
    evidence_id: int | None = None
    analysis_job_id: int | None = None
    schedule_version_id: int | None = None
    source: str
    approval_status: str
    progress_percentage: float
    approved_progress_percentage: float | None = None
    confidence_score: float | None = None
    recorded_by: AdminUserRef | None = None
    reviewed_by: AdminUserRef | None = None
    recorded_at: datetime
    reviewed_at: datetime | None = None
    notes: str | None = None


class AdminDelayItem(BaseModel):
    id: int
    project_id: int
    project_name: str
    activity_id: int
    activity_name: str
    planned_start_date: date
    planned_end_date: date
    schedule_version_id: int | None = None
    variance_days: int
    status: str
    explanation: str | None = None
    assessed_at: datetime


class AdminActivityDetailItem(BaseModel):
    id: int
    name: str
    description: str | None = None
    planned_start_date: date
    planned_end_date: date
    status: str
    authoritative_progress: float
    latest_delay_status: str | None = None
    latest_variance_days: int | None = None


class AdminMilestoneDetailItem(BaseModel):
    id: int
    name: str
    planned_date: date
    actual_date: date | None = None
    status: str


class AdminProjectDetailResponse(BaseModel):
    project: AdminProjectItem
    activities: list[AdminActivityDetailItem]
    milestones: list[AdminMilestoneDetailItem]
    schedules: list[AdminScheduleItem]
    recent_evidences: list[AdminEvidenceItem]


class AdminActivityLogItem(BaseModel):
    id: int
    project_id: int
    project_name: str
    evidence_id: int
    action_type: str
    previous_review_status: str | None = None
    new_review_status: str | None = None
    notes: str | None = None
    acted_by: AdminUserRef | None = None
    created_at: datetime


class AdminPaginatedResponse(BaseModel, Generic[T]):
    total: int
    page: int
    page_size: int
    items: list[T]
    note: str | None = None
