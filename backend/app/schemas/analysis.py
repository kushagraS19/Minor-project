from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.vision import (
    ConstructionComponentType,
    ConstructionStage,
    VisionComponentObservation,
)


class AnalysisJobResponse(BaseModel):
    """Status and lifecycle details of an evidence analysis job."""

    id: int
    evidence_id: int
    project_id: int
    activity_id: int
    requested_by_id: int
    status: str
    provider_name: str
    failure_reason: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class VisionResultDataResponse(BaseModel):
    """Validated structured visual observation data stored in AnalysisResult.result."""

    analysis_job_id: int | None = Field(default=None, gt=0)
    evidence_id: int | None = Field(default=None, gt=0)
    provider_name: str | None = Field(default=None, min_length=1)
    model_name: str | None = Field(default=None, min_length=1)
    media_type: Literal["photo", "video"] | None = None
    scene_description: str = Field(..., min_length=1)
    observed_stage: ConstructionStage
    components: list[VisionComponentObservation]
    visibility_limitations: list[str] = Field(default_factory=list)
    missing_visual_evidence: list[str] = Field(default_factory=list)
    overall_confidence: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    cannot_assess_reason: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    frame_timestamps_seconds: list[float | None] = Field(default_factory=list)


class ComponentProgressEstimateResponse(BaseModel):
    """Validated deterministic component-level estimate and assessability details."""

    component_type: ConstructionComponentType
    assessability_status: Literal[
        "observed_and_assessable",
        "partially_assessable",
        "not_assessable",
        "not_visible",
    ]
    estimated_progress: float | None = Field(
        default=None, ge=0.0, le=100.0, allow_inf_nan=False
    )
    weight: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    effective_weight: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    model_confidence: float | None = Field(
        default=None, ge=0.0, le=1.0, allow_inf_nan=False
    )
    matched_rule: str = Field(..., min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)
    visibility_limitations: list[str] = Field(default_factory=list)


class ProgressAggregationDiagnosticsResponse(BaseModel):
    """Validated persisted deterministic aggregation breakdown and diagnostics."""

    status: Literal["estimated", "insufficient_evidence", "aggregation_failed"]
    observed_stage: ConstructionStage | None = None
    estimated_progress: float | None = Field(
        default=None, ge=0.0, le=100.0, allow_inf_nan=False
    )
    model_confidence: float | None = Field(
        default=None, ge=0.0, le=1.0, allow_inf_nan=False
    )
    observed_weight_ratio: float | None = Field(
        default=None, ge=0.0, le=1.0, allow_inf_nan=False
    )
    effective_coverage_ratio: float | None = Field(
        default=None, ge=0.0, le=1.0, allow_inf_nan=False
    )
    missing_or_unassessable_weight_ratio: float | None = Field(
        default=None, ge=0.0, le=1.0, allow_inf_nan=False
    )
    assessable_component_count: int | None = Field(default=None, ge=0)
    remaining_work_estimate: str | None = None
    uncertainty_notes: list[str] = Field(default_factory=list)
    insufficiency_reasons: list[str] = Field(default_factory=list)
    calculation_summary: str | None = None
    progress_record_id: int | None = Field(default=None, gt=0)
    component_estimates: list[ComponentProgressEstimateResponse] = Field(
        default_factory=list
    )
    error: str | None = None

    @model_validator(mode="after")
    def validate_status_specific_fields(
        self,
    ) -> "ProgressAggregationDiagnosticsResponse":
        if self.status == "estimated":
            if (
                self.estimated_progress is None
                or self.observed_stage is None
                or self.model_confidence is None
                or self.observed_weight_ratio is None
                or self.effective_coverage_ratio is None
                or self.missing_or_unassessable_weight_ratio is None
                or self.assessable_component_count is None
                or not (self.calculation_summary or "").strip()
            ):
                raise ValueError(
                    "Estimated aggregation diagnostics are missing required metrics."
                )
        elif self.status == "insufficient_evidence":
            if self.estimated_progress is not None:
                raise ValueError(
                    "insufficient_evidence must not carry an estimated_progress value."
                )
            if (
                self.observed_stage is None
                or self.model_confidence is None
                or self.observed_weight_ratio is None
                or self.effective_coverage_ratio is None
                or self.missing_or_unassessable_weight_ratio is None
                or self.assessable_component_count is None
                or not (self.calculation_summary or "").strip()
                or not self.insufficiency_reasons
            ):
                raise ValueError(
                    "Insufficient-evidence diagnostics are missing required reasons or metrics."
                )
        elif self.status == "aggregation_failed":
            if not (self.error or "").strip():
                raise ValueError("Aggregation failure record must include a safe error note.")
        return self


class AnalysisResultResponse(BaseModel):
    """Persisted vision analysis result with validated observations and aggregation diagnostics."""

    id: int
    project_id: int
    activity_id: int | None
    analysis_job_id: int | None = None
    evidence_id: int | None = None
    analysis_type: str
    confidence: float | None
    model_version: str | None
    created_at: datetime
    result: VisionResultDataResponse
    progress_aggregation: ProgressAggregationDiagnosticsResponse | None = None
    has_aggregation_diagnostics: bool = False
