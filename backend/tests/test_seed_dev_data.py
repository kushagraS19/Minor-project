import asyncio
from pathlib import Path

import cv2
import httpx
from PIL import Image
from sqlalchemy import select

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.db.seed_dev_data import (
    DEV_SEED_PASSWORD,
    OBSOLETE_SEED_EMAILS,
    seed_development_data,
)
from app.main import app
from app.models.activity import Activity
from app.models.delay_assessment import DelayAssessment
from app.models.evidence import Evidence
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.models.user import User


def test_seed_dev_data_two_accounts_media_and_idempotency():
    """Verify exactly 2 demo accounts, auth, project access, playable media, consistency, and idempotency."""

    async def run():
        try:
            # 1. Re-running seed script must remain strictly idempotent
            rerun = await seed_development_data()
            assert all(count == 0 for count in rerun.values()), rerun

            # 2. Verify only the 2 target demo accounts exist (obsolete 4 removed cleanly)
            async with AsyncSessionLocal() as session:
                demo_users = (
                    await session.execute(
                        select(User).where(User.email.like("%@sitesight.dev"))
                    )
                ).scalars().all()
                assert sorted(u.email for u in demo_users) == [
                    "amit.sharma@sitesight.dev",
                    "rajesh.verma@sitesight.dev",
                ]
                obsolete_left = (
                    await session.execute(
                        select(User).where(User.email.in_(OBSOLETE_SEED_EMAILS))
                    )
                ).scalars().all()
                assert obsolete_left == []

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                pm_login = await client.post(
                    "/api/auth/login",
                    json={"email": "rajesh.verma@sitesight.dev", "password": DEV_SEED_PASSWORD},
                )
                assert pm_login.status_code == 200
                pm_tok = pm_login.json()["access_token"]

                eng_login = await client.post(
                    "/api/auth/login",
                    json={"email": "amit.sharma@sitesight.dev", "password": DEV_SEED_PASSWORD},
                )
                assert eng_login.status_code == 200
                eng_tok = eng_login.json()["access_token"]

                pm_projects = (
                    await client.get(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()
                eng_assigned = (
                    await client.get(
                        "/api/projects/assigned",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                    )
                ).json()

                expected_names = {
                    "Narmada Greens Residency - Tower A",
                    "Arera Commerce Plaza",
                    "Mahakal Ring Road Widening - Package II",
                }
                pm_demo_projects = {p["name"]: p for p in pm_projects if p["name"] in expected_names}
                eng_demo_projects = {p["name"]: p for p in eng_assigned if p["name"] in expected_names}
                assert set(pm_demo_projects.keys()) == expected_names
                assert set(eng_demo_projects.keys()) == expected_names

                # 3. Engineer can view activities & evidence but cannot access manager-only routes
                indore = pm_demo_projects["Narmada Greens Residency - Tower A"]
                assert (
                    await client.get(
                        f"/api/projects/{indore['id']}/activities",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                    )
                ).status_code == 200
                assert (
                    await client.get(
                        f"/api/projects/{indore['id']}/schedule/comparison",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                    )
                ).status_code == 403
                assert (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                        json={
                            "name": "Unauthorized Project",
                            "planned_start_date": "2026-12-01",
                            "planned_end_date": "2027-01-01",
                        },
                    )
                ).status_code == 403

                # 4. Schedule comparison, official progress vs pending AI, and evidence files on disk
                indore_cmp = (
                    await client.get(
                        f"/api/projects/{indore['id']}/schedule/comparison?evaluation_date=2026-12-17",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()
                assert indore_cmp["total_activities"] == 12
                assert indore_cmp["baseline_approved"] is True
                assert indore_cmp["delayed_activities"] >= 1
                upper_act = next(
                    a
                    for a in indore_cmp["activities"]
                    if a["name"] == "Upper Floors 1-3 RCC Superstructure"
                )
                assert upper_act["actual_progress"] == 38.0
                assert upper_act["progress_source"] == "manual_confirmation"
                assert upper_act["ai_estimated_progress"] is not None

                upload_root = Path(settings.UPLOAD_DIR).resolve()
                photo_checked = 0
                video_checked = 0
                async with AsyncSessionLocal() as session:
                    for proj_name, exp_acts in (
                        ("Narmada Greens Residency - Tower A", 12),
                        ("Arera Commerce Plaza", 11),
                        ("Mahakal Ring Road Widening - Package II", 10),
                    ):
                        proj = pm_demo_projects[proj_name]
                        proj_id = proj["id"]
                        assert (await session.get(Project, proj_id)) is not None

                        acts = (
                            await session.execute(
                                select(Activity).where(Activity.project_id == proj_id)
                            )
                        ).scalars().all()
                        delays = (
                            await session.execute(
                                select(DelayAssessment).where(
                                    DelayAssessment.project_id == proj_id
                                )
                            )
                        ).scalars().all()
                        prs = (
                            await session.execute(
                                select(ProgressRecord).where(
                                    ProgressRecord.project_id == proj_id
                                )
                            )
                        ).scalars().all()
                        evs = (
                            await session.execute(
                                select(Evidence).where(Evidence.project_id == proj_id)
                            )
                        ).scalars().all()

                        assert len(acts) == exp_acts
                        assert len(delays) == exp_acts
                        assert len(prs) > 0
                        assert len(evs) >= 3

                        for ev in evs:
                            assert ev.file_path.startswith("seed/media/")
                            full_path = upload_root / ev.file_path
                            assert full_path.exists()
                            assert full_path.stat().st_size == ev.file_size
                            if ev.media_type == "photo":
                                with Image.open(full_path) as im:
                                    im.verify()
                                photo_checked += 1
                            else:
                                cap = cv2.VideoCapture(str(full_path))
                                assert cap.isOpened()
                                ok, _ = cap.read()
                                cap.release()
                                assert ok
                                video_checked += 1

                assert photo_checked >= 8
                assert video_checked >= 2
        finally:
            await engine.dispose()

    asyncio.run(run())
