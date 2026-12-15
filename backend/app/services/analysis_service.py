from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis_job import AnalysisJob
from app.models.evidence import Evidence
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.services.evidence_service import EvidenceNotFoundError
from app.services.project_service import ProjectPermissionError
from app.services.rag_indexing_service import sync_project_rag_safely
from app.services.schedule_service import _get_project_or_404, _verify_project_read_access


class AnalysisJobNotFoundError(Exception):
    """Raised when an analysis job cannot be found in the project."""


class ActiveAnalysisJobExistsError(Exception):
    """Raised when an active (pending/processing) job already exists for an evidence item."""


@dataclass
class AnalysisProviderOutcome:
    """Structured outcome returned by an evidence analysis provider."""

    succeeded: bool
    provider_name: str
    message: str
    result_data: dict[str, Any] | None = None


class BaseAnalysisProvider(ABC):
    """Interface for future AI construction evidence analysis providers."""

    name: str = "base"

    @abstractmethod
    async def analyze_evidence(self, evidence: Evidence) -> AnalysisProviderOutcome:
        """Analyze the given evidence and return a structured outcome."""


class PlaceholderAnalysisProvider(BaseAnalysisProvider):
    """Placeholder provider used until an actual AI model is integrated."""

    name: str = "placeholder"

    async def analyze_evidence(self, evidence: Evidence) -> AnalysisProviderOutcome:
        return AnalysisProviderOutcome(
            succeeded=False,
            provider_name=self.name,
            message="AI analysis not configured",
            result_data=None,
        )


async def request_evidence_analysis(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
) -> AnalysisJob:
    """Create a pending analysis job for an uploaded evidence record."""
    if user.role != UserRole.SITE_ENGINEER.value:
        raise ProjectPermissionError("Only assigned site engineers can request evidence analysis.")

    await _get_project_or_404(db, project_id)

    assignment_result = await db.execute(
        select(ProjectAssignment).where(
            ProjectAssignment.project_id == project_id,
            ProjectAssignment.engineer_id == user.id,
        )
    )
    if assignment_result.scalar_one_or_none() is None:
        raise ProjectPermissionError("You are not assigned to this project.")

    evidence_result = await db.execute(
        select(Evidence).where(
            Evidence.id == evidence_id,
            Evidence.project_id == project_id,
        )
    )
    evidence = evidence_result.scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Evidence record not found in this project.")

    active_result = await db.execute(
        select(AnalysisJob).where(
            AnalysisJob.evidence_id == evidence.id,
            AnalysisJob.status.in_(("pending", "processing")),
        )
    )
    if active_result.scalar_one_or_none() is not None:
        raise ActiveAnalysisJobExistsError(
            "An active analysis job already exists for this evidence."
        )

    job = AnalysisJob(
        evidence_id=evidence.id,
        project_id=project_id,
        activity_id=evidence.activity_id,
        requested_by_id=user.id,
        status="pending",
        provider_name=PlaceholderAnalysisProvider.name,
    )
    db.add(job)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ActiveAnalysisJobExistsError(
            "An active analysis job already exists for this evidence."
        ) from exc

    await db.refresh(job)
    await sync_project_rag_safely(project_id)
    return job


async def process_analysis_job(
    db: AsyncSession,
    job_id: int,
    provider: BaseAnalysisProvider | None = None,
) -> AnalysisJob:
    """Execute an analysis job using the configured provider without leaking internal errors."""
    active_provider = provider or PlaceholderAnalysisProvider()

    job_result = await db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id))
    job = job_result.scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Analysis job not found.")

    evidence_result = await db.execute(
        select(Evidence).where(Evidence.id == job.evidence_id)
    )
    evidence = evidence_result.scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Associated evidence record not found.")

    job.status = "processing"
    job.provider_name = active_provider.name
    job.started_at = datetime.now(timezone.utc)
    await db.commit()

    try:
        outcome = await active_provider.analyze_evidence(evidence)
    except Exception:
        await db.rollback()
        refreshed = (
            await db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id))
        ).scalar_one()
        refreshed.status = "failed"
        refreshed.failure_reason = "Analysis processing failed safely."
        refreshed.completed_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(refreshed)
        await sync_project_rag_safely(refreshed.project_id)
        return refreshed

    job.completed_at = datetime.now(timezone.utc)
    if outcome.succeeded:
        job.status = "completed"
        job.failure_reason = None
    else:
        job.status = "failed"
        job.failure_reason = outcome.message

    await db.commit()
    await db.refresh(job)
    await sync_project_rag_safely(job.project_id)
    return job


async def list_project_analysis_jobs(
    db: AsyncSession,
    project_id: int,
    user: User,
    evidence_id: int | None = None,
) -> list[AnalysisJob]:
    """List analysis jobs for an owned or assigned project."""
    await _verify_project_read_access(db, project_id, user)

    query = select(AnalysisJob).where(AnalysisJob.project_id == project_id)
    if evidence_id is not None:
        query = query.where(AnalysisJob.evidence_id == evidence_id)
    query = query.order_by(AnalysisJob.id.asc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_analysis_job(
    db: AsyncSession,
    project_id: int,
    job_id: int,
    user: User,
) -> AnalysisJob:
    """Get a single analysis job for an owned or assigned project."""
    await _verify_project_read_access(db, project_id, user)

    result = await db.execute(
        select(AnalysisJob).where(
            AnalysisJob.id == job_id,
            AnalysisJob.project_id == project_id,
        )
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Analysis job not found.")
    return job
