"""Idempotent development seed script for SiteSightAI.

Populates a clean demonstration environment with:
- 2 demo users (1 Project Manager, 1 Site Engineer)
- 3 Indian construction projects (Indore, Bhopal, Ujjain)
- Construction schedules, milestones, progress records, and delay assessments
- Authentic royalty-free construction photos and videos stored locally under uploads/seed/media/

Usage (from inside backend/):
    python -m app.db.seed_dev_data
"""

import asyncio
from datetime import date, datetime, time, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

import app.main  # noqa: F401 - ensure standard module initialization order
from app.core.config import settings
from app.core.security import hash_password
from app.db.database import AsyncSessionLocal, engine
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
from app.schemas.vision import ConstructionStage
from app.services.delay_service import evaluate_activity_delay
from app.services.evidence_service import calculate_haversine_distance_meters
from app.services.progress_aggregation_service import (
    VISION_ANALYSIS_TYPE,
    aggregate_and_persist_ai_progress,
)

# Development-only credential for seeded demo accounts (never use in production)
DEV_SEED_PASSWORD = "SiteSightDev#2026"
EVALUATION_DATE = date(2026, 12, 17)

OBSOLETE_SEED_EMAILS = (
    "priya.nair@sitesight.dev",
    "sneha.patel@sitesight.dev",
    "rohit.deshmukh@sitesight.dev",
    "kiran.joshi@sitesight.dev",
)

SEED_USERS = [
    {
        "username": "rajesh.verma",
        "email": "rajesh.verma@sitesight.dev",
        "role": UserRole.PROJECT_MANAGER.value,
    },
    {
        "username": "amit.sharma",
        "email": "amit.sharma@sitesight.dev",
        "role": UserRole.SITE_ENGINEER.value,
    },
]

# Royalty-free Wikimedia Commons photographs & videos downloaded locally into uploads/seed/media/
SEED_MEDIA_SOURCES: dict[str, dict[str, str]] = {
    "excavation_heavy_machinery_site.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (CC BY 2.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/c/c9/2022-09-19_XR_Potsdamer_Platz_5822-20220919-13-03-30_%2852376667576%29.jpg",
    },
    "concrete_slab_superstructure_site.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (CC BY-SA 2.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/3/34/-2010-09-10_Construction_of_New_Sainsbury%E2%80%99s_supermarket%2C_Biddulph%2C_Staffordshire.jpg",
    },
    "block_masonry_wall_leveling.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (Public Domain)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/3/35/U.S._Air_Force_Staff_Sgt._Matthew_Morrison_levels_a_concrete_block_at_the_construction_site_of_the_Louisiana_Government_Primary_School_in_Belize_on_April_30%2C_2013_130430-F-FO324-004.jpg",
    },
    "electrical_branch_circuit_wiring.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (CC BY 2.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/1/18/Electricians_terminating_branch_circuit_wiring_in_a_power_substation_in_Queens._08-27-2019_%2848647690926%29.jpg",
    },
    "rebar_steel_reinforcement_site.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (Public Domain)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/7/74/169th_CES_Deployment_for_Training_150629-Z-WT236-030.jpg",
    },
    "interior_gypsum_ceiling_finishing.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (CC BY-SA 4.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/4/4a/Led_spotlu_kademeli_Al%C3%A7%C4%B1pan_asma_tavan_uygulama.jpg",
    },
    "road_paving_asphalt_roller.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (CC BY 4.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/6/61/85th_Street_on-ramp_paving_2026_01.jpg",
    },
    "road_concrete_lane_paving.jpg": {
        "media_type": "photo",
        "mime_type": "image/jpeg",
        "source": "Wikimedia Commons (CC BY 2.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/c/ca/2024_-_Conclu%C3%ADda_concretagem_da_faixa_exclusiva_no_primeiro_trecho_da_Epig.jpg",
    },
    "building_construction_progress_site.webm": {
        "media_type": "video",
        "mime_type": "video/webm",
        "source": "Wikimedia Commons (CC BY-SA 4.0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/5/54/%2820250912%29_Berlin_museum_under_construction_1.webm",
    },
    "deep_foundation_drilling_rig.webm": {
        "media_type": "video",
        "mime_type": "video/webm",
        "source": "Wikimedia Commons (CC0)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/3/34/Deep_foundation_drilling_-_cut_simple.webm",
    },
}


def _assert_safe_dev_database() -> None:
    """Prevent accidental seeding against non-development database targets."""
    parsed = urlparse(settings.DATABASE_URL)
    host = (parsed.hostname or "").lower()
    db_name = (parsed.path or "").lstrip("/").lower()
    if host not in {"localhost", "127.0.0.1", "postgres", "sitesightai-postgres"}:
        raise RuntimeError(
            f"Refusing to run dev seed against non-local host '{host or 'unknown'}'."
        )
    if "prod" in db_name:
        raise RuntimeError(
            f"Refusing to run dev seed against database '{db_name}'."
        )


def _utc_dt(d: date, hour: int = 10, minute: int = 30) -> datetime:
    return datetime.combine(d, time(hour, minute), tzinfo=timezone.utc)


def _ensure_local_seed_media(upload_root: Path) -> dict[str, tuple[str, int, dict[str, str]]]:
    """Ensure genuine downloaded construction photos and videos exist locally in uploads/seed/media."""
    media_dir = upload_root / "seed" / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    headers = {
        "User-Agent": "SiteSightAI-DevSeed/1.0 (https://sitesight.example; dev@sitesight.example)"
    }
    resolved: dict[str, tuple[str, int, dict[str, str]]] = {}

    missing = [name for name in SEED_MEDIA_SOURCES if not (media_dir / name).exists()]
    if missing:
        with httpx.Client(timeout=60.0, headers=headers, follow_redirects=True) as client:
            for fname in missing:
                spec = SEED_MEDIA_SOURCES[fname]
                resp = client.get(spec["url"])
                if resp.status_code != 200:
                    raise RuntimeError(
                        f"Failed to download sample media '{fname}' (HTTP {resp.status_code})."
                    )
                (media_dir / fname).write_bytes(resp.content)

    for fname, spec in SEED_MEDIA_SOURCES.items():
        fpath = media_dir / fname
        if spec["media_type"] == "photo":
            with Image.open(fpath) as im:
                im.verify()
        rel_path = (Path("seed") / "media" / fname).as_posix()
        resolved[fname] = (rel_path, fpath.stat().st_size, spec)
    return resolved


SEED_PROJECTS = [
    {
        "key": "indore_res",
        "owner_email": "rajesh.verma@sitesight.dev",
        "assigned_emails": ["amit.sharma@sitesight.dev"],
        "name": "Narmada Greens Residency - Tower A",
        "description": (
            "G+7 RCC residential apartment complex comprising basement parking, raft and isolated "
            "footings, AAC block masonry, concealed MEP services, waterproofing, and exterior finishing."
        ),
        "location": "Vijay Nagar Sector B, Indore, Madhya Pradesh",
        "site_latitude": 22.7533,
        "site_longitude": 75.8937,
        "geofence_radius_meters": 150.0,
        "planned_start_date": date(2026, 10, 1),
        "planned_end_date": date(2027, 4, 30),
        "status": "active",
        "activities": [
            {
                "name": "Site Clearing & Centerline Setting Out",
                "description": "Plot leveling, boundary fencing, and total-station grid marking.",
                "start": date(2026, 10, 1),
                "end": date(2026, 10, 12),
                "status": "completed",
                "progress_history": [(date(2026, 10, 6), 55.0, "Grid layout verified"), (date(2026, 10, 11), 100.0, "Setting out completed")],
                "delay_reason": None,
            },
            {
                "name": "Deep Excavation & Anti-Termite PCC Bed",
                "description": "Basement pit excavation in murrum strata, dewatering, and M10 PCC bedding.",
                "start": date(2026, 10, 13),
                "end": date(2026, 10, 28),
                "status": "completed",
                "progress_history": [(date(2026, 10, 20), 60.0, "Excavation 60% cleared"), (date(2026, 10, 27), 100.0, "M10 PCC poured")],
                "delay_reason": None,
            },
            {
                "name": "Raft & Isolated RCC Footings",
                "description": "Fe550D rebar tying, cover blocks, and M30 grade foundation concreting.",
                "start": date(2026, 10, 29),
                "end": date(2026, 11, 15),
                "status": "completed",
                "progress_history": [(date(2026, 11, 6), 50.0, "Footing cages inspected"), (date(2026, 11, 14), 100.0, "Foundation curing completed")],
                "delay_reason": None,
            },
            {
                "name": "Plinth Beams & Murrum Backfilling",
                "description": "Plinth beam shuttering, casting, and vibratory soil compaction.",
                "start": date(2026, 11, 16),
                "end": date(2026, 11, 30),
                "status": "completed",
                "progress_history": [(date(2026, 11, 22), 65.0, "Plinth concrete cast"), (date(2026, 11, 29), 100.0, "Plinth compaction verified")],
                "delay_reason": None,
            },
            {
                "name": "Stilt & Ground Floor RCC Columns & Slab",
                "description": "Vertical column reinforcement, MS centering, and stilt slab pour.",
                "start": date(2026, 12, 1),
                "end": date(2026, 12, 20),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 7), 45.0, "All stilt columns cast and deshuttered"),
                    (date(2026, 12, 15), 90.0, "Extra shuttering crew accelerated stilt slab casting ahead of schedule"),
                ],
                "delay_reason": "Extra shuttering gang accelerated RCC slab cycle ahead of schedule.",
            },
            {
                "name": "Upper Floors 1-3 RCC Superstructure",
                "description": "Columns, beams, and two-way slab cycles for floors 1 to 3.",
                "start": date(2026, 12, 5),
                "end": date(2026, 12, 31),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 11), 20.0, "First-floor column starters placed"),
                    (date(2026, 12, 16), 38.0, "First-floor slab formwork underway"),
                ],
                "delay_reason": None,
            },
            {
                "name": "Upper Floors 4-7 RCC Frame",
                "description": "Typical floor RCC column, beam, and slab casting up to terrace level.",
                "start": date(2027, 1, 2),
                "end": date(2027, 2, 10),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "AAC Block Brickwork & Lintel Bands",
                "description": "200mm external and 100mm internal AAC block masonry with seismic lintels.",
                "start": date(2026, 11, 28),
                "end": date(2026, 12, 28),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 8), 25.0, "Stilt perimeter masonry started"),
                    (date(2026, 12, 15), 35.0, "Delayed AAC block pallet delivery and mason shortage"),
                ],
                "delay_reason": "Delayed material delivery of AAC blocks and skilled mason shortage.",
            },
            {
                "name": "Concealed Electrical Conduiting & DB Boxes",
                "description": "Wall chasing, PVC conduits, fan hooks, and distribution board enclosures.",
                "start": date(2026, 12, 1),
                "end": date(2026, 12, 25),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 14), 55.0, "Lower floor conduit drops pressure-checked"),
                ],
                "delay_reason": "Minor wall chasing coordination pending near riser shafts.",
            },
            {
                "name": "Internal Plumbing & SWR Drainage Risers",
                "description": "CPVC water supply lines, uPVC soil/waste stacks, and hydro-testing.",
                "start": date(2027, 1, 10),
                "end": date(2027, 2, 20),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Internal Plastering & Terrace Waterproofing",
                "description": "12mm/15mm cement-sand plastering and brick-bat coba terrace waterproofing.",
                "start": date(2027, 2, 15),
                "end": date(2027, 3, 25),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Vitrified Tiling, Putty & Exterior Emulsion",
                "description": "Floor tiling, dado glazing, acrylic putty, and weather-coat painting.",
                "start": date(2027, 3, 20),
                "end": date(2027, 4, 30),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
        ],
        "milestones": [
            {"name": "Substructure & Plinth Completion", "planned_date": date(2026, 11, 30), "actual_date": date(2026, 11, 29), "status": "completed"},
            {"name": "Stilt Slab & Lower Masonry Gate", "planned_date": date(2026, 12, 20), "actual_date": None, "status": "pending"},
            {"name": "RCC Superstructure Top-Out", "planned_date": date(2027, 2, 10), "actual_date": None, "status": "pending"},
            {"name": "Handover & Snag Clearance", "planned_date": date(2027, 4, 30), "actual_date": None, "status": "pending"},
        ],
        "evidences": [
            {
                "activity": "Deep Excavation & Anti-Termite PCC Bed",
                "filename": "excavation_heavy_machinery_site.jpg",
                "d_lat": 0.00015,
                "d_lon": 0.00012,
                "accuracy": 9.5,
                "captured_date": date(2026, 10, 27),
                "review_status": "approved",
                "review_notes": "Sample demo evidence (Wikimedia Commons CC BY 2.0): basement excavation pit and machinery.",
            },
            {
                "activity": "Stilt & Ground Floor RCC Columns & Slab",
                "filename": "concrete_slab_superstructure_site.jpg",
                "d_lat": 0.00025,
                "d_lon": 0.00020,
                "accuracy": 8.5,
                "captured_date": date(2026, 12, 15),
                "review_status": "approved",
                "review_notes": "Sample demo evidence (Wikimedia Commons CC BY-SA 2.0): RCC slab and columns formwork.",
            },
            {
                "activity": "AAC Block Brickwork & Lintel Bands",
                "filename": "block_masonry_wall_leveling.jpg",
                "d_lat": 0.00030,
                "d_lon": -0.00025,
                "accuracy": 11.0,
                "captured_date": date(2026, 12, 15),
                "review_status": "approved",
                "review_notes": "Sample demo evidence (Wikimedia Commons Public Domain): block masonry course alignment.",
            },
            {
                "activity": "Concealed Electrical Conduiting & DB Boxes",
                "filename": "electrical_branch_circuit_wiring.jpg",
                "d_lat": 0.00550,
                "d_lon": 0.00450,
                "accuracy": 14.0,
                "captured_date": date(2026, 12, 14),
                "review_status": "flagged",
                "review_notes": "Sample demo evidence (Wikimedia Commons CC BY 2.0): flagged outside geofence (>700m from site).",
            },
            {
                "activity": "Upper Floors 1-3 RCC Superstructure",
                "filename": "building_construction_progress_site.webm",
                "d_lat": None,
                "d_lon": None,
                "accuracy": None,
                "captured_date": date(2026, 12, 16),
                "review_status": "approved",
                "review_notes": "Sample demo video (Wikimedia Commons CC BY-SA 4.0): multi-storey structural site progress (GPS not present in source media).",
            },
        ],
        "pending_ai": {
            "activity": "Upper Floors 1-3 RCC Superstructure",
            "evidence_filename": "concrete_slab_superstructure_site.jpg",
            "stage": ConstructionStage.MASONRY.value,
            "scene_description": "Completed RCC footings, cured columns, beams, slab soffit, and initial AAC perimeter masonry.",
            "assessable_components": [
                ("Foundations", "Substructure footings and plinth covered and complete.", 0.92),
                ("Columns", "Cured vertical RCC columns aligned across visible grid.", 0.90),
                ("Beams", "Cast structural beams deshuttered with clean edges.", 0.88),
                ("Slabs", "Stilt and first-floor slab soffit concrete visible.", 0.86),
                ("Brickwork", "Lower-bay AAC masonry courses started along east wall.", 0.82),
            ],
        },
    },
    {
        "key": "bhopal_comm",
        "owner_email": "rajesh.verma@sitesight.dev",
        "assigned_emails": ["amit.sharma@sitesight.dev"],
        "name": "Arera Commerce Plaza",
        "description": (
            "G+4 commercial IT & office building featuring diaphragm shoring, flat-slab RCC frame, "
            "granite lobbies, HT/LT electrical panels, central chilled-water HVAC, and modular interiors."
        ),
        "location": "MP Nagar Zone II, Bhopal, Madhya Pradesh",
        "site_latitude": 23.2313,
        "site_longitude": 77.4326,
        "geofence_radius_meters": 120.0,
        "planned_start_date": date(2026, 10, 15),
        "planned_end_date": date(2027, 5, 15),
        "status": "active",
        "activities": [
            {
                "name": "Contiguous Pile Shoring & Bulk Excavation",
                "description": "Perimeter retention piles and 4.5m deep commercial basement excavation.",
                "start": date(2026, 10, 15),
                "end": date(2026, 11, 2),
                "status": "completed",
                "progress_history": [(date(2026, 10, 24), 50.0, "Heavy rainfall delayed dewatering by 2 days"), (date(2026, 11, 2), 100.0, "Excavation finished")],
                "delay_reason": None,
            },
            {
                "name": "Raft Foundation & Sump Tank Concreting",
                "description": "M35 waterproofing-admixed raft slab and 100kL fire water sump.",
                "start": date(2026, 11, 3),
                "end": date(2026, 11, 18),
                "status": "completed",
                "progress_history": [(date(2026, 11, 18), 100.0, "Raft concrete cube strength passed")],
                "delay_reason": None,
            },
            {
                "name": "Core Shear Walls & Basement RCC Columns",
                "description": "Lift core shear walls and heavy commercial grid columns.",
                "start": date(2026, 11, 19),
                "end": date(2026, 12, 8),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 2), 65.0, "Lift core formwork raised to ground level"),
                    (date(2026, 12, 12), 85.0, "Final 2 column pours slipped past planned window"),
                ],
                "delay_reason": "Ready-mix transit mixer breakdown delayed final basement column pours.",
            },
            {
                "name": "Ground to Level 4 Post-Tensioned RCC Frame",
                "description": "Flat-slab post-tensioned beams, drop panels, and deck pouring.",
                "start": date(2026, 12, 4),
                "end": date(2027, 1, 18),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 15), 32.0, "Ground-level PT slab stressing completed"),
                ],
                "delay_reason": None,
            },
            {
                "name": "Facade Glazing & Structural Aluminium Framing",
                "description": "Double-glazed DGU curtain wall mullions and weather silicone sealing.",
                "start": date(2027, 1, 15),
                "end": date(2027, 2, 28),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Granite & Anti-Static Raised Access Flooring",
                "description": "Lobby granite cladding and office floor modular raised pedestals.",
                "start": date(2027, 2, 1),
                "end": date(2027, 3, 15),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "HT/LT Electrical Panels & Busbar Trunking",
                "description": "11kV transformer bay, main LT panel installation, and rising mains.",
                "start": date(2026, 12, 2),
                "end": date(2026, 12, 28),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 15), 25.0, "Delayed HT switchgear delivery pushed panel erection back"),
                ],
                "delay_reason": "Delayed electrical installation due to late HT switchgear delivery from Pune vendor.",
            },
            {
                "name": "Central Chilled-Water HVAC Ducting & AHUs",
                "description": "GI rectangular duct fabrication, acoustic lining, and AHU placement.",
                "start": date(2027, 1, 20),
                "end": date(2027, 3, 10),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Fire Fighting Sprinklers & Hydrant Risers",
                "description": "MS Schedule-40 sprinkler loops, smoke detectors, and jockey pump hookup.",
                "start": date(2027, 2, 10),
                "end": date(2027, 3, 25),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Acoustic False Ceiling & Modular Workstations",
                "description": "Gypsum bulkheads, mineral fiber ceiling grid, and workstation partitions.",
                "start": date(2027, 3, 12),
                "end": date(2027, 4, 25),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "BMS Commissioning & Occupancy Testing",
                "description": "Integrated HVAC, electrical load test, and fire NOC inspection.",
                "start": date(2027, 4, 20),
                "end": date(2027, 5, 15),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
        ],
        "milestones": [
            {"name": "Basement Raft Approved", "planned_date": date(2026, 11, 18), "actual_date": date(2026, 11, 18), "status": "completed"},
            {"name": "Basement Shear Core Sign-Off", "planned_date": date(2026, 12, 8), "actual_date": None, "status": "pending"},
            {"name": "MEP & HVAC Rough-In Gate", "planned_date": date(2027, 3, 10), "actual_date": None, "status": "pending"},
            {"name": "Commercial Occupancy Handover", "planned_date": date(2027, 5, 15), "actual_date": None, "status": "pending"},
        ],
        "evidences": [
            {
                "activity": "Core Shear Walls & Basement RCC Columns",
                "filename": "rebar_steel_reinforcement_site.jpg",
                "d_lat": 0.00018,
                "d_lon": -0.00015,
                "accuracy": 7.0,
                "captured_date": date(2026, 12, 12),
                "review_status": "reupload_requested",
                "review_notes": "Sample demo evidence (Wikimedia Commons Public Domain): rebar cage spacing check; close-up tie-rod photo requested.",
            },
            {
                "activity": "HT/LT Electrical Panels & Busbar Trunking",
                "filename": "electrical_branch_circuit_wiring.jpg",
                "d_lat": -0.00020,
                "d_lon": 0.00015,
                "accuracy": 9.2,
                "captured_date": date(2026, 12, 15),
                "review_status": "pending",
                "review_notes": None,
            },
            {
                "activity": "Acoustic False Ceiling & Modular Workstations",
                "filename": "interior_gypsum_ceiling_finishing.jpg",
                "d_lat": 0.00012,
                "d_lon": 0.00010,
                "accuracy": 10.5,
                "captured_date": date(2026, 12, 16),
                "review_status": "pending",
                "review_notes": None,
            },
        ],
        "pending_ai": None,
    },
    {
        "key": "ujjain_road",
        "owner_email": "rajesh.verma@sitesight.dev",
        "assigned_emails": ["amit.sharma@sitesight.dev"],
        "name": "Mahakal Ring Road Widening - Package II",
        "description": (
            "4.8 km four-lane urban arterial widening including earthwork embankment, GSB/WMM subgrade, "
            "RCC box culverts & stormwater drains, DBM/BC asphalt paving, and thermoplastic markings."
        ),
        "location": "Dewas Road Stretch, Ujjain, Madhya Pradesh",
        "site_latitude": 23.1686,
        "site_longitude": 75.8055,
        "geofence_radius_meters": 250.0,
        "planned_start_date": date(2026, 11, 1),
        "planned_end_date": date(2027, 3, 31),
        "status": "active",
        "activities": [
            {
                "name": "ROW Clearing, Grubbing & Utility Shifting",
                "description": "Clear vegetation, relocate LT poles, and demarcate carriageway width.",
                "start": date(2026, 11, 1),
                "end": date(2026, 11, 12),
                "status": "completed",
                "progress_history": [(date(2026, 11, 11), 100.0, "ROW cleared across Ch 0+000 to 4+800")],
                "delay_reason": None,
            },
            {
                "name": "Embankment Earthwork & Subgrade Cut-Fill",
                "description": "Borrow-pit soil haulage, grader leveling, and OMC compaction to 97% MDD.",
                "start": date(2026, 11, 13),
                "end": date(2026, 12, 10),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 11, 25), 40.0, "Heavy unseasonal rainfall saturated subgrade stretches"),
                    (date(2026, 12, 14), 75.0, "Re-scarification and drying completed; final 1.2 km compaction left"),
                ],
                "delay_reason": "Heavy rainfall affecting excavation and subgrade moisture drying.",
            },
            {
                "name": "RCC Box Culverts & Roadside Storm Drainage",
                "description": "Precast & cast-in-situ RCC stormwater drains and cross-culverts.",
                "start": date(2026, 11, 20),
                "end": date(2026, 12, 24),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 5), 45.0, "Culverts 1 and 2 walls cured"),
                    (date(2026, 12, 16), 88.0, "Dual culvert gang progressed ahead of schedule"),
                ],
                "delay_reason": "Work progressing ahead of schedule after deploying precast drain segments.",
            },
            {
                "name": "Granular Sub-Base (GSB) Layering",
                "description": "Crushed aggregate GSB spreading, watering, and vibratory roller compaction.",
                "start": date(2026, 12, 5),
                "end": date(2026, 12, 30),
                "status": "in_progress",
                "progress_history": [
                    (date(2026, 12, 15), 42.0, "GSB compacted for first 2 km stretch"),
                ],
                "delay_reason": None,
            },
            {
                "name": "Wet Mix Macadam (WMM) Base Course",
                "description": "Pug-mill WMM pug laying via sensor paver and 3-wheel roller finish.",
                "start": date(2026, 12, 22),
                "end": date(2027, 1, 18),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Prime Coat & Dense Bituminous Macadam (DBM)",
                "description": "Slow-setting bitumen emulsion prime coat and 75mm DBM hot-mix laying.",
                "start": date(2027, 1, 15),
                "end": date(2027, 2, 12),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Bituminous Concrete (BC) Wearing Surface",
                "description": "40mm VG-40 Bituminous Concrete surface paving and core density testing.",
                "start": date(2027, 2, 8),
                "end": date(2027, 3, 5),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Precast Kerbstones & Median Crash Barriers",
                "description": "M25 kerb casting, median soil filling, and interlocking paver shoulders.",
                "start": date(2027, 2, 15),
                "end": date(2027, 3, 15),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Thermoplastic Road Markings & Studs",
                "description": "Hot-applied reflectorized lane lines, zebra crossings, and cat-eyes.",
                "start": date(2027, 3, 10),
                "end": date(2027, 3, 25),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
            {
                "name": "Solar LED Street Lighting & Safety Audit",
                "description": "Octagonal galvanized poles, signage gantries, and final road safety audit.",
                "start": date(2027, 3, 16),
                "end": date(2027, 3, 31),
                "status": "not_started",
                "progress_history": [],
                "delay_reason": None,
            },
        ],
        "milestones": [
            {"name": "ROW & Utility Corridor Clear", "planned_date": date(2026, 11, 12), "actual_date": date(2026, 11, 11), "status": "completed"},
            {"name": "Subgrade & Drainage Sign-Off", "planned_date": date(2026, 12, 24), "actual_date": None, "status": "pending"},
            {"name": "Asphalt Paving & Road Marking Open", "planned_date": date(2027, 3, 31), "actual_date": None, "status": "pending"},
        ],
        "evidences": [
            {
                "activity": "Embankment Earthwork & Subgrade Cut-Fill",
                "filename": "road_paving_asphalt_roller.jpg",
                "d_lat": 0.00040,
                "d_lon": 0.00035,
                "accuracy": 12.5,
                "captured_date": date(2026, 12, 14),
                "review_status": "approved",
                "review_notes": "Sample demo evidence (Wikimedia Commons CC BY 4.0): road compaction & paving finish.",
            },
            {
                "activity": "RCC Box Culverts & Roadside Storm Drainage",
                "filename": "road_concrete_lane_paving.jpg",
                "d_lat": -0.00035,
                "d_lon": 0.00045,
                "accuracy": 9.8,
                "captured_date": date(2026, 12, 16),
                "review_status": "approved",
                "review_notes": "Sample demo evidence (Wikimedia Commons CC BY 2.0): roadside concrete corridor & drainage edge.",
            },
            {
                "activity": "Granular Sub-Base (GSB) Layering",
                "filename": "deep_foundation_drilling_rig.webm",
                "d_lat": None,
                "d_lon": None,
                "accuracy": None,
                "captured_date": date(2026, 12, 15),
                "review_status": "approved",
                "review_notes": "Sample demo video (Wikimedia Commons CC0): heavy excavation/drilling rig footage (GPS not present in source media).",
            },
        ],
        "pending_ai": None,
    },
]


async def _get_or_create_demo_user(
    db: AsyncSession, spec: dict, pwd_hash: str
) -> tuple[User, bool]:
    existing = (
        await db.execute(select(User).where(User.email == spec["email"]))
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    user = User(
        username=spec["username"],
        email=spec["email"],
        password_hash=pwd_hash,
        role=spec["role"],
    )
    db.add(user)
    await db.flush()
    return user, True


async def _cleanup_obsolete_seed_accounts(
    db: AsyncSession,
    manager: User,
    engineer: User,
    upload_root: Path,
) -> dict[str, int]:
    """Safely transfer Bhopal/seed ownership & evidences to the 2 kept accounts before removing obsolete demo users."""
    stats = {"removed_users": 0, "removed_placeholder_evidences": 0}
    obsolete_users = list(
        (
            await db.execute(
                select(User).where(User.email.in_(OBSOLETE_SEED_EMAILS))
            )
        )
        .scalars()
        .all()
    )
    obsolete_ids = [u.id for u in obsolete_users]
    if obsolete_ids:
        pm_obsolete_ids = [u.id for u in obsolete_users if u.role == UserRole.PROJECT_MANAGER.value]
        eng_obsolete_ids = [u.id for u in obsolete_users if u.role == UserRole.SITE_ENGINEER.value]

        if pm_obsolete_ids:
            await db.execute(
                update(Project)
                .where(Project.created_by_id.in_(pm_obsolete_ids))
                .values(created_by_id=manager.id)
            )
            await db.execute(
                update(ScheduleUpload)
                .where(ScheduleUpload.uploaded_by_id.in_(pm_obsolete_ids))
                .values(uploaded_by_id=manager.id)
            )
            await db.execute(
                update(ScheduleUpload)
                .where(ScheduleUpload.approved_by_id.in_(pm_obsolete_ids))
                .values(approved_by_id=manager.id)
            )
            await db.execute(
                update(ProgressRecord)
                .where(ProgressRecord.recorded_by_id.in_(pm_obsolete_ids))
                .values(recorded_by_id=manager.id)
            )
            await db.execute(
                update(ProgressRecord)
                .where(ProgressRecord.reviewed_by_id.in_(pm_obsolete_ids))
                .values(reviewed_by_id=manager.id)
            )
            await db.execute(
                update(Evidence)
                .where(Evidence.reviewed_by_id.in_(pm_obsolete_ids))
                .values(reviewed_by_id=manager.id)
            )
            await db.execute(
                update(EvidenceReviewEvent)
                .where(EvidenceReviewEvent.acted_by_id.in_(pm_obsolete_ids))
                .values(acted_by_id=manager.id)
            )

        if eng_obsolete_ids:
            await db.execute(
                update(Evidence)
                .where(Evidence.uploaded_by_id.in_(eng_obsolete_ids))
                .values(uploaded_by_id=engineer.id)
            )
            await db.execute(
                update(AnalysisJob)
                .where(AnalysisJob.requested_by_id.in_(eng_obsolete_ids))
                .values(requested_by_id=engineer.id)
            )
            await db.execute(
                delete(ProjectAssignment).where(
                    ProjectAssignment.engineer_id.in_(eng_obsolete_ids)
                )
            )

        await db.execute(delete(User).where(User.id.in_(obsolete_ids)))
        stats["removed_users"] = len(obsolete_ids)
        await db.flush()

    # Remove old generated placeholder evidence records (seed/project_*/...) not pointing to real media
    old_placeholder_evs = list(
        (
            await db.execute(
                select(Evidence).where(Evidence.file_path.like("seed/project_%"))
            )
        )
        .scalars()
        .all()
    )
    for old_ev in old_placeholder_evs:
        disk_path = upload_root / old_ev.file_path
        if disk_path.exists():
            disk_path.unlink(missing_ok=True)
        # Clear SET NULL references or reassign job before removing placeholder row
        linked_jobs = list(
            (
                await db.execute(
                    select(AnalysisJob).where(AnalysisJob.evidence_id == old_ev.id)
                )
            )
            .scalars()
            .all()
        )
        for job in linked_jobs:
            await db.delete(job)
        await db.delete(old_ev)
        stats["removed_placeholder_evidences"] += 1

    if old_placeholder_evs:
        await db.flush()

    return stats


async def _get_or_create_project(
    db: AsyncSession, spec: dict, owner: User
) -> tuple[Project, bool]:
    existing = (
        await db.execute(
            select(Project).where(
                Project.created_by_id == owner.id,
                Project.name == spec["name"],
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    project = Project(
        name=spec["name"],
        description=spec["description"],
        location=spec["location"],
        site_latitude=spec["site_latitude"],
        site_longitude=spec["site_longitude"],
        geofence_radius_meters=spec["geofence_radius_meters"],
        planned_start_date=spec["planned_start_date"],
        planned_end_date=spec["planned_end_date"],
        status=spec["status"],
        created_by_id=owner.id,
    )
    db.add(project)
    await db.flush()
    return project, True


async def seed_development_data() -> dict[str, int]:
    """Idempotently populate clean 2-account demo workspace with authentic construction media."""
    _assert_safe_dev_database()

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    media_assets = _ensure_local_seed_media(upload_root)
    pwd_hash = hash_password(DEV_SEED_PASSWORD)

    summary = {
        "users_created": 0,
        "users_removed": 0,
        "placeholder_evidences_removed": 0,
        "projects_created": 0,
        "project_assignments_created": 0,
        "activities_created": 0,
        "milestones_created": 0,
        "schedule_uploads_created": 0,
        "evidences_created": 0,
        "evidence_review_events_created": 0,
        "progress_records_created": 0,
        "analysis_jobs_created": 0,
        "analysis_results_created": 0,
        "delay_assessments_created": 0,
    }

    async with AsyncSessionLocal() as db:
        users_by_email: dict[str, User] = {}
        for u_spec in SEED_USERS:
            user, created = await _get_or_create_demo_user(db, u_spec, pwd_hash)
            users_by_email[u_spec["email"]] = user
            if created:
                summary["users_created"] += 1

        manager = users_by_email["rajesh.verma@sitesight.dev"]
        engineer = users_by_email["amit.sharma@sitesight.dev"]

        cleanup_stats = await _cleanup_obsolete_seed_accounts(
            db, manager=manager, engineer=engineer, upload_root=upload_root
        )
        summary["users_removed"] += cleanup_stats["removed_users"]
        summary["placeholder_evidences_removed"] += cleanup_stats[
            "removed_placeholder_evidences"
        ]

        for p_spec in SEED_PROJECTS:
            project, p_created = await _get_or_create_project(db, p_spec, manager)
            if p_created:
                summary["projects_created"] += 1

            # Ensure Amit is assigned to all 3 projects
            for eng_email in p_spec["assigned_emails"]:
                eng = users_by_email[eng_email]
                exists_assign = (
                    await db.execute(
                        select(ProjectAssignment).where(
                            ProjectAssignment.project_id == project.id,
                            ProjectAssignment.engineer_id == eng.id,
                        )
                    )
                ).scalar_one_or_none()
                if exists_assign is None:
                    db.add(ProjectAssignment(project_id=project.id, engineer_id=eng.id))
                    summary["project_assignments_created"] += 1
            await db.flush()

            # Approved v1 baseline schedule upload
            sched_upload = (
                await db.execute(
                    select(ScheduleUpload).where(
                        ScheduleUpload.project_id == project.id,
                        ScheduleUpload.version_number == 1,
                    )
                )
            ).scalar_one_or_none()
            if sched_upload is None:
                payload = {
                    "activities": [
                        {
                            "name": a["name"],
                            "description": a["description"],
                            "planned_start_date": a["start"].isoformat(),
                            "planned_end_date": a["end"].isoformat(),
                            "duration_days": (a["end"] - a["start"]).days + 1,
                            "status": a["status"],
                        }
                        for a in p_spec["activities"]
                    ],
                    "milestones": [
                        {
                            "name": m["name"],
                            "description": None,
                            "planned_date": m["planned_date"].isoformat(),
                            "status": m["status"],
                        }
                        for m in p_spec["milestones"]
                    ],
                    "extraction_notes": ["Baseline v1 schedule approved for project tracking."],
                    "warnings": [],
                }
                csv_rel = Path("seed") / f"project_{project.id}" / f"{p_spec['key']}_baseline_v1.csv"
                csv_path = upload_root / csv_rel
                csv_path.parent.mkdir(parents=True, exist_ok=True)
                if not csv_path.exists():
                    lines = ["name,planned_start_date,planned_end_date,status"]
                    for a in p_spec["activities"]:
                        lines.append(
                            f"{a['name']},{a['start'].isoformat()},{a['end'].isoformat()},{a['status']}"
                        )
                    csv_path.write_text("\n".join(lines), encoding="utf-8")

                sched_upload = ScheduleUpload(
                    project_id=project.id,
                    version_number=1,
                    is_current_baseline=True,
                    uploaded_by_id=manager.id,
                    approved_by_id=manager.id,
                    original_filename=f"{p_spec['key']}_baseline_v1.csv",
                    file_type="csv",
                    mime_type="text/csv",
                    file_size=csv_path.stat().st_size,
                    file_path=csv_rel.as_posix(),
                    status="approved",
                    extracted_payload=payload,
                    approved_payload=payload,
                    provider_name="deterministic-csv",
                    approved_at=_utc_dt(p_spec["planned_start_date"], 9, 0),
                )
                db.add(sched_upload)
                await db.flush()
                summary["schedule_uploads_created"] += 1

            # Activities
            activities_by_name: dict[str, Activity] = {}
            for a_spec in p_spec["activities"]:
                act = (
                    await db.execute(
                        select(Activity).where(
                            Activity.project_id == project.id,
                            Activity.name == a_spec["name"],
                        )
                    )
                ).scalar_one_or_none()
                if act is None:
                    latest_pct = (
                        a_spec["progress_history"][-1][1]
                        if a_spec["progress_history"]
                        else 0.0
                    )
                    act = Activity(
                        project_id=project.id,
                        name=a_spec["name"],
                        description=a_spec["description"],
                        planned_start_date=a_spec["start"],
                        planned_end_date=a_spec["end"],
                        progress=latest_pct,
                        status=a_spec["status"],
                    )
                    db.add(act)
                    await db.flush()
                    summary["activities_created"] += 1
                activities_by_name[a_spec["name"]] = act

            # Milestones
            for m_spec in p_spec["milestones"]:
                ms = (
                    await db.execute(
                        select(Milestone).where(
                            Milestone.project_id == project.id,
                            Milestone.name == m_spec["name"],
                        )
                    )
                ).scalar_one_or_none()
                if ms is None:
                    db.add(
                        Milestone(
                            project_id=project.id,
                            name=m_spec["name"],
                            planned_date=m_spec["planned_date"],
                            actual_date=m_spec["actual_date"],
                            status=m_spec["status"],
                        )
                    )
                    summary["milestones_created"] += 1

            # Authentic Photo & Video Evidences
            evidences_by_filename: dict[str, Evidence] = {}
            for ev_spec in p_spec["evidences"]:
                act = activities_by_name[ev_spec["activity"]]
                rel_path, file_size, media_meta = media_assets[ev_spec["filename"]]
                ev = (
                    await db.execute(
                        select(Evidence).where(
                            Evidence.project_id == project.id,
                            Evidence.original_filename == ev_spec["filename"],
                        )
                    )
                ).scalar_one_or_none()
                if ev is None:
                    if ev_spec["d_lat"] is not None and ev_spec["d_lon"] is not None:
                        lat = project.site_latitude + ev_spec["d_lat"]
                        lon = project.site_longitude + ev_spec["d_lon"]
                        dist = calculate_haversine_distance_meters(
                            project.site_latitude, project.site_longitude, lat, lon
                        )
                        loc_status = (
                            "verified"
                            if dist <= project.geofence_radius_meters
                            else "outside_geofence"
                        )
                    else:
                        lat = None
                        lon = None
                        dist = None
                        loc_status = "unverified"

                    captured_ts = _utc_dt(ev_spec["captured_date"], 11, 15)
                    reviewed_ts = _utc_dt(ev_spec["captured_date"], 16, 0)
                    ev = Evidence(
                        project_id=project.id,
                        activity_id=act.id,
                        uploaded_by_id=engineer.id,
                        file_path=rel_path,
                        original_filename=ev_spec["filename"],
                        media_type=media_meta["media_type"],
                        mime_type=media_meta["mime_type"],
                        file_size=file_size,
                        captured_at=captured_ts,
                        uploaded_at=captured_ts,
                        latitude=lat,
                        longitude=lon,
                        gps_accuracy_meters=ev_spec["accuracy"],
                        distance_meters=dist,
                        location_verification_status=loc_status,
                        verified_at=captured_ts,
                        review_status=ev_spec["review_status"],
                        review_notes=ev_spec["review_notes"],
                        reviewed_by_id=(
                            manager.id if ev_spec["review_status"] != "pending" else None
                        ),
                        reviewed_at=(
                            reviewed_ts if ev_spec["review_status"] != "pending" else None
                        ),
                    )
                    db.add(ev)
                    await db.flush()
                    summary["evidences_created"] += 1

                    if ev_spec["review_status"] != "pending":
                        db.add(
                            EvidenceReviewEvent(
                                evidence_id=ev.id,
                                project_id=project.id,
                                action_type="review",
                                previous_review_status="pending",
                                new_review_status=ev_spec["review_status"],
                                notes=ev_spec["review_notes"],
                                acted_by_id=manager.id,
                                created_at=reviewed_ts,
                            )
                        )
                        summary["evidence_review_events_created"] += 1
                evidences_by_filename[ev_spec["filename"]] = ev

            # Approved ProgressRecords & Deterministic DelayAssessments
            for a_spec in p_spec["activities"]:
                act = activities_by_name[a_spec["name"]]
                latest_manual: ProgressRecord | None = None
                for snap_date, pct, note in a_spec["progress_history"]:
                    existing_pr = (
                        await db.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.project_id == project.id,
                                ProgressRecord.activity_id == act.id,
                                ProgressRecord.source == "manual_confirmation",
                                ProgressRecord.notes == note,
                            )
                        )
                    ).scalar_one_or_none()
                    if existing_pr is None:
                        snap_dt = _utc_dt(snap_date, 17, 30)
                        rec = ProgressRecord(
                            project_id=project.id,
                            activity_id=act.id,
                            schedule_version_id=sched_upload.id,
                            recorded_by_id=manager.id,
                            source="manual_confirmation",
                            approval_status="approved",
                            reviewed_by_id=manager.id,
                            reviewed_at=snap_dt,
                            approved_progress_percentage=pct,
                            progress_percentage=pct,
                            notes=note,
                            recorded_at=snap_dt,
                        )
                        db.add(rec)
                        await db.flush()
                        summary["progress_records_created"] += 1
                        latest_manual = rec
                    else:
                        latest_manual = existing_pr

                existing_delay = (
                    await db.execute(
                        select(DelayAssessment).where(
                            DelayAssessment.project_id == project.id,
                            DelayAssessment.activity_id == act.id,
                        )
                    )
                ).scalar_one_or_none()
                if existing_delay is None:
                    eval_res = evaluate_activity_delay(act, latest_manual, EVALUATION_DATE)
                    explanation = eval_res.explanation
                    if a_spec["delay_reason"]:
                        explanation = f"{explanation} Site context: {a_spec['delay_reason']}"
                    db.add(
                        DelayAssessment(
                            project_id=project.id,
                            activity_id=act.id,
                            schedule_version_id=sched_upload.id,
                            variance_days=eval_res.variance_days,
                            status=eval_res.status.value,
                            explanation=explanation,
                            assessed_at=_utc_dt(EVALUATION_DATE, 18, 0),
                        )
                    )
                    summary["delay_assessments_created"] += 1

            # Pending AI AnalysisJob + Result + pending_approval AI estimate (never overwrites Activity.progress)
            if p_spec["pending_ai"] is not None:
                ai_spec = p_spec["pending_ai"]
                act = activities_by_name[ai_spec["activity"]]
                ev = evidences_by_filename[ai_spec["evidence_filename"]]
                existing_job = (
                    await db.execute(
                        select(AnalysisJob).where(
                            AnalysisJob.project_id == project.id,
                            AnalysisJob.activity_id == act.id,
                            AnalysisJob.evidence_id == ev.id,
                        )
                    )
                ).scalar_one_or_none()
                if existing_job is None:
                    job = AnalysisJob(
                        evidence_id=ev.id,
                        project_id=project.id,
                        activity_id=act.id,
                        requested_by_id=engineer.id,
                        status="completed",
                        provider_name="gemini-vision",
                        started_at=_utc_dt(EVALUATION_DATE, 14, 0),
                        completed_at=_utc_dt(EVALUATION_DATE, 14, 1),
                    )
                    db.add(job)
                    await db.flush()
                    summary["analysis_jobs_created"] += 1

                    existing_ai_pr = (
                        await db.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.project_id == project.id,
                                ProgressRecord.activity_id == act.id,
                                ProgressRecord.source == "ai_estimate",
                            )
                        )
                    ).scalar_one_or_none()
                    existing_ar = (
                        await db.execute(
                            select(AnalysisResult).where(
                                AnalysisResult.project_id == project.id,
                                AnalysisResult.activity_id == act.id,
                                AnalysisResult.analysis_type == VISION_ANALYSIS_TYPE,
                            )
                        )
                    ).scalar_one_or_none()

                    if existing_ai_pr is not None and existing_ar is not None:
                        existing_ai_pr.evidence_id = ev.id
                        existing_ai_pr.analysis_job_id = job.id
                        updated_payload = dict(existing_ar.result or {})
                        updated_payload["analysis_job_id"] = job.id
                        updated_payload["evidence_id"] = ev.id
                        existing_ar.result = updated_payload
                        await db.commit()
                        continue

                    ar = AnalysisResult(
                        project_id=project.id,
                        activity_id=act.id,
                        analysis_type=VISION_ANALYSIS_TYPE,
                        confidence=0.87,
                        model_version="gemini-2.5-flash",
                        result={
                            "analysis_job_id": job.id,
                            "evidence_id": ev.id,
                            "media_type": "photo",
                            "evidence_refs": ["evidence_image"],
                            "scene_description": ai_spec["scene_description"],
                            "observed_stage": ai_spec["stage"],
                            "components": [
                                {
                                    "component_type": comp_name,
                                    "assessable": True,
                                    "visual_observation": obs_text,
                                    "confidence": conf,
                                    "evidence_refs": ["evidence_image"],
                                    "visibility_limitations": [],
                                }
                                for comp_name, obs_text, conf in ai_spec[
                                    "assessable_components"
                                ]
                            ],
                            "visibility_limitations": [],
                            "missing_visual_evidence": [
                                "Plastering and finishing stages not yet visible."
                            ],
                            "overall_confidence": 0.87,
                            "cannot_assess_reason": None,
                        },
                    )
                    db.add(ar)
                    await db.commit()
                    summary["analysis_results_created"] += 1

                    _, ai_pr, created_pr = await aggregate_and_persist_ai_progress(
                        db, ar.id
                    )
                    if created_pr and ai_pr is not None:
                        ai_pr.schedule_version_id = sched_upload.id
                        await db.commit()
                        summary["progress_records_created"] += 1
                    continue

        await db.commit()

    return summary


if __name__ == "__main__":
    result = asyncio.run(seed_development_data())
    print("Seed completed:", result)
