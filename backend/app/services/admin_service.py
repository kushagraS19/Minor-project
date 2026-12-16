from collections import defaultdict

from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.delay_assessment import DelayAssessment
from app.models.evidence import Evidence
from app.models.evidence_review import EvidenceReviewEvent
from app.models.milestone import Milestone
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.schedule_upload import ScheduleUpload
from app.models.user import User, UserRole
from app.schemas.admin import (
    AdminActivityDetailItem,
    AdminActivityLogItem,
    AdminAnalysisItem,
    AdminChartDatum,
    AdminDelayItem,
    AdminEvidenceItem,
    AdminMilestoneDetailItem,
    AdminOverviewResponse,
    AdminPaginatedResponse,
    AdminProgressItem,
    AdminProjectDetailResponse,
    AdminProjectItem,
    AdminProjectProgressDatum,
    AdminProjectRef,
    AdminScheduleItem,
    AdminScheduleVersionRef,
    AdminUserItem,
    AdminUserRef,
)


def _to_user_ref(user: User | None) -> AdminUserRef | None:
    if user is None:
        return None
    return AdminUserRef(id=user.id, username=user.username, email=user.email)


async def _compute_authoritative_progress_by_project(
    db: AsyncSession,
    project_ids: list[int],
) -> tuple[dict[int, float], dict[int, int], dict[int, float]]:
    """Compute authoritative progress per activity and project without N+1 queries.

    Authority: latest manual_confirmation > latest approved/corrected ai_estimate > Activity.progress.
    """
    if not project_ids:
        return {}, {}, {}

    acts = list(
        (
            await db.execute(
                select(Activity).where(Activity.project_id.in_(project_ids))
            )
        )
        .scalars()
        .all()
    )
    prs = list(
        (
            await db.execute(
                select(ProgressRecord)
                .where(
                    ProgressRecord.project_id.in_(project_ids),
                    or_(
                        ProgressRecord.source == "manual_confirmation",
                        ProgressRecord.approval_status.in_(("approved", "corrected")),
                    ),
                )
                .order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
            )
        )
        .scalars()
        .all()
    )

    latest_manual_by_act: dict[int, float] = {}
    latest_approved_ai_by_act: dict[int, float] = {}
    for rec in prs:
        if rec.source == "manual_confirmation" and rec.activity_id not in latest_manual_by_act:
            latest_manual_by_act[rec.activity_id] = float(rec.progress_percentage)
        elif (
            rec.source == "ai_estimate"
            and rec.activity_id not in latest_approved_ai_by_act
        ):
            latest_approved_ai_by_act[rec.activity_id] = float(
                rec.approved_progress_percentage
                if rec.approved_progress_percentage is not None
                else rec.progress_percentage
            )

    act_progress_map: dict[int, float] = {}
    sum_by_proj: dict[int, float] = defaultdict(float)
    cnt_by_proj: dict[int, int] = defaultdict(int)
    for act in acts:
        if act.id in latest_manual_by_act:
            pct = latest_manual_by_act[act.id]
        elif act.id in latest_approved_ai_by_act:
            pct = latest_approved_ai_by_act[act.id]
        else:
            pct = float(act.progress or 0.0)
        act_progress_map[act.id] = round(pct, 2)
        sum_by_proj[act.project_id] += pct
        cnt_by_proj[act.project_id] += 1

    avg_by_proj = {
        pid: round(sum_by_proj[pid] / cnt_by_proj[pid], 2)
        if cnt_by_proj[pid] > 0
        else 0.0
        for pid in project_ids
    }
    return avg_by_proj, dict(cnt_by_proj), act_progress_map


async def get_admin_overview(db: AsyncSession) -> AdminOverviewResponse:
    """Return platform-wide statistics and chart datasets from live PostgreSQL records."""
    role_rows = (
        await db.execute(select(User.role, func.count(User.id)).group_by(User.role))
    ).all()
    role_counts = {str(r): int(c) for r, c in role_rows}
    total_pm = role_counts.get(UserRole.PROJECT_MANAGER.value, 0)
    total_eng = role_counts.get(UserRole.SITE_ENGINEER.value, 0)
    total_admin = role_counts.get(UserRole.SUPER_ADMIN.value, 0)
    total_users = sum(role_counts.values())

    proj_status_rows = (
        await db.execute(select(Project.status, func.count(Project.id)).group_by(Project.status))
    ).all()
    proj_status_counts = {str(s): int(c) for s, c in proj_status_rows}
    total_projects = sum(proj_status_counts.values())
    active_projects = proj_status_counts.get("active", 0)

    total_activities = int(
        (await db.execute(select(func.count(Activity.id)))).scalar_one()
    )
    total_evidences = int(
        (await db.execute(select(func.count(Evidence.id)))).scalar_one()
    )

    job_status_rows = (
        await db.execute(
            select(AnalysisJob.status, func.count(AnalysisJob.id)).group_by(
                AnalysisJob.status
            )
        )
    ).all()
    job_status_counts = {str(s): int(c) for s, c in job_status_rows}
    total_analyses = sum(job_status_counts.values())

    pending_ev_reviews = int(
        (
            await db.execute(
                select(func.count(Evidence.id)).where(Evidence.review_status == "pending")
            )
        ).scalar_one()
    )
    pending_ai_reviews = int(
        (
            await db.execute(
                select(func.count(ProgressRecord.id)).where(
                    ProgressRecord.source == "ai_estimate",
                    ProgressRecord.approval_status == "pending_approval",
                )
            )
        ).scalar_one()
    )

    # Count distinct activities whose latest DelayAssessment has status == 'delayed'
    latest_delay_rows = (
        await db.execute(
            select(DelayAssessment.activity_id, DelayAssessment.status)
            .distinct(DelayAssessment.activity_id)
            .order_by(
                DelayAssessment.activity_id,
                DelayAssessment.assessed_at.desc(),
                DelayAssessment.id.desc(),
            )
        )
    ).all()
    delayed_activities = sum(1 for _, st in latest_delay_rows if st == "delayed")

    ev_date_col = cast(Evidence.uploaded_at, Date)
    ev_over_time_rows = (
        await db.execute(
            select(ev_date_col, func.count(Evidence.id))
            .group_by(ev_date_col)
            .order_by(ev_date_col.asc())
        )
    ).all()

    recent_projects = list(
        (
            await db.execute(
                select(Project).order_by(Project.id.desc()).limit(10)
            )
        )
        .scalars()
        .all()
    )
    recent_ids = [p.id for p in recent_projects]
    avg_by_proj, cnt_by_proj, _ = await _compute_authoritative_progress_by_project(
        db, recent_ids
    )

    return AdminOverviewResponse(
        total_users=total_users,
        total_project_managers=total_pm,
        total_site_engineers=total_eng,
        total_super_admins=total_admin,
        total_projects=total_projects,
        active_projects=active_projects,
        total_activities=total_activities,
        total_evidences=total_evidences,
        total_analyses=total_analyses,
        pending_manager_reviews=pending_ev_reviews + pending_ai_reviews,
        delayed_activities=delayed_activities,
        users_by_role=[
            AdminChartDatum(label="project_manager", value=total_pm),
            AdminChartDatum(label="site_engineer", value=total_eng),
            AdminChartDatum(label="super_admin", value=total_admin),
        ],
        projects_by_status=[
            AdminChartDatum(label=k, value=v)
            for k, v in sorted(proj_status_counts.items())
        ],
        evidence_uploads_over_time=[
            AdminChartDatum(label=d.isoformat(), value=int(c))
            for d, c in ev_over_time_rows
            if d is not None
        ],
        analyses_by_status=[
            AdminChartDatum(label=k, value=v)
            for k, v in sorted(job_status_counts.items())
        ],
        project_progress_overview=[
            AdminProjectProgressDatum(
                project_id=p.id,
                name=p.name,
                status=p.status,
                overall_progress=avg_by_proj.get(p.id, 0.0),
                activity_count=cnt_by_proj.get(p.id, 0),
            )
            for p in recent_projects
        ],
    )


async def list_admin_users(
    db: AsyncSession,
    search: str | None = None,
    role: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminUserItem]:
    """List registered users with pagination, search, role filter, and batched project links."""
    base_q = select(User)
    count_q = select(func.count(User.id))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        cond = or_(User.username.ilike(pat), User.email.ilike(pat))
        base_q = base_q.where(cond)
        count_q = count_q.where(cond)
    if role and role.strip():
        base_q = base_q.where(User.role == role.strip())
        count_q = count_q.where(User.role == role.strip())

    total = int((await db.execute(count_q)).scalar_one())
    users = list(
        (
            await db.execute(
                base_q.order_by(User.created_at.desc(), User.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    user_ids = [u.id for u in users]

    owned_counts: dict[int, int] = {}
    assigned_map: dict[int, list[AdminProjectRef]] = defaultdict(list)
    if user_ids:
        owned_rows = (
            await db.execute(
                select(Project.created_by_id, func.count(Project.id))
                .where(Project.created_by_id.in_(user_ids))
                .group_by(Project.created_by_id)
            )
        ).all()
        owned_counts = {int(uid): int(cnt) for uid, cnt in owned_rows}

        assign_rows = (
            await db.execute(
                select(ProjectAssignment.engineer_id, Project.id, Project.name)
                .join(Project, Project.id == ProjectAssignment.project_id)
                .where(ProjectAssignment.engineer_id.in_(user_ids))
                .order_by(Project.id.asc())
            )
        ).all()
        for uid, pid, pname in assign_rows:
            assigned_map[int(uid)].append(AdminProjectRef(id=pid, name=pname))

    items = [
        AdminUserItem(
            id=u.id,
            username=u.username,
            email=u.email,
            role=u.role,
            created_at=u.created_at,
            owned_projects_count=owned_counts.get(u.id, 0),
            assigned_projects=assigned_map.get(u.id, []),
        )
        for u in users
    ]
    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def _hydrate_admin_project_items(
    db: AsyncSession,
    projects: list[Project],
) -> list[AdminProjectItem]:
    if not projects:
        return []
    proj_ids = [p.id for p in projects]
    owner_ids = list({p.created_by_id for p in projects})

    owners = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_(owner_ids)))
        )
        .scalars()
        .all()
    }

    assign_rows = (
        await db.execute(
            select(ProjectAssignment.project_id, User)
            .join(User, User.id == ProjectAssignment.engineer_id)
            .where(ProjectAssignment.project_id.in_(proj_ids))
            .order_by(User.id.asc())
        )
    ).all()
    engineers_by_proj: dict[int, list[AdminUserRef]] = defaultdict(list)
    for pid, u in assign_rows:
        engineers_by_proj[int(pid)].append(_to_user_ref(u))

    ms_counts = {
        int(pid): int(cnt)
        for pid, cnt in (
            await db.execute(
                select(Milestone.project_id, func.count(Milestone.id))
                .where(Milestone.project_id.in_(proj_ids))
                .group_by(Milestone.project_id)
            )
        ).all()
    }
    ev_counts = {
        int(pid): int(cnt)
        for pid, cnt in (
            await db.execute(
                select(Evidence.project_id, func.count(Evidence.id))
                .where(Evidence.project_id.in_(proj_ids))
                .group_by(Evidence.project_id)
            )
        ).all()
    }
    baselines = {
        su.project_id: AdminScheduleVersionRef(
            id=su.id,
            version_number=su.version_number,
            status=su.status,
            is_current_baseline=su.is_current_baseline,
            approved_at=su.approved_at,
        )
        for su in (
            await db.execute(
                select(ScheduleUpload).where(
                    ScheduleUpload.project_id.in_(proj_ids),
                    ScheduleUpload.is_current_baseline.is_(True),
                )
            )
        )
        .scalars()
        .all()
    }
    avg_by_proj, act_cnt_by_proj, _ = await _compute_authoritative_progress_by_project(
        db, proj_ids
    )

    return [
        AdminProjectItem(
            id=p.id,
            name=p.name,
            description=p.description,
            location=p.location,
            status=p.status,
            planned_start_date=p.planned_start_date,
            planned_end_date=p.planned_end_date,
            site_latitude=p.site_latitude,
            site_longitude=p.site_longitude,
            geofence_radius_meters=p.geofence_radius_meters,
            created_at=p.created_at,
            owner=_to_user_ref(owners[p.created_by_id]),
            assigned_engineers=engineers_by_proj.get(p.id, []),
            overall_progress=avg_by_proj.get(p.id, 0.0),
            activity_count=act_cnt_by_proj.get(p.id, 0),
            milestone_count=ms_counts.get(p.id, 0),
            evidence_count=ev_counts.get(p.id, 0),
            current_schedule_version=baselines.get(p.id),
        )
        for p in projects
    ]


async def list_admin_projects(
    db: AsyncSession,
    search: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminProjectItem]:
    """List every project platform-wide regardless of manager ownership."""
    base_q = select(Project)
    count_q = select(func.count(Project.id))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        cond = or_(Project.name.ilike(pat), Project.location.ilike(pat))
        base_q = base_q.where(cond)
        count_q = count_q.where(cond)
    if status and status.strip():
        base_q = base_q.where(Project.status == status.strip())
        count_q = count_q.where(Project.status == status.strip())

    total = int((await db.execute(count_q)).scalar_one())
    projects = list(
        (
            await db.execute(
                base_q.order_by(Project.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    items = await _hydrate_admin_project_items(db, projects)
    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def get_admin_project_detail(
    db: AsyncSession,
    project_id: int,
) -> AdminProjectDetailResponse:
    """Inspect complete project details across schedules, activities, milestones, delays, and evidence."""
    project = (
        await db.execute(select(Project).where(Project.id == project_id))
    ).scalar_one_or_none()
    if project is None:
        from app.services.project_service import ProjectNotFoundError

        raise ProjectNotFoundError("Project not found.")

    project_item = (await _hydrate_admin_project_items(db, [project]))[0]
    _, _, act_pct_map = await _compute_authoritative_progress_by_project(db, [project.id])

    activities = list(
        (
            await db.execute(
                select(Activity)
                .where(Activity.project_id == project.id)
                .order_by(Activity.planned_start_date.asc(), Activity.id.asc())
            )
        )
        .scalars()
        .all()
    )
    latest_delays = {
        int(aid): (st, var)
        for aid, st, var in (
            await db.execute(
                select(
                    DelayAssessment.activity_id,
                    DelayAssessment.status,
                    DelayAssessment.variance_days,
                )
                .where(DelayAssessment.project_id == project.id)
                .distinct(DelayAssessment.activity_id)
                .order_by(
                    DelayAssessment.activity_id,
                    DelayAssessment.assessed_at.desc(),
                    DelayAssessment.id.desc(),
                )
            )
        ).all()
    }
    milestones = list(
        (
            await db.execute(
                select(Milestone)
                .where(Milestone.project_id == project.id)
                .order_by(Milestone.planned_date.asc(), Milestone.id.asc())
            )
        )
        .scalars()
        .all()
    )
    schedules_page = await list_admin_schedules(db, project_id=project.id, page=1, page_size=50)
    evidences_page = await list_admin_evidence(db, project_id=project.id, page=1, page_size=25)

    return AdminProjectDetailResponse(
        project=project_item,
        activities=[
            AdminActivityDetailItem(
                id=a.id,
                name=a.name,
                description=a.description,
                planned_start_date=a.planned_start_date,
                planned_end_date=a.planned_end_date,
                status=a.status,
                authoritative_progress=act_pct_map.get(a.id, float(a.progress or 0.0)),
                latest_delay_status=latest_delays.get(a.id, (None, None))[0],
                latest_variance_days=latest_delays.get(a.id, (None, None))[1],
            )
            for a in activities
        ],
        milestones=[
            AdminMilestoneDetailItem(
                id=m.id,
                name=m.name,
                planned_date=m.planned_date,
                actual_date=m.actual_date,
                status=m.status,
            )
            for m in milestones
        ],
        schedules=schedules_page.items,
        recent_evidences=evidences_page.items,
    )


async def list_admin_schedules(
    db: AsyncSession,
    project_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminScheduleItem]:
    """List uploaded schedule versions across all projects."""
    base_q = select(ScheduleUpload)
    count_q = select(func.count(ScheduleUpload.id))
    if project_id is not None:
        base_q = base_q.where(ScheduleUpload.project_id == project_id)
        count_q = count_q.where(ScheduleUpload.project_id == project_id)
    if status and status.strip():
        base_q = base_q.where(ScheduleUpload.status == status.strip())
        count_q = count_q.where(ScheduleUpload.status == status.strip())

    total = int((await db.execute(count_q)).scalar_one())
    uploads = list(
        (
            await db.execute(
                base_q.order_by(ScheduleUpload.created_at.desc(), ScheduleUpload.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    proj_ids = list({u.project_id for u in uploads})
    user_ids = list(
        {
            uid
            for u in uploads
            for uid in (u.uploaded_by_id, u.approved_by_id)
            if uid is not None
        }
    )

    proj_names = (
        dict(
            (
                await db.execute(
                    select(Project.id, Project.name).where(Project.id.in_(proj_ids))
                )
            ).all()
        )
        if proj_ids
        else {}
    )
    users_map = (
        {
            u.id: u
            for u in (
                await db.execute(select(User).where(User.id.in_(user_ids)))
            )
            .scalars()
            .all()
        }
        if user_ids
        else {}
    )

    items = [
        AdminScheduleItem(
            id=su.id,
            project_id=su.project_id,
            project_name=proj_names.get(su.project_id, f"Project #{su.project_id}"),
            version_number=su.version_number,
            is_current_baseline=su.is_current_baseline,
            status=su.status,
            original_filename=su.original_filename,
            file_type=su.file_type,
            file_size=su.file_size,
            uploaded_by=_to_user_ref(users_map.get(su.uploaded_by_id)),
            approved_by=_to_user_ref(users_map.get(su.approved_by_id)),
            created_at=su.created_at,
            approved_at=su.approved_at,
            superseded_at=su.superseded_at,
            extracted_payload=su.extracted_payload or {},
            approved_payload=su.approved_payload,
        )
        for su in uploads
    ]
    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def list_admin_evidence(
    db: AsyncSession,
    project_id: int | None = None,
    media_type: str | None = None,
    location_status: str | None = None,
    review_status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminEvidenceItem]:
    """List uploaded photo/video evidence across every project with batched metadata."""
    base_q = select(Evidence)
    count_q = select(func.count(Evidence.id))
    if project_id is not None:
        base_q = base_q.where(Evidence.project_id == project_id)
        count_q = count_q.where(Evidence.project_id == project_id)
    if media_type and media_type.strip():
        base_q = base_q.where(Evidence.media_type == media_type.strip())
        count_q = count_q.where(Evidence.media_type == media_type.strip())
    if location_status and location_status.strip():
        base_q = base_q.where(Evidence.location_verification_status == location_status.strip())
        count_q = count_q.where(Evidence.location_verification_status == location_status.strip())
    if review_status and review_status.strip():
        base_q = base_q.where(Evidence.review_status == review_status.strip())
        count_q = count_q.where(Evidence.review_status == review_status.strip())

    total = int((await db.execute(count_q)).scalar_one())
    evidences = list(
        (
            await db.execute(
                base_q.order_by(Evidence.uploaded_at.desc(), Evidence.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    proj_ids = list({e.project_id for e in evidences})
    act_ids = list({e.activity_id for e in evidences})
    user_ids = list({e.uploaded_by_id for e in evidences})
    ev_ids = [e.id for e in evidences]

    proj_names = (
        dict((await db.execute(select(Project.id, Project.name).where(Project.id.in_(proj_ids)))).all())
        if proj_ids
        else {}
    )
    act_names = (
        dict((await db.execute(select(Activity.id, Activity.name).where(Activity.id.in_(act_ids)))).all())
        if act_ids
        else {}
    )
    users_map = (
        {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()}
        if user_ids
        else {}
    )
    job_statuses: dict[int, str] = {}
    if ev_ids:
        job_rows = (
            await db.execute(
                select(AnalysisJob.evidence_id, AnalysisJob.status)
                .where(AnalysisJob.evidence_id.in_(ev_ids))
                .order_by(AnalysisJob.id.desc())
            )
        ).all()
        for eid, st in job_rows:
            if eid not in job_statuses:
                job_statuses[int(eid)] = str(st)

    items = [
        AdminEvidenceItem(
            id=ev.id,
            project_id=ev.project_id,
            project_name=proj_names.get(ev.project_id, f"Project #{ev.project_id}"),
            activity_id=ev.activity_id,
            activity_name=act_names.get(ev.activity_id, f"Activity #{ev.activity_id}"),
            uploaded_by=_to_user_ref(users_map[ev.uploaded_by_id]),
            original_filename=ev.original_filename,
            media_type=ev.media_type,
            mime_type=ev.mime_type,
            file_size=ev.file_size,
            captured_at=ev.captured_at,
            uploaded_at=ev.uploaded_at,
            latitude=ev.latitude,
            longitude=ev.longitude,
            gps_accuracy_meters=ev.gps_accuracy_meters,
            distance_meters=ev.distance_meters,
            location_verification_status=ev.location_verification_status,
            review_status=ev.review_status,
            review_notes=ev.review_notes,
            reviewed_at=ev.reviewed_at,
            ai_processing_status=job_statuses.get(ev.id),
        )
        for ev in evidences
    ]
    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def list_admin_analyses(
    db: AsyncSession,
    project_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminAnalysisItem]:
    """List AI analysis jobs, structured results, and linked manager approval statuses."""
    base_q = select(AnalysisJob)
    count_q = select(func.count(AnalysisJob.id))
    if project_id is not None:
        base_q = base_q.where(AnalysisJob.project_id == project_id)
        count_q = count_q.where(AnalysisJob.project_id == project_id)
    if status and status.strip():
        base_q = base_q.where(AnalysisJob.status == status.strip())
        count_q = count_q.where(AnalysisJob.status == status.strip())

    total = int((await db.execute(count_q)).scalar_one())
    jobs = list(
        (
            await db.execute(
                base_q.order_by(AnalysisJob.created_at.desc(), AnalysisJob.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )

    proj_ids = list({j.project_id for j in jobs})
    act_ids = list({j.activity_id for j in jobs})
    ev_ids = list({j.evidence_id for j in jobs})
    user_ids = list({j.requested_by_id for j in jobs})
    job_ids = [j.id for j in jobs]

    proj_names = (
        dict((await db.execute(select(Project.id, Project.name).where(Project.id.in_(proj_ids)))).all())
        if proj_ids
        else {}
    )
    act_names = (
        dict((await db.execute(select(Activity.id, Activity.name).where(Activity.id.in_(act_ids)))).all())
        if act_ids
        else {}
    )
    ev_names = (
        dict((await db.execute(select(Evidence.id, Evidence.original_filename).where(Evidence.id.in_(ev_ids)))).all())
        if ev_ids
        else {}
    )
    users_map = (
        {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()}
        if user_ids
        else {}
    )
    ai_prs_by_job = (
        {
            r.analysis_job_id: r
            for r in (
                await db.execute(
                    select(ProgressRecord).where(
                        ProgressRecord.analysis_job_id.in_(job_ids),
                        ProgressRecord.source == "ai_estimate",
                    )
                )
            )
            .scalars()
            .all()
        }
        if job_ids
        else {}
    )
    results_by_job: dict[int, AnalysisResult] = {}
    if proj_ids:
        all_res = (
            await db.execute(
                select(AnalysisResult)
                .where(AnalysisResult.project_id.in_(proj_ids))
                .order_by(AnalysisResult.id.desc())
            )
        ).scalars().all()
        for r in all_res:
            jid = (r.result or {}).get("analysis_job_id") if isinstance(r.result, dict) else None
            if isinstance(jid, int) and jid in job_ids and jid not in results_by_job:
                results_by_job[jid] = r

    items: list[AdminAnalysisItem] = []
    for job in jobs:
        ar = results_by_job.get(job.id)
        pr = ai_prs_by_job.get(job.id)
        res_dict = ar.result if (ar and isinstance(ar.result, dict)) else None
        items.append(
            AdminAnalysisItem(
                job_id=job.id,
                project_id=job.project_id,
                project_name=proj_names.get(job.project_id, f"Project #{job.project_id}"),
                activity_id=job.activity_id,
                activity_name=act_names.get(job.activity_id, f"Activity #{job.activity_id}"),
                evidence_id=job.evidence_id,
                evidence_filename=ev_names.get(job.evidence_id, f"Evidence #{job.evidence_id}"),
                requested_by=_to_user_ref(users_map[job.requested_by_id]),
                status=job.status,
                provider_name=job.provider_name,
                failure_reason=job.failure_reason,
                created_at=job.created_at,
                started_at=job.started_at,
                completed_at=job.completed_at,
                observed_stage=res_dict.get("observed_stage") if res_dict else None,
                overall_confidence=ar.confidence if ar else None,
                ai_estimated_progress=float(pr.progress_percentage) if pr else None,
                ai_approval_status=pr.approval_status if pr else None,
                approved_progress_percentage=pr.approved_progress_percentage if pr else None,
                reviewed_at=pr.reviewed_at if pr else None,
                result_payload=res_dict,
            )
        )

    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def list_admin_progress(
    db: AsyncSession,
    project_id: int | None = None,
    source: str | None = None,
    approval_status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminProgressItem]:
    """List progress records platform-wide with manager approval metadata."""
    base_q = select(ProgressRecord)
    count_q = select(func.count(ProgressRecord.id))
    if project_id is not None:
        base_q = base_q.where(ProgressRecord.project_id == project_id)
        count_q = count_q.where(ProgressRecord.project_id == project_id)
    if source and source.strip():
        base_q = base_q.where(ProgressRecord.source == source.strip())
        count_q = count_q.where(ProgressRecord.source == source.strip())
    if approval_status and approval_status.strip():
        base_q = base_q.where(ProgressRecord.approval_status == approval_status.strip())
        count_q = count_q.where(ProgressRecord.approval_status == approval_status.strip())

    total = int((await db.execute(count_q)).scalar_one())
    records = list(
        (
            await db.execute(
                base_q.order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    proj_ids = list({r.project_id for r in records})
    act_ids = list({r.activity_id for r in records})
    user_ids = list(
        {uid for r in records for uid in (r.recorded_by_id, r.reviewed_by_id) if uid is not None}
    )

    proj_names = (
        dict((await db.execute(select(Project.id, Project.name).where(Project.id.in_(proj_ids)))).all())
        if proj_ids
        else {}
    )
    act_names = (
        dict((await db.execute(select(Activity.id, Activity.name).where(Activity.id.in_(act_ids)))).all())
        if act_ids
        else {}
    )
    users_map = (
        {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()}
        if user_ids
        else {}
    )

    items = [
        AdminProgressItem(
            id=r.id,
            project_id=r.project_id,
            project_name=proj_names.get(r.project_id, f"Project #{r.project_id}"),
            activity_id=r.activity_id,
            activity_name=act_names.get(r.activity_id, f"Activity #{r.activity_id}"),
            evidence_id=r.evidence_id,
            analysis_job_id=r.analysis_job_id,
            schedule_version_id=r.schedule_version_id,
            source=r.source,
            approval_status=r.approval_status,
            progress_percentage=r.progress_percentage,
            approved_progress_percentage=r.approved_progress_percentage,
            confidence_score=r.confidence_score,
            recorded_by=_to_user_ref(users_map.get(r.recorded_by_id)),
            reviewed_by=_to_user_ref(users_map.get(r.reviewed_by_id)),
            recorded_at=r.recorded_at,
            reviewed_at=r.reviewed_at,
            notes=r.notes,
        )
        for r in records
    ]
    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def list_admin_delays(
    db: AsyncSession,
    project_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminDelayItem]:
    """List deterministic delay assessments across all projects."""
    base_q = select(DelayAssessment)
    count_q = select(func.count(DelayAssessment.id))
    if project_id is not None:
        base_q = base_q.where(DelayAssessment.project_id == project_id)
        count_q = count_q.where(DelayAssessment.project_id == project_id)
    if status and status.strip():
        base_q = base_q.where(DelayAssessment.status == status.strip())
        count_q = count_q.where(DelayAssessment.status == status.strip())

    total = int((await db.execute(count_q)).scalar_one())
    delays = list(
        (
            await db.execute(
                base_q.order_by(DelayAssessment.assessed_at.desc(), DelayAssessment.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    proj_ids = list({d.project_id for d in delays})
    act_ids = list({d.activity_id for d in delays})

    proj_names = (
        dict((await db.execute(select(Project.id, Project.name).where(Project.id.in_(proj_ids)))).all())
        if proj_ids
        else {}
    )
    act_map = (
        {
            a.id: a
            for a in (await db.execute(select(Activity).where(Activity.id.in_(act_ids)))).scalars().all()
        }
        if act_ids
        else {}
    )

    items = [
        AdminDelayItem(
            id=d.id,
            project_id=d.project_id,
            project_name=proj_names.get(d.project_id, f"Project #{d.project_id}"),
            activity_id=d.activity_id,
            activity_name=act_map[d.activity_id].name if d.activity_id in act_map else f"Activity #{d.activity_id}",
            planned_start_date=act_map[d.activity_id].planned_start_date,
            planned_end_date=act_map[d.activity_id].planned_end_date,
            schedule_version_id=d.schedule_version_id,
            variance_days=d.variance_days,
            status=d.status,
            explanation=d.explanation,
            assessed_at=d.assessed_at,
        )
        for d in delays
        if d.activity_id in act_map
    ]
    return AdminPaginatedResponse(total=total, page=page, page_size=page_size, items=items)


async def list_admin_activity_logs(
    db: AsyncSession,
    project_id: int | None = None,
    action_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminPaginatedResponse[AdminActivityLogItem]:
    """List real audit records from evidence_review_events (only dedicated audit table in schema)."""
    base_q = select(EvidenceReviewEvent)
    count_q = select(func.count(EvidenceReviewEvent.id))
    if project_id is not None:
        base_q = base_q.where(EvidenceReviewEvent.project_id == project_id)
        count_q = count_q.where(EvidenceReviewEvent.project_id == project_id)
    if action_type and action_type.strip():
        base_q = base_q.where(EvidenceReviewEvent.action_type == action_type.strip())
        count_q = count_q.where(EvidenceReviewEvent.action_type == action_type.strip())

    total = int((await db.execute(count_q)).scalar_one())
    events = list(
        (
            await db.execute(
                base_q.order_by(EvidenceReviewEvent.created_at.desc(), EvidenceReviewEvent.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    proj_ids = list({ev.project_id for ev in events})
    user_ids = list({ev.acted_by_id for ev in events if ev.acted_by_id is not None})

    proj_names = (
        dict((await db.execute(select(Project.id, Project.name).where(Project.id.in_(proj_ids)))).all())
        if proj_ids
        else {}
    )
    users_map = (
        {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()}
        if user_ids
        else {}
    )

    items = [
        AdminActivityLogItem(
            id=ev.id,
            project_id=ev.project_id,
            project_name=proj_names.get(ev.project_id, f"Project #{ev.project_id}"),
            evidence_id=ev.evidence_id,
            action_type=ev.action_type,
            previous_review_status=ev.previous_review_status,
            new_review_status=ev.new_review_status,
            notes=ev.notes,
            acted_by=_to_user_ref(users_map.get(ev.acted_by_id)),
            created_at=ev.created_at,
        )
        for ev in events
    ]
    return AdminPaginatedResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
        note="Backed by existing evidence_review_events audit table; SiteSightAI does not persist separate global auth or general CRUD audit logs.",
    )
