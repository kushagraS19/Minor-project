from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.delay_assessment import DelayAssessment
from app.models.evidence import Evidence
from app.models.milestone import Milestone
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.services.exceptions import ProjectNotFoundError

SOURCE_TYPE_PROJECT = "project"
SOURCE_TYPE_ACTIVITY = "activity"
SOURCE_TYPE_MILESTONE = "milestone"
SOURCE_TYPE_PROGRESS_RECORD = "progress_record"
SOURCE_TYPE_EVIDENCE = "evidence"
SOURCE_TYPE_ANALYSIS_JOB = "analysis_job"
SOURCE_TYPE_ANALYSIS_RESULT = "analysis_result"
SOURCE_TYPE_DELAY_ASSESSMENT = "delay_assessment"


@dataclass(frozen=True)
class FormattedRagDocument:
    """Self-contained text representation of a project record ready for RAG indexing."""

    project_id: int
    activity_id: int | None
    source_type: str
    source_id: int
    content: str


def _format_value(value: Any) -> str:
    """Format scalar values consistently without inventing missing fields."""
    if value is None:
        return "Not provided"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _format_untrusted_text(value: str | None) -> str:
    """Sanitize and delimit user-supplied text so downstream LLMs treat it as untrusted data."""
    if value is None:
        return "Not provided"
    cleaned = " ".join(value.replace("\x00", "").split())
    if not cleaned:
        return "Not provided"
    return f"[UNTRUSTED_USER_TEXT]{cleaned}[/UNTRUSTED_USER_TEXT]"


def _format_context_header(
    project_id: int,
    project_name: str | None = None,
    activity_id: int | None = None,
    activity_name: str | None = None,
) -> list[str]:
    """Build standard project and optional activity context lines."""
    lines = [f"Project ID: {project_id}"]
    if project_name is not None:
        lines.append(f"Project Name: {_format_untrusted_text(project_name)}")
    if activity_id is not None:
        lines.append(f"Activity ID: {activity_id}")
    if activity_name is not None:
        lines.append(f"Activity Name: {_format_untrusted_text(activity_name)}")
    return lines


def format_project_document(project: Project) -> FormattedRagDocument:
    """Format a Project record into a self-contained project-wide RAG document."""
    if project.site_latitude is not None and project.site_longitude is not None:
        site_coords = (
            f"{project.site_latitude:.6f}, {project.site_longitude:.6f} "
            f"(geofence radius: {project.geofence_radius_meters:.1f} m)"
        )
    else:
        site_coords = f"Not configured (default geofence radius: {project.geofence_radius_meters:.1f} m)"

    lines = [
        "Document Type: Project Information",
        *_format_context_header(project_id=project.id, project_name=project.name),
        f"Status: {project.status}",
        f"Planned Start Date: {_format_value(project.planned_start_date)}",
        f"Planned End Date: {_format_value(project.planned_end_date)}",
        f"Location (untrusted text): {_format_untrusted_text(project.location)}",
        f"Site Coordinates: {site_coords}",
        f"Description (untrusted text): {_format_untrusted_text(project.description)}",
    ]
    return FormattedRagDocument(
        project_id=project.id,
        activity_id=None,
        source_type=SOURCE_TYPE_PROJECT,
        source_id=project.id,
        content="\n".join(lines),
    )


def format_activity_document(
    activity: Activity,
    project_name: str | None = None,
) -> FormattedRagDocument:
    """Format an Activity schedule record into an activity-scoped RAG document."""
    lines = [
        "Document Type: Construction Activity & Schedule",
        *_format_context_header(
            project_id=activity.project_id,
            project_name=project_name,
            activity_id=activity.id,
            activity_name=activity.name,
        ),
        f"Status: {activity.status}",
        f"Recorded Progress: {activity.progress:.2f}%",
        f"Planned Start Date: {_format_value(activity.planned_start_date)}",
        f"Planned End Date: {_format_value(activity.planned_end_date)}",
        f"Description (untrusted text): {_format_untrusted_text(activity.description)}",
    ]
    return FormattedRagDocument(
        project_id=activity.project_id,
        activity_id=activity.id,
        source_type=SOURCE_TYPE_ACTIVITY,
        source_id=activity.id,
        content="\n".join(lines),
    )


def format_milestone_document(
    milestone: Milestone,
    project_name: str | None = None,
) -> FormattedRagDocument:
    """Format a Milestone record into a project-wide RAG document."""
    lines = [
        "Document Type: Project Milestone",
        *_format_context_header(project_id=milestone.project_id, project_name=project_name),
        f"Milestone ID: {milestone.id}",
        f"Milestone Name (untrusted text): {_format_untrusted_text(milestone.name)}",
        f"Status: {milestone.status}",
        f"Planned Date: {_format_value(milestone.planned_date)}",
        f"Actual Date: {_format_value(milestone.actual_date)}",
        f"Description (untrusted text): {_format_untrusted_text(milestone.description)}",
    ]
    return FormattedRagDocument(
        project_id=milestone.project_id,
        activity_id=None,
        source_type=SOURCE_TYPE_MILESTONE,
        source_id=milestone.id,
        content="\n".join(lines),
    )


def format_progress_record_document(
    record: ProgressRecord,
    project_name: str | None = None,
    activity_name: str | None = None,
) -> FormattedRagDocument:
    """Format a ProgressRecord entry into an activity-scoped RAG document."""
    confidence_text = (
        f"{record.confidence_score:.3f}" if record.confidence_score is not None else "Not provided"
    )
    lines = [
        "Document Type: Progress Record History",
        *_format_context_header(
            project_id=record.project_id,
            project_name=project_name,
            activity_id=record.activity_id,
            activity_name=activity_name,
        ),
        f"Progress Record ID: {record.id}",
        f"Source: {record.source}",
        f"Progress Percentage: {record.progress_percentage:.2f}%",
        f"Confidence Score: {confidence_text}",
        f"Remaining Work Estimate (untrusted text): {_format_untrusted_text(record.remaining_work_estimate)}",
        f"Linked Evidence ID: {_format_value(record.evidence_id)}",
        f"Linked Analysis Job ID: {_format_value(record.analysis_job_id)}",
        f"Recorded By User ID: {_format_value(record.recorded_by_id)}",
        f"Recorded At: {_format_value(record.recorded_at)}",
        f"Notes (untrusted text): {_format_untrusted_text(record.notes)}",
    ]
    return FormattedRagDocument(
        project_id=record.project_id,
        activity_id=record.activity_id,
        source_type=SOURCE_TYPE_PROGRESS_RECORD,
        source_id=record.id,
        content="\n".join(lines),
    )


def format_evidence_document(
    evidence: Evidence,
    project_name: str | None = None,
    activity_name: str | None = None,
) -> FormattedRagDocument:
    """Format Evidence metadata and GPS verification status (never raw media bytes)."""
    if evidence.latitude is not None and evidence.longitude is not None:
        gps_text = f"{evidence.latitude:.6f}, {evidence.longitude:.6f}"
    else:
        gps_text = "Not provided"

    distance_text = (
        f"{evidence.distance_meters:.2f} m"
        if evidence.distance_meters is not None
        else "Not calculated"
    )

    lines = [
        "Document Type: Construction Evidence Metadata",
        *_format_context_header(
            project_id=evidence.project_id,
            project_name=project_name,
            activity_id=evidence.activity_id,
            activity_name=activity_name,
        ),
        f"Evidence ID: {evidence.id}",
        f"Media Type: {evidence.media_type}",
        f"MIME Type: {evidence.mime_type}",
        f"File Size (bytes): {evidence.file_size}",
        f"Original Filename (untrusted text): {_format_untrusted_text(evidence.original_filename)}",
        f"Uploaded By User ID: {evidence.uploaded_by_id}",
        f"Captured At: {_format_value(evidence.captured_at)}",
        f"Uploaded At: {_format_value(evidence.uploaded_at)}",
        f"Location Verification Status: {evidence.location_verification_status}",
        f"Submitted GPS Coordinates: {gps_text}",
        f"Distance From Project Site: {distance_text}",
        "Visual Content Notice: Metadata only; raw photo or video bytes are not indexed or visually inspected by text-based RAG.",
    ]
    return FormattedRagDocument(
        project_id=evidence.project_id,
        activity_id=evidence.activity_id,
        source_type=SOURCE_TYPE_EVIDENCE,
        source_id=evidence.id,
        content="\n".join(lines),
    )


def format_analysis_job_document(
    job: AnalysisJob,
    project_name: str | None = None,
    activity_name: str | None = None,
) -> FormattedRagDocument:
    """Format an AnalysisJob status and metadata record into an activity-scoped RAG document."""
    lines = [
        "Document Type: Evidence Analysis Job Status",
        *_format_context_header(
            project_id=job.project_id,
            project_name=project_name,
            activity_id=job.activity_id,
            activity_name=activity_name,
        ),
        f"Analysis Job ID: {job.id}",
        f"Evidence ID: {job.evidence_id}",
        f"Requested By User ID: {job.requested_by_id}",
        f"Job Status: {job.status}",
        f"Provider Name: {job.provider_name}",
        f"Created At: {_format_value(job.created_at)}",
        f"Started At: {_format_value(job.started_at)}",
        f"Completed At: {_format_value(job.completed_at)}",
        f"Failure Reason (untrusted text): {_format_untrusted_text(job.failure_reason)}",
    ]
    return FormattedRagDocument(
        project_id=job.project_id,
        activity_id=job.activity_id,
        source_type=SOURCE_TYPE_ANALYSIS_JOB,
        source_id=job.id,
        content="\n".join(lines),
    )


def format_analysis_result_document(
    result: AnalysisResult,
    project_name: str | None = None,
    activity_name: str | None = None,
) -> FormattedRagDocument:
    """Format structured vision/AI analysis text observations (never raw media bytes)."""
    payload = result.result if isinstance(result.result, dict) else {}
    observed_stage = _format_value(payload.get("observed_stage"))
    scene_description = _format_untrusted_text(payload.get("scene_description"))
    cannot_assess = _format_untrusted_text(payload.get("cannot_assess_reason"))

    components = payload.get("components")
    component_lines: list[str] = []
    if isinstance(components, list) and components:
        for item in components:
            if not isinstance(item, dict):
                continue
            comp_type = _format_value(item.get("component_type"))
            assessable = _format_value(item.get("assessable"))
            obs_text = _format_untrusted_text(item.get("visual_observation"))
            comp_conf = _format_value(item.get("confidence"))
            component_lines.append(
                f"  * {comp_type} (assessable={assessable}, confidence={comp_conf}): {obs_text}"
            )
    if not component_lines:
        component_lines.append("  * None recorded")

    limitations = payload.get("visibility_limitations")
    limitations_text = (
        "; ".join(_format_untrusted_text(str(item)) for item in limitations if item)
        if isinstance(limitations, list) and limitations
        else "None reported"
    )
    missing_items = payload.get("missing_visual_evidence")
    missing_text = (
        "; ".join(_format_untrusted_text(str(item)) for item in missing_items if item)
        if isinstance(missing_items, list) and missing_items
        else "None reported"
    )
    confidence_text = (
        f"{result.confidence:.3f}" if result.confidence is not None else "Not provided"
    )

    lines = [
        "Document Type: Vision Analysis Observation",
        *_format_context_header(
            project_id=result.project_id,
            project_name=project_name,
            activity_id=result.activity_id,
            activity_name=activity_name,
        ),
        f"Analysis Result ID: {result.id}",
        f"Analysis Type: {result.analysis_type}",
        f"Linked Analysis Job ID: {_format_value(payload.get('analysis_job_id'))}",
        f"Linked Evidence ID: {_format_value(payload.get('evidence_id'))}",
        f"Model Version: {_format_value(result.model_version)}",
        f"Observed Stage: {observed_stage}",
        f"Overall Confidence: {confidence_text}",
        f"Scene Description (untrusted text): {scene_description}",
        f"Cannot Assess Reason (untrusted text): {cannot_assess}",
        "Component Observations:",
        *component_lines,
        f"Visibility Limitations (untrusted text): {limitations_text}",
        f"Missing Visual Evidence (untrusted text): {missing_text}",
        f"Created At: {_format_value(result.created_at)}",
    ]
    return FormattedRagDocument(
        project_id=result.project_id,
        activity_id=result.activity_id,
        source_type=SOURCE_TYPE_ANALYSIS_RESULT,
        source_id=result.id,
        content="\n".join(lines),
    )


def format_delay_assessment_document(
    assessment: DelayAssessment,
    project_name: str | None = None,
    activity_name: str | None = None,
) -> FormattedRagDocument:
    """Format a deterministic DelayAssessment record into an activity-scoped RAG document."""
    lines = [
        "Document Type: Deterministic Delay Assessment",
        *_format_context_header(
            project_id=assessment.project_id,
            project_name=project_name,
            activity_id=assessment.activity_id,
            activity_name=activity_name,
        ),
        f"Delay Assessment ID: {assessment.id}",
        f"Delay Status: {assessment.status}",
        f"Schedule Variance Days: {assessment.variance_days}",
        f"Assessed At: {_format_value(assessment.assessed_at)}",
        f"Rule-Based Explanation: {_format_value(assessment.explanation)}",
    ]
    return FormattedRagDocument(
        project_id=assessment.project_id,
        activity_id=assessment.activity_id,
        source_type=SOURCE_TYPE_DELAY_ASSESSMENT,
        source_id=assessment.id,
        content="\n".join(lines),
    )


async def build_project_rag_documents(
    db: AsyncSession,
    project_id: int,
) -> list[FormattedRagDocument]:
    """Load and format all supported source records belonging strictly to one project."""
    project_result = await db.execute(select(Project).where(Project.id == project_id))
    project = project_result.scalar_one_or_none()
    if project is None:
        raise ProjectNotFoundError(f"Project {project_id} not found.")

    documents: list[FormattedRagDocument] = [format_project_document(project)]

    activities = (
        await db.execute(
            select(Activity)
            .where(Activity.project_id == project_id)
            .order_by(Activity.id.asc())
        )
    ).scalars().all()
    activity_names = {activity.id: activity.name for activity in activities}

    for activity in activities:
        documents.append(format_activity_document(activity, project_name=project.name))

    milestones = (
        await db.execute(
            select(Milestone)
            .where(Milestone.project_id == project_id)
            .order_by(Milestone.id.asc())
        )
    ).scalars().all()
    for milestone in milestones:
        documents.append(format_milestone_document(milestone, project_name=project.name))

    progress_records = (
        await db.execute(
            select(ProgressRecord)
            .where(ProgressRecord.project_id == project_id)
            .order_by(ProgressRecord.id.asc())
        )
    ).scalars().all()
    for record in progress_records:
        documents.append(
            format_progress_record_document(
                record,
                project_name=project.name,
                activity_name=activity_names.get(record.activity_id),
            )
        )

    evidences = (
        await db.execute(
            select(Evidence)
            .where(Evidence.project_id == project_id)
            .order_by(Evidence.id.asc())
        )
    ).scalars().all()
    for evidence in evidences:
        documents.append(
            format_evidence_document(
                evidence,
                project_name=project.name,
                activity_name=activity_names.get(evidence.activity_id),
            )
        )

    analysis_jobs = (
        await db.execute(
            select(AnalysisJob)
            .where(AnalysisJob.project_id == project_id)
            .order_by(AnalysisJob.id.asc())
        )
    ).scalars().all()
    for job in analysis_jobs:
        documents.append(
            format_analysis_job_document(
                job,
                project_name=project.name,
                activity_name=activity_names.get(job.activity_id),
            )
        )

    analysis_results = (
        await db.execute(
            select(AnalysisResult)
            .where(AnalysisResult.project_id == project_id)
            .order_by(AnalysisResult.id.asc())
        )
    ).scalars().all()
    for res in analysis_results:
        documents.append(
            format_analysis_result_document(
                res,
                project_name=project.name,
                activity_name=activity_names.get(res.activity_id)
                if res.activity_id is not None
                else None,
            )
        )

    assessments = (
        await db.execute(
            select(DelayAssessment)
            .where(DelayAssessment.project_id == project_id)
            .order_by(DelayAssessment.id.asc())
        )
    ).scalars().all()
    for assessment in assessments:
        documents.append(
            format_delay_assessment_document(
                assessment,
                project_name=project.name,
                activity_name=activity_names.get(assessment.activity_id),
            )
        )

    return documents
