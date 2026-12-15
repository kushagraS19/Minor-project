from dataclasses import dataclass, field
from enum import Enum
import math

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.progress_record import ProgressRecord
from app.schemas.progress import ProgressSource
from app.schemas.vision import (
    ConstructionComponentType,
    ConstructionStage,
    VisionComponentObservation,
    VisionObservationPayload,
)
from app.services.analysis_service import AnalysisJobNotFoundError, VISION_ANALYSIS_TYPE
from app.services.progress_service import (
    InvalidAnalysisProgressError,
    create_ai_progress_record,
)

# Default proposed component weights for an RCC residential/commercial building (sum = 1.00).
# Structural elements (Foundations, Columns, Beams, Slabs = 0.60) reflect primary load-path
# milestones; enclosure and finishes (Brickwork, Plastering, Finishing = 0.40) reflect follow-on phases.
DEFAULT_RCC_COMPONENT_WEIGHTS: dict[ConstructionComponentType, float] = {
    ConstructionComponentType.FOUNDATIONS: 0.15,
    ConstructionComponentType.COLUMNS: 0.15,
    ConstructionComponentType.BEAMS: 0.12,
    ConstructionComponentType.SLABS: 0.18,
    ConstructionComponentType.BRICKWORK: 0.15,
    ConstructionComponentType.PLASTERING: 0.12,
    ConstructionComponentType.FINISHING: 0.13,
}

# Conservative stage baseline anchors (%) and whole-building caps (%) for RCC buildings.
# Caps prevent early/mid-stage structural observations from inflating whole-building completion.
DEFAULT_STAGE_ANCHOR_PROGRESS: dict[ConstructionStage, float | None] = {
    ConstructionStage.SITE_PREPARATION: 5.0,
    ConstructionStage.FOUNDATION: 25.0,
    ConstructionStage.SUBSTRUCTURE: 40.0,
    ConstructionStage.SUPERSTRUCTURE: 55.0,
    ConstructionStage.MASONRY: 65.0,
    ConstructionStage.PLASTERING: 80.0,
    ConstructionStage.FINISHING: 90.0,
    ConstructionStage.INDETERMINATE: None,
}

DEFAULT_STAGE_CEILING_PROGRESS: dict[ConstructionStage, float] = {
    ConstructionStage.SITE_PREPARATION: 15.0,
    ConstructionStage.FOUNDATION: 30.0,
    ConstructionStage.SUBSTRUCTURE: 45.0,
    ConstructionStage.SUPERSTRUCTURE: 65.0,
    ConstructionStage.MASONRY: 78.0,
    ConstructionStage.PLASTERING: 88.0,
    ConstructionStage.FINISHING: 95.0,
    ConstructionStage.INDETERMINATE: 0.0,
}

# Ordered deterministic condition rules matched against objective visual_observation text.
# Intentionally conservative: visual inspection alone caps at 95% (100% requires manager sign-off).
CONDITION_PROGRESS_RULES: tuple[tuple[str, tuple[str, ...], float], ...] = (
    ("unstarted_cues", ("not started", "no work started", "unexcavated", "clear ground"), 0.0),
    ("cured_or_complete_cues", ("cured", "deshuttered", "stripped", "completed", "finished"), 95.0),
    ("poured_or_erected_cues", ("poured", "cast", "laid", "plastered", "brickwork wall", "masonry complete"), 80.0),
    ("formwork_or_shuttering_cues", ("formwork", "shuttering", "scaffolding"), 55.0),
    ("rebar_or_prep_cues", ("rebar", "reinforcement", "steel cage", "tie wire", "starter bar"), 35.0),
    ("early_prep_cues", ("excavat", "layout", "marking", "lean concrete", "pcc", "blinding"), 20.0),
    ("generic_partial_cues", ("partial", "ongoing", "in progress", "underway"), 50.0),
)


class AnalysisResultNotFoundError(Exception):
    """Raised when the specified AnalysisResult record does not exist."""


class ComponentAssessabilityStatus(str, Enum):
    """Distinguishes visibility and assessability states for each approved component."""

    OBSERVED_AND_ASSESSABLE = "observed_and_assessable"
    PARTIALLY_ASSESSABLE = "partially_assessable"
    NOT_ASSESSABLE = "not_assessable"
    NOT_VISIBLE = "not_visible"


class AggregationStatus(str, Enum):
    """Overall deterministic estimation outcome."""

    ESTIMATED = "estimated"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclass(frozen=True)
class ProgressAggregationConfig:
    """Configurable thresholds and weights for deterministic progress aggregation."""

    component_weights: dict[ConstructionComponentType, float] = field(
        default_factory=lambda: dict(DEFAULT_RCC_COMPONENT_WEIGHTS)
    )
    stage_anchor_progress: dict[ConstructionStage, float | None] = field(
        default_factory=lambda: dict(DEFAULT_STAGE_ANCHOR_PROGRESS)
    )
    stage_ceiling_progress: dict[ConstructionStage, float] = field(
        default_factory=lambda: dict(DEFAULT_STAGE_CEILING_PROGRESS)
    )
    min_overall_confidence: float = 0.50
    min_component_confidence: float = 0.35
    full_assessability_confidence: float = 0.65
    partial_assessability_weight_factor: float = 0.50
    min_assessable_components_building: int = 4
    min_effective_coverage_ratio: float = 0.60
    single_photo_max_building_progress: float = 85.0
    bare_detection_max_progress: float = 45.0


@dataclass(frozen=True)
class ComponentProgressEstimate:
    """Deterministic component-level progress assessment derived from visual observations."""

    component_type: ConstructionComponentType
    assessability_status: ComponentAssessabilityStatus
    estimated_progress: float | None
    weight: float
    effective_weight: float
    model_confidence: float | None
    matched_rule: str
    evidence_refs: list[str]
    visibility_limitations: list[str]


@dataclass(frozen=True)
class ActivityProgressAggregation:
    """Reproducible activity-level progress result preserving confidence and uncertainty."""

    status: AggregationStatus
    observed_stage: ConstructionStage
    estimated_progress: float | None
    model_confidence: float
    observed_weight_ratio: float
    effective_coverage_ratio: float
    missing_or_unassessable_weight_ratio: float
    assessable_component_count: int
    component_estimates: list[ComponentProgressEstimate]
    remaining_work_estimate: str | None
    uncertainty_notes: list[str]
    insufficiency_reasons: list[str]
    calculation_summary: str


def _match_condition_progress(
    visual_observation: str,
    observed_stage: ConstructionStage,
    config: ProgressAggregationConfig,
) -> tuple[float, str]:
    """Map objective visual observation text to a conservative deterministic percentage."""
    lowered = visual_observation.lower()
    for rule_name, keywords, percentage in CONDITION_PROGRESS_RULES:
        if any(keyword in lowered for keyword in keywords):
            return percentage, rule_name

    # Bare detection without explicit condition cues never infers completion
    stage_anchor = config.stage_anchor_progress.get(observed_stage)
    if stage_anchor is None:
        return min(25.0, config.bare_detection_max_progress), "bare_detection_conservative"
    return (
        min(stage_anchor, config.bare_detection_max_progress),
        "bare_detection_stage_capped",
    )


def estimate_component_progress(
    observation_item: VisionComponentObservation,
    observed_stage: ConstructionStage,
    global_limitations: list[str],
    config: ProgressAggregationConfig,
) -> ComponentProgressEstimate:
    """Classify a single observed component and compute deterministic component progress."""
    base_weight = config.component_weights.get(observation_item.component_type, 0.0)
    combined_limitations = list(observation_item.visibility_limitations)

    if (
        not observation_item.assessable
        or observation_item.confidence < config.min_component_confidence
        or not observation_item.evidence_refs
    ):
        reason_list = list(combined_limitations)
        if not observation_item.assessable:
            reason_list.append("Vision provider marked component as not assessable.")
        if observation_item.confidence < config.min_component_confidence:
            reason_list.append(
                f"Component confidence {observation_item.confidence:.2f} is below minimum {config.min_component_confidence:.2f}."
            )
        if not observation_item.evidence_refs:
            reason_list.append("No supporting evidence/frame references provided.")
        return ComponentProgressEstimate(
            component_type=observation_item.component_type,
            assessability_status=ComponentAssessabilityStatus.NOT_ASSESSABLE,
            estimated_progress=None,
            weight=base_weight,
            effective_weight=0.0,
            model_confidence=observation_item.confidence,
            matched_rule="not_assessable",
            evidence_refs=list(observation_item.evidence_refs),
            visibility_limitations=reason_list,
        )

    is_partial = (
        bool(observation_item.visibility_limitations)
        or bool(global_limitations)
        or observation_item.confidence < config.full_assessability_confidence
    )
    assessability = (
        ComponentAssessabilityStatus.PARTIALLY_ASSESSABLE
        if is_partial
        else ComponentAssessabilityStatus.OBSERVED_AND_ASSESSABLE
    )
    weight_factor = (
        config.partial_assessability_weight_factor if is_partial else 1.0
    )
    progress_value, matched_rule = _match_condition_progress(
        observation_item.visual_observation,
        observed_stage=observed_stage,
        config=config,
    )

    return ComponentProgressEstimate(
        component_type=observation_item.component_type,
        assessability_status=assessability,
        estimated_progress=round(progress_value, 2),
        weight=base_weight,
        effective_weight=round(base_weight * weight_factor, 4),
        model_confidence=observation_item.confidence,
        matched_rule=matched_rule,
        evidence_refs=list(observation_item.evidence_refs),
        visibility_limitations=combined_limitations,
    )


def estimate_activity_progress_from_observation(
    observation: VisionObservationPayload,
    *,
    media_type: str = "photo",
    frame_count: int = 1,
    target_components: list[ConstructionComponentType] | None = None,
    config: ProgressAggregationConfig | None = None,
) -> ActivityProgressAggregation:
    """Deterministically estimate component and scope-normalized activity progress.

    Missing and unassessable components remain explicitly in the total scope
    denominator (receiving 0 verified progress credit) so observing only a few
    completed components never inflates whole-activity progress.
    """
    cfg = config or ProgressAggregationConfig()
    if any(not math.isfinite(w) or w < 0 for w in cfg.component_weights.values()):
        raise ValueError("Component weights must be finite non-negative numbers.")

    scope_components = (
        list(dict.fromkeys(target_components))
        if target_components
        else list(ConstructionComponentType)
    )
    total_scope_weight = sum(cfg.component_weights.get(c, 0.0) for c in scope_components)
    if total_scope_weight <= 0:
        raise ValueError("Total scope component weight must be positive.")

    observed_by_type: dict[ConstructionComponentType, VisionComponentObservation] = {}
    for item in observation.components:
        if item.component_type not in scope_components:
            continue
        existing = observed_by_type.get(item.component_type)
        # Deterministic selection if duplicate entries appear: prefer assessable, then higher confidence
        if existing is None or (
            (item.assessable, item.confidence) > (existing.assessable, existing.confidence)
        ):
            observed_by_type[item.component_type] = item

    component_estimates: list[ComponentProgressEstimate] = []
    for comp_type in scope_components:
        obs_item = observed_by_type.get(comp_type)
        if obs_item is None:
            component_estimates.append(
                ComponentProgressEstimate(
                    component_type=comp_type,
                    assessability_status=ComponentAssessabilityStatus.NOT_VISIBLE,
                    estimated_progress=None,
                    weight=cfg.component_weights.get(comp_type, 0.0),
                    effective_weight=0.0,
                    model_confidence=None,
                    matched_rule="not_visible",
                    evidence_refs=[],
                    visibility_limitations=[],
                )
            )
        else:
            component_estimates.append(
                estimate_component_progress(
                    obs_item,
                    observed_stage=observation.observed_stage,
                    global_limitations=observation.visibility_limitations,
                    config=cfg,
                )
            )

    assessable_estimates = [
        est
        for est in component_estimates
        if est.assessability_status
        in (
            ComponentAssessabilityStatus.OBSERVED_AND_ASSESSABLE,
            ComponentAssessabilityStatus.PARTIALLY_ASSESSABLE,
        )
        and est.estimated_progress is not None
        and est.effective_weight > 0
    ]

    observed_raw_weight = sum(est.weight for est in assessable_estimates)
    effective_verified_weight = sum(est.effective_weight for est in assessable_estimates)
    observed_weight_ratio = round(observed_raw_weight / total_scope_weight, 4)
    effective_coverage_ratio = round(effective_verified_weight / total_scope_weight, 4)
    missing_or_unassessable_weight_ratio = round(
        max(0.0, total_scope_weight - observed_raw_weight) / total_scope_weight, 4
    )

    insufficiency_reasons: list[str] = []
    if observation.cannot_assess_reason:
        insufficiency_reasons.append(observation.cannot_assess_reason)
    if observation.observed_stage == ConstructionStage.INDETERMINATE:
        insufficiency_reasons.append("Observed construction stage is indeterminate.")
    if observation.overall_confidence < cfg.min_overall_confidence:
        insufficiency_reasons.append(
            f"Overall model confidence {observation.overall_confidence:.2f} is below minimum {cfg.min_overall_confidence:.2f}."
        )
    if not assessable_estimates:
        insufficiency_reasons.append("No assessable construction components were observed.")

    is_building_wide = target_components is None
    if is_building_wide and len(assessable_estimates) < cfg.min_assessable_components_building:
        insufficiency_reasons.append(
            f"Only {len(assessable_estimates)} assessable component(s) observed; "
            f"at least {cfg.min_assessable_components_building} required for building-level estimation."
        )
    if effective_coverage_ratio < cfg.min_effective_coverage_ratio:
        insufficiency_reasons.append(
            f"Effective verified component coverage ({effective_coverage_ratio:.2f}) is below "
            f"minimum threshold ({cfg.min_effective_coverage_ratio:.2f}); "
            f"unverified/missing scope weight ratio is {missing_or_unassessable_weight_ratio:.2f}."
        )

    uncertainty_notes: list[str] = []
    for lim in observation.visibility_limitations:
        uncertainty_notes.append(f"Visibility limitation: {lim}")
    for miss in observation.missing_visual_evidence:
        uncertainty_notes.append(f"Missing visual evidence: {miss}")
    partial_names = [
        est.component_type.value
        for est in assessable_estimates
        if est.assessability_status == ComponentAssessabilityStatus.PARTIALLY_ASSESSABLE
    ]
    if partial_names:
        uncertainty_notes.append(
            f"Partially assessable components (coverage weight factor {cfg.partial_assessability_weight_factor:.2f}): "
            f"{', '.join(partial_names)}."
        )

    missing_or_unassessable_names = [
        f"{est.component_type.value} ({est.assessability_status.value})"
        for est in component_estimates
        if est.assessability_status
        in (
            ComponentAssessabilityStatus.NOT_VISIBLE,
            ComponentAssessabilityStatus.NOT_ASSESSABLE,
        )
    ]
    if missing_or_unassessable_names:
        uncertainty_notes.append(
            f"Missing/unassessable components (weight={missing_or_unassessable_weight_ratio:.2f} counted as unverified 0 credit): "
            f"{', '.join(missing_or_unassessable_names)}."
        )

    is_single_photo = media_type == "photo" and frame_count <= 1
    if is_single_photo and is_building_wide:
        uncertainty_notes.append(
            f"Single photograph evidence cannot prove full-building completion; capped at {cfg.single_photo_max_building_progress:.1f}%."
        )

    if insufficiency_reasons:
        return ActivityProgressAggregation(
            status=AggregationStatus.INSUFFICIENT_EVIDENCE,
            observed_stage=observation.observed_stage,
            estimated_progress=None,
            model_confidence=observation.overall_confidence,
            observed_weight_ratio=observed_weight_ratio,
            effective_coverage_ratio=effective_coverage_ratio,
            missing_or_unassessable_weight_ratio=missing_or_unassessable_weight_ratio,
            assessable_component_count=len(assessable_estimates),
            component_estimates=component_estimates,
            remaining_work_estimate=None,
            uncertainty_notes=uncertainty_notes,
            insufficiency_reasons=insufficiency_reasons,
            calculation_summary=(
                "Insufficient visual evidence for a reliable activity-level estimate "
                "(valid component-level estimates preserved): "
                + "; ".join(insufficiency_reasons)
            ),
        )

    # Total-scope normalization: missing and unassessable components remain in total_scope_weight
    # with 0 verified credit instead of normalizing solely over observed components.
    verified_weighted_sum = sum(
        est.weight * (est.estimated_progress or 0.0)
        for est in assessable_estimates
    )
    raw_scope_progress = verified_weighted_sum / total_scope_weight

    applied_caps: list[str] = []
    final_progress = raw_scope_progress
    if is_building_wide:
        stage_ceiling = cfg.stage_ceiling_progress.get(observation.observed_stage, 95.0)
        if final_progress > stage_ceiling:
            final_progress = stage_ceiling
            applied_caps.append(
                f"capped by {observation.observed_stage.value} stage ceiling ({stage_ceiling:.1f}%)"
            )
        if is_single_photo and final_progress > cfg.single_photo_max_building_progress:
            final_progress = cfg.single_photo_max_building_progress
            applied_caps.append(
                f"capped by single-photo limit ({cfg.single_photo_max_building_progress:.1f}%)"
            )

    final_progress = round(max(0.0, min(100.0, final_progress)), 2)

    not_visible_or_unassessable = [
        est.component_type.value
        for est in component_estimates
        if est.assessability_status
        in (
            ComponentAssessabilityStatus.NOT_VISIBLE,
            ComponentAssessabilityStatus.NOT_ASSESSABLE,
        )
    ]
    remaining_parts: list[str] = []
    if observation.observed_stage != ConstructionStage.FINISHING:
        remaining_parts.append(
            f"Subsequent RCC stages after {observation.observed_stage.value} remain"
        )
    if not_visible_or_unassessable:
        remaining_parts.append(
            f"Unverified/remaining components: {', '.join(not_visible_or_unassessable)}"
        )
    remaining_work_estimate = "; ".join(remaining_parts)[:500] if remaining_parts else None

    comp_summary = ", ".join(
        f"{est.component_type.value}={est.estimated_progress:.1f}%(w={est.weight:.2f})"
        for est in assessable_estimates
    )
    cap_note = f" [{'; '.join(applied_caps)}]" if applied_caps else ""
    calculation_summary = (
        f"Scope-normalized aggregation ({observation.observed_stage.value}, W_scope={total_scope_weight:.2f}): "
        f"{comp_summary}; unverified_weight_ratio={missing_or_unassessable_weight_ratio:.2f} -> "
        f"{final_progress:.2f}%{cap_note} "
        f"(model_confidence={observation.overall_confidence:.2f}, effective_coverage={effective_coverage_ratio:.2f})."
    )

    return ActivityProgressAggregation(
        status=AggregationStatus.ESTIMATED,
        observed_stage=observation.observed_stage,
        estimated_progress=final_progress,
        model_confidence=observation.overall_confidence,
        observed_weight_ratio=observed_weight_ratio,
        effective_coverage_ratio=effective_coverage_ratio,
        missing_or_unassessable_weight_ratio=missing_or_unassessable_weight_ratio,
        assessable_component_count=len(assessable_estimates),
        component_estimates=component_estimates,
        remaining_work_estimate=remaining_work_estimate,
        uncertainty_notes=uncertainty_notes,
        insufficiency_reasons=[],
        calculation_summary=calculation_summary,
    )


async def aggregate_and_persist_ai_progress(
    db: AsyncSession,
    analysis_result_id: int,
    *,
    target_components: list[ConstructionComponentType] | None = None,
    config: ProgressAggregationConfig | None = None,
) -> tuple[ActivityProgressAggregation, ProgressRecord | None, bool]:
    """Compute deterministic progress from a stored AnalysisResult and persist ProgressRecord safely.

    Returns (aggregation, progress_record, created_new_record).
    Acquires a row lock on the parent AnalysisJob to reduce concurrent duplicate races,
    returns existing ai_estimate if already recorded, and never creates a ProgressRecord
    when overall evidence is insufficient.
    """
    analysis_result = (
        await db.execute(
            select(AnalysisResult).where(AnalysisResult.id == analysis_result_id)
        )
    ).scalar_one_or_none()
    if analysis_result is None:
        raise AnalysisResultNotFoundError("AnalysisResult record not found.")

    if analysis_result.analysis_type != VISION_ANALYSIS_TYPE or not isinstance(
        analysis_result.result, dict
    ):
        raise InvalidAnalysisProgressError(
            "AnalysisResult does not contain structured vision observations."
        )

    payload = analysis_result.result
    job_id = payload.get("analysis_job_id")
    if not isinstance(job_id, int) or job_id <= 0:
        raise InvalidAnalysisProgressError("AnalysisResult is missing analysis_job_id reference.")

    # Row-lock parent AnalysisJob during check-and-insert to serialize concurrent calls on the same job
    job = (
        await db.execute(
            select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update()
        )
    ).scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Linked AnalysisJob record not found.")
    if (
        job.project_id != analysis_result.project_id
        or job.activity_id != analysis_result.activity_id
    ):
        raise InvalidAnalysisProgressError(
            "AnalysisResult does not match the linked AnalysisJob project/activity."
        )

    observation = VisionObservationPayload.model_validate(
        {
            "scene_description": payload.get("scene_description"),
            "observed_stage": payload.get("observed_stage"),
            "components": payload.get("components", []),
            "visibility_limitations": payload.get("visibility_limitations", []),
            "missing_visual_evidence": payload.get("missing_visual_evidence", []),
            "overall_confidence": payload.get("overall_confidence"),
            "cannot_assess_reason": payload.get("cannot_assess_reason"),
        }
    )

    frame_refs = payload.get("evidence_refs") or []
    media_type = str(payload.get("media_type") or "photo")
    aggregation = estimate_activity_progress_from_observation(
        observation,
        media_type=media_type,
        frame_count=len(frame_refs) if isinstance(frame_refs, list) else 1,
        target_components=target_components,
        config=config,
    )

    # Duplicate processing protection: return existing ai_estimate for this AnalysisJob
    existing_ai_record = (
        await db.execute(
            select(ProgressRecord)
            .where(
                ProgressRecord.analysis_job_id == job.id,
                ProgressRecord.source == ProgressSource.AI_ESTIMATE.value,
            )
            .order_by(ProgressRecord.id.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing_ai_record is not None:
        return aggregation, existing_ai_record, False

    if (
        aggregation.status != AggregationStatus.ESTIMATED
        or aggregation.estimated_progress is None
    ):
        return aggregation, None, False

    notes_parts = [aggregation.calculation_summary]
    if aggregation.uncertainty_notes:
        notes_parts.append("Uncertainty: " + " | ".join(aggregation.uncertainty_notes))
    combined_notes = "\n".join(notes_parts)[:2000]

    record = await create_ai_progress_record(
        db=db,
        analysis_job_id=job.id,
        progress_percentage=aggregation.estimated_progress,
        remaining_work_estimate=aggregation.remaining_work_estimate,
        confidence_score=aggregation.model_confidence,
        notes=combined_notes,
    )
    return aggregation, record, True
