import asyncio
import base64
import io
import json
from typing import Any
import uuid
import zipfile

import httpx
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.api.routes.schedule import get_schedule_llm_provider
from app.models.activity import Activity
from app.models.milestone import Milestone
from app.models.user import User
from app.services.ai_providers import BaseLLMProvider, DisabledLLMProvider, LLMResponse
from app.services.gemini_provider import GeminiLLMProvider


class SpyScheduleExtractionLLMProvider(BaseLLMProvider):
    """Spy LLM verifying text & scanned PDF schedule extraction contracts."""

    name = "spy-schedule-llm"

    def __init__(self, canned_data: dict[str, Any]) -> None:
        super().__init__(model_name="mock-gemini-3.5-flash-lite", timeout_seconds=10.0)
        self.canned_data = canned_data
        self.doc_calls: list[dict[str, Any]] = []
        self.text_calls: list[dict[str, Any]] = []

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        self.text_calls.append({"user_prompt": user_prompt})
        return LLMResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            data=dict(self.canned_data),
        )

    async def generate_structured_with_document(
        self,
        system_prompt: str,
        user_prompt: str,
        document_bytes: bytes,
        mime_type: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        self.doc_calls.append(
            {
                "user_prompt": user_prompt,
                "mime_type": mime_type,
                "size": len(document_bytes),
            }
        )
        return LLMResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            data=dict(self.canned_data),
        )


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


async def _register_and_login(
    client: httpx.AsyncClient,
    username: str,
    role: str,
) -> tuple[int, str]:
    email = f"{username}@example.com"
    password = "Password123!"
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "role": role,
        },
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    return reg.json()["id"], login.json()["access_token"]


def _build_minimal_xlsx_bytes() -> bytes:
    """Create a valid minimal OOXML .xlsx workbook with activity & milestone rows."""
    shared_strings = [
        "type",
        "name",
        "planned_start_date",
        "planned_end_date",
        "planned_date",
        "description",
        "activity",
        "Foundation Footings",
        "2026-06-01",
        "2026-06-10",
        "Excavation and PCC base",
        "milestone",
        "Footing Signoff",
        "2026-06-11",
        "Structural engineer inspection",
    ]
    ss_items = "".join(f"<si><t>{s}</t></si>" for s in shared_strings)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="15" uniqueCount="15">'
        f"{ss_items}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1">'
        '<c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
        '<c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c>'
        '<c r="E1" t="s"><v>4</v></c><c r="F1" t="s"><v>5</v></c>'
        "</row>"
        '<row r="2">'
        '<c r="A2" t="s"><v>6</v></c><c r="B2" t="s"><v>7</v></c>'
        '<c r="C2" t="s"><v>8</v></c><c r="D2" t="s"><v>9</v></c>'
        '<c r="F2" t="s"><v>10</v></c>'
        "</row>"
        '<row r="3">'
        '<c r="A3" t="s"><v>11</v></c><c r="B3" t="s"><v>12</v></c>'
        '<c r="E3" t="s"><v>13</v></c><c r="F3" t="s"><v>14</v></c>'
        "</row>"
        "</sheetData></worksheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets>'
        '<sheet name="Schedule" sheetId="1" r:id="rId1" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
        "</sheets></workbook>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def test_csv_xlsx_schedule_upload_preview_edit_approval_and_permissions(tmp_path, monkeypatch):
    """Verify CSV & XLSX validation, unapproved isolation, draft editing, approval, and RBAC."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm1 = f"up_pm1_{suffix}"
    pm2 = f"up_pm2_{suffix}"
    eng = f"up_eng_{suffix}"

    async def scenario():
        app.dependency_overrides[get_schedule_llm_provider] = lambda: DisabledLLMProvider()
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                _, pm1_tok = await _register_and_login(client, pm1, "project_manager")
                _, pm2_tok = await _register_and_login(client, pm2, "project_manager")
                eng_id, eng_tok = await _register_and_login(client, eng, "site_engineer")

                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "name": "Upload Baseline Tower",
                        "planned_start_date": "2026-06-01",
                        "planned_end_date": "2026-09-30",
                    },
                )
                assert proj_resp.status_code == 201
                project_id = proj_resp.json()["id"]

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"engineer_id": eng_id},
                    )
                ).status_code == 201

                # Invalid file type & empty CSV rejected (400)
                bad_ext = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    files={"file": ("notes.txt", b"hello", "text/plain")},
                )
                assert bad_ext.status_code == 400

                empty_csv = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    files={"file": ("empty.csv", b"name,start_date\n", "text/csv")},
                )
                assert empty_csv.status_code == 400

                # Upload valid CSV schedule
                csv_bytes = (
                    "type,name,planned_start_date,planned_end_date,planned_date,description\n"
                    "activity,Site Clearing,2026-06-01,2026-06-05,,Clear and grade plot\n"
                    "activity,Column Casting,2026-06-06,2026-06-15,,RCC columns\n"
                    "milestone,Plinth Handover,,,2026-06-16,Plinth level clearance\n"
                ).encode("utf-8")
                csv_up = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    files={"file": ("master.csv", csv_bytes, "text/csv")},
                )
                assert csv_up.status_code == 201, csv_up.text
                up_body = csv_up.json()
                upload_id = up_body["id"]
                assert up_body["status"] == "extracted"
                assert up_body["file_type"] == "csv"
                assert len(up_body["extracted_payload"]["activities"]) == 2
                assert len(up_body["extracted_payload"]["milestones"]) == 1

                # CRITICAL: Unapproved extraction MUST NOT save baseline to PostgreSQL yet
                async with AsyncSessionLocal() as session:
                    acts = (
                        await session.execute(
                            select(Activity).where(Activity.project_id == project_id)
                        )
                    ).scalars().all()
                    assert acts == []

                # RBAC: site engineer and non-owning manager blocked (403)
                for tok in (eng_tok, pm2_tok):
                    assert (
                        await client.post(
                            f"/api/projects/{project_id}/schedule/upload",
                            headers={"Authorization": f"Bearer {tok}"},
                            files={"file": ("m.csv", csv_bytes, "text/csv")},
                        )
                    ).status_code == 403
                    assert (
                        await client.get(
                            f"/api/projects/{project_id}/schedule/uploads",
                            headers={"Authorization": f"Bearer {tok}"},
                        )
                    ).status_code == 403
                    assert (
                        await client.post(
                            f"/api/projects/{project_id}/schedule/uploads/{upload_id}/approve",
                            headers={"Authorization": f"Bearer {tok}"},
                            json=up_body["extracted_payload"],
                        )
                    ).status_code == 403

                # Manager edits draft before approval
                edited_draft = dict(up_body["extracted_payload"])
                edited_draft["activities"][0]["name"] = "Site Clearing & Grading"
                draft_resp = await client.patch(
                    f"/api/projects/{project_id}/schedule/uploads/{upload_id}",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json=edited_draft,
                )
                assert draft_resp.status_code == 200
                assert (
                    draft_resp.json()["extracted_payload"]["activities"][0]["name"]
                    == "Site Clearing & Grading"
                )

                # Manager approves edited schedule -> persists baseline in PostgreSQL
                approve_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/uploads/{upload_id}/approve",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "activities": edited_draft["activities"],
                        "milestones": edited_draft["milestones"],
                        "replace_existing_baseline": True,
                    },
                )
                assert approve_resp.status_code == 200, approve_resp.text
                assert approve_resp.json()["status"] == "approved"
                assert approve_resp.json()["approved_at"] is not None

                # Assigned engineer now sees approved baseline in read-only mode
                eng_acts = await client.get(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {eng_tok}"},
                )
                assert eng_acts.status_code == 200
                assert [a["name"] for a in eng_acts.json()] == [
                    "Site Clearing & Grading",
                    "Column Casting",
                ]

                # Comparison shows baseline approved & uploaded file summary
                cmp_resp = await client.get(
                    f"/api/projects/{project_id}/schedule/comparison?evaluation_date=2026-06-12",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                )
                assert cmp_resp.status_code == 200
                cmp_data = cmp_resp.json()
                assert cmp_data["baseline_approved"] is True
                assert cmp_data["latest_schedule_upload"]["id"] == upload_id
                assert cmp_data["delayed_activities"] >= 1

                # Upload XLSX workbook and discard (reject) without altering approved baseline
                xlsx_bytes = _build_minimal_xlsx_bytes()
                xlsx_up = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    files={
                        "file": (
                            "rev2.xlsx",
                            xlsx_bytes,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        )
                    },
                )
                assert xlsx_up.status_code == 201, xlsx_up.text
                assert xlsx_up.json()["file_type"] == "xlsx"
                assert xlsx_up.json()["extracted_payload"]["activities"][0]["name"] == "Foundation Footings"
                assert xlsx_up.json()["extracted_payload"]["milestones"][0]["name"] == "Footing Signoff"

                rej_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/uploads/{xlsx_up.json()['id']}/reject",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                )
                assert rej_resp.status_code == 200
                assert rej_resp.json()["status"] == "rejected"

                # Baseline activities from approved CSV remain intact
                after_rej = await client.get(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                )
                assert [a["name"] for a in after_rej.json()] == [
                    "Site Clearing & Grading",
                    "Column Casting",
                ]
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm1, pm2, eng)
            await engine.dispose()

    asyncio.run(scenario())


def test_pdf_schedule_upload_text_and_scanned_gemini_extraction(tmp_path, monkeypatch):
    """Verify PDF header validation and selectable/scanned PDF extraction via Gemini interface."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pdf_pm_{suffix}"

    spy_llm = SpyScheduleExtractionLLMProvider(
        canned_data={
            "activities": [
                {
                    "name": "First Floor Slab Pour",
                    "description": "Shuttering, rebar, and M25 concrete pour",
                    "planned_start_date": "2026-07-01",
                    "planned_end_date": "2026-07-12",
                    "duration_days": 12,
                    "status": "not_started",
                }
            ],
            "milestones": [
                {
                    "name": "Slab De-shuttering",
                    "description": "14-day curing check",
                    "planned_date": "2026-07-26",
                    "status": "pending",
                }
            ],
            "extraction_notes": ["Extracted from PDF schedule table."],
            "warnings": [],
        }
    )

    async def scenario():
        app.dependency_overrides[get_schedule_llm_provider] = lambda: spy_llm
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                _, pm_tok = await _register_and_login(client, pm, "project_manager")
                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "name": "PDF Schedule Project",
                        "planned_start_date": "2026-07-01",
                        "planned_end_date": "2026-08-31",
                    },
                )
                project_id = proj_resp.json()["id"]

                # Corrupt non-PDF rejected (400)
                bad_pdf = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("fake.pdf", b"not a pdf binary", "application/pdf")},
                )
                assert bad_pdf.status_code == 400

                # Valid scanned PDF (no selectable text -> sends inline PDF document to Gemini)
                scanned_pdf_bytes = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF"
                up_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("scanned_schedule.pdf", scanned_pdf_bytes, "application/pdf")},
                )
                assert up_resp.status_code == 201, up_resp.text
                body = up_resp.json()
                assert body["file_type"] == "pdf"
                assert body["provider_name"] == "spy-schedule-llm"
                assert len(spy_llm.doc_calls) == 1
                assert spy_llm.doc_calls[0]["mime_type"] == "application/pdf"
                assert "No selectable text" in spy_llm.doc_calls[0]["user_prompt"]

                # Approve extracted PDF schedule -> persisted in DB
                app_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/uploads/{body['id']}/approve",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "activities": body["extracted_payload"]["activities"],
                        "milestones": body["extracted_payload"]["milestones"],
                        "replace_existing_baseline": True,
                    },
                )
                assert app_resp.status_code == 200
                assert app_resp.json()["status"] == "approved"

                async with AsyncSessionLocal() as session:
                    acts = (
                        await session.execute(
                            select(Activity).where(Activity.project_id == project_id)
                        )
                    ).scalars().all()
                    mss = (
                        await session.execute(
                            select(Milestone).where(Milestone.project_id == project_id)
                        )
                    ).scalars().all()
                    assert len(acts) == 1 and acts[0].name == "First Floor Slab Pour"
                    assert len(mss) == 1 and mss[0].name == "Slab De-shuttering"
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm)
            await engine.dispose()

    asyncio.run(scenario())


def test_pdf_schedule_upload_with_real_gemini_provider_and_mock_transport(tmp_path, monkeypatch):
    """Verify PDF schedule upload works end-to-end with real GeminiLLMProvider and mocked HTTP."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"gpdf_pm_{suffix}"
    secret_key = "test-gemini-pdf-secret-key"
    pdf_bytes = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF"
    captured_requests: list[dict[str, Any]] = []

    def ok_transport(request: httpx.Request) -> httpx.Response:
        captured_requests.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "activities": [
                                                {
                                                    "name": "Basement Raft Pour",
                                                    "description": "Reinforcement and M30 pour",
                                                    "planned_start_date": "2026-08-01",
                                                    "planned_end_date": "2026-08-10",
                                                    "duration_days": 10,
                                                    "status": "not_started",
                                                }
                                            ],
                                            "milestones": [
                                                {
                                                    "name": "Raft Completion",
                                                    "description": "Cube test passed",
                                                    "planned_date": "2026-08-11",
                                                    "status": "pending",
                                                }
                                            ],
                                            "extraction_notes": ["Parsed via Gemini inline PDF"],
                                            "warnings": [],
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    gemini_llm = GeminiLLMProvider(
        api_key=secret_key,
        transport=httpx.MockTransport(ok_transport),
        retry_backoff_seconds=0.0,
    )

    async def scenario():
        app.dependency_overrides[get_schedule_llm_provider] = lambda: gemini_llm
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                _, pm_tok = await _register_and_login(client, pm, "project_manager")
                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "name": "Gemini PDF Upload Project",
                        "planned_start_date": "2026-08-01",
                        "planned_end_date": "2026-09-30",
                    },
                )
                assert proj_resp.status_code == 201
                project_id = proj_resp.json()["id"]

                up_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("site_schedule.pdf", pdf_bytes, "application/pdf")},
                )
                assert up_resp.status_code == 201, up_resp.text
                body = up_resp.json()
                assert body["file_type"] == "pdf"
                assert body["provider_name"] == "gemini"
                assert len(body["extracted_payload"]["activities"]) == 1
                assert body["extracted_payload"]["activities"][0]["name"] == "Basement Raft Pour"
                assert len(captured_requests) == 1
                parts = captured_requests[0]["contents"][0]["parts"]
                assert parts[1]["inlineData"]["mimeType"] == "application/pdf"
                assert parts[1]["inlineData"]["data"] == base64.b64encode(pdf_bytes).decode("ascii")

                # Upstream Gemini failure maps cleanly to 503 without exposing secrets
                failing_gemini = GeminiLLMProvider(
                    api_key=secret_key,
                    transport=httpx.MockTransport(
                        lambda _req: httpx.Response(
                            503,
                            json={"error": {"message": f"Service unavailable {secret_key}"}},
                        )
                    ),
                    max_retries=0,
                )
                app.dependency_overrides[get_schedule_llm_provider] = lambda: failing_gemini
                fail_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("site_schedule_retry.pdf", pdf_bytes, "application/pdf")},
                )
                assert fail_resp.status_code == 503
                assert secret_key not in fail_resp.text
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm)
            await engine.dispose()

    asyncio.run(scenario())
