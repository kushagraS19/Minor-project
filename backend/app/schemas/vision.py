from enum import Enum

from pydantic import BaseModel, Field, field_validator


class ConstructionComponentType(str, Enum):
    """Approved construction component classes recognized by SiteSightAI vision."""

    FOUNDATIONS = "Foundations"
    COLUMNS = "Columns"
    BEAMS = "Beams"
    SLABS = "Slabs"
    BRICKWORK = "Brickwork"
    PLASTERING = "Plastering"
    FINISHING = "Finishing"


APPROVED_COMPONENT_NAMES = tuple(item.value for item in ConstructionComponentType)


class ConstructionStage(str, Enum):
    """High-level construction stages observable in site evidence."""

    SITE_PREPARATION = "site_preparation"
    FOUNDATION = "foundation"
    SUBSTRUCTURE = "substructure"
    SUPERSTRUCTURE = "superstructure"
    MASONRY = "masonry"
    PLASTERING = "plastering"
    FINISHING = "finishing"
    INDETERMINATE = "indeterminate"


class VisionFrameInput(BaseModel):
    """Preprocessed construction image or video keyframe passed to a vision provider."""

    frame_ref: str = Field(..., min_length=1)
    mime_type: str = Field(..., min_length=1)
    image_bytes: bytes = Field(..., min_length=1, repr=False)
    evidence_id: int | None = Field(default=None, gt=0)
    timestamp_seconds: float | None = Field(default=None, ge=0.0)
    quality_warnings: list[str] = Field(default_factory=list)

    @field_validator("frame_ref", "mime_type")
    @classmethod
    def validate_non_blank_strings(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class VisionAnalysisRequest(BaseModel):
    """Provider-independent input contract for construction scene vision inspection."""

    project_id: int = Field(..., gt=0)
    activity_id: int | None = Field(default=None, gt=0)
    evidence_id: int | None = Field(default=None, gt=0)
    construction_type: str = Field(..., min_length=1)
    activity_name: str | None = None
    schedule_context: str | None = None
    frames: list[VisionFrameInput] = Field(..., min_length=1)

    @field_validator("construction_type")
    @classmethod
    def validate_construction_type(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("construction_type cannot be blank.")
        return cleaned


class VisionComponentObservation(BaseModel):
    """Structured observation for one approved construction component."""

    component_type: ConstructionComponentType
    assessable: bool
    visual_observation: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    evidence_refs: list[str] = Field(default_factory=list)
    visibility_limitations: list[str] = Field(default_factory=list)

    @field_validator("visual_observation")
    @classmethod
    def validate_observation_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("visual_observation cannot be blank.")
        return cleaned

    @field_validator("evidence_refs", "visibility_limitations")
    @classmethod
    def validate_string_items(cls, items: list[str]) -> list[str]:
        cleaned_items: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("Expected string items.")
            cleaned = item.strip()
            if not cleaned:
                raise ValueError("List items cannot be blank.")
            cleaned_items.append(cleaned)
        return cleaned_items


class VisionObservationPayload(BaseModel):
    """Validated structured visual analysis output (no invented progress percentages)."""

    scene_description: str = Field(..., min_length=1)
    observed_stage: ConstructionStage
    components: list[VisionComponentObservation]
    visibility_limitations: list[str]
    missing_visual_evidence: list[str]
    overall_confidence: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    cannot_assess_reason: str | None = None

    @field_validator("scene_description")
    @classmethod
    def validate_scene_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("scene_description cannot be blank.")
        return cleaned

    @field_validator("visibility_limitations", "missing_visual_evidence")
    @classmethod
    def validate_note_lists(cls, items: list[str]) -> list[str]:
        cleaned_items: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("Expected string items.")
            cleaned = item.strip()
            if not cleaned:
                raise ValueError("List items cannot be blank.")
            cleaned_items.append(cleaned)
        return cleaned_items


class VisionProviderResponse(BaseModel):
    """Predictable response envelope returned by any BaseVisionProvider."""

    success: bool
    provider_name: str
    model_name: str
    observation: VisionObservationPayload | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    frame_timestamps_seconds: list[float | None] = Field(default_factory=list)
    error_message: str | None = None
