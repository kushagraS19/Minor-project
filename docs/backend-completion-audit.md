# SiteSightAI — Backend Completion Audit

> **Audit Type:** Inspection-only audit (no code, dependencies, `.env`, or database state modified).
> **Database & Migration Baseline:** Docker PostgreSQL (`localhost:5433/sitesightai`, `pgvector 1.0.0`), Alembic head `258a4c74a5e4`.
> **Test Baseline:** 72 pytest cases across 15 test files (last verified run in Phase 8.5: `72 passed in 16.06s` using mocked AI/Gemini HTTP transports).

---

## 1. Executive Summary

The SiteSightAI backend is **architecturally strong and roughly ~85–90% complete** across core domain CRUD, security, GPS geofence verification, RAG (`pgvector`), deterministic delay detection, LLM explanations, media preprocessing, Gemini vision integration, and deterministic progress aggregation.

However, **it is not yet functionally complete end-to-end over HTTP**. Specifically, the Phase 8.4/8.5 vision-to-progress pipeline stops short of HTTP exposure and automatic/triggered integration:

- **No API endpoint retrieves persisted `AnalysisResult` records**, component-level observations, or `INSUFFICIENT_EVIDENCE` diagnostics.
- **Deterministic progress aggregation (`progress_aggregation_service.py`) is not connected** to `execute_vision_analysis_job()` or any API endpoint—so vision observations stay trapped inside `analysis_results` unless invoked directly via Python.
- **Core Project Manager CRUD/reporting gaps remain** (no `GET /api/projects/{project_id}`, `PATCH/DELETE /api/projects/{project_id}`, or `GET /api/projects/{project_id}/assignments` list of assigned engineers).
- **Several reliability/data-integrity gaps need closing before production/demo handoff**, including a `GET .../progress/latest` vs. delay-authority mismatch, missing DB-level uniqueness on `ProgressRecord(analysis_job_id)` for `ai_estimate`, and missing composite foreign keys on `AnalysisJob` / `AnalysisResult`.

**Severity Summary Across Findings:**
- **Critical:** 0
- **High:** 5
- **Medium:** 9
- **Low:** 6

---

## 2. Implemented Functionality Inventory

### 2.1 API Surface (32 Routes Verified in `app/api/routes/`)

- **Health:** `GET /health` ([health.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/health.py))
- **Authentication ([auth.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/auth.py)):** `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- **Projects & Assignments ([projects.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/projects.py)):** `POST /api/projects`, `GET /api/projects`, `GET /api/projects/assigned`, `POST /api/projects/{project_id}/assignments`, `DELETE /api/projects/{project_id}/assignments/{engineer_id}`, `PATCH /api/projects/{project_id}/location`
- **Schedule ([schedule.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/schedule.py)):** Full CRUD for `/api/projects/{project_id}/activities` (`POST`, `GET` list, `GET` detail, `PATCH`, `DELETE`) and `/api/projects/{project_id}/milestones` (`POST`, `GET` list, `GET` detail, `PATCH`, `DELETE`)
- **Evidence & GPS ([evidence.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/evidence.py)):** `POST /api/projects/{project_id}/evidence`, `GET /api/projects/{project_id}/evidence`, `GET /api/projects/{project_id}/evidence/{evidence_id}`, `GET /api/projects/{project_id}/evidence/{evidence_id}/download`, `DELETE /api/projects/{project_id}/evidence/{evidence_id}`
- **Analysis Jobs ([analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py)):** `POST /api/projects/{project_id}/evidence/{evidence_id}/analysis` (with optional `?execute=true`), `GET /api/projects/{project_id}/analysis-jobs`, `GET /api/projects/{project_id}/analysis-jobs/{job_id}`
- **Progress ([progress.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/progress.py)):** `POST /api/projects/{project_id}/activities/{activity_id}/progress/confirm`, `GET /api/projects/{project_id}/activities/{activity_id}/progress`, `GET /api/projects/{project_id}/activities/{activity_id}/progress/latest`
- **Delay Detection & Explanations ([delays.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/delays.py)):** `POST /api/projects/{project_id}/activities/{activity_id}/delay-assessment`, `POST /api/projects/{project_id}/delay-assessments/evaluate`, `GET /api/projects/{project_id}/delay-assessments`, `GET /api/projects/{project_id}/activities/{activity_id}/delay-assessments/latest`, `POST /api/projects/{project_id}/delay-assessments/{assessment_id}/explanation`, `GET /api/projects/{project_id}/delay-assessments/{assessment_id}/explanation`
- **RAG Synchronization ([rag.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/rag.py)):** `POST /api/projects/{project_id}/rag/synchronize`

### 2.2 Core Services & AI Subsystems

- **Security:** Argon2 password hashing (`hash_password`, `verify_password`) and PyJWT HS256 bearer tokens (`create_access_token`, `decode_access_token`) in [security.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/core/security.py); role & token validation in [dependencies.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/dependencies.py).
- **Evidence & GPS Verification:** Secure UUID local storage outside static routes, chunked size enforcement (`10 MB` photos, `50 MB` videos), traversal-safe `resolve_evidence_file_path()`, and Haversine geofencing in [evidence_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/evidence_service.py).
- **Media Preprocessing (Phase 8.2):** EXIF transposition, RGB normalization, LANCZOS downscaling, OpenCV streaming keyframe extraction, Laplacian blur filtering, and thumbnail MAD deduplication in [media_preprocessing_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/media_preprocessing_service.py).
- **AI Providers & Vision (Phase 7 + 8.3/8.4):** Provider abstractions (`BaseLLMProvider`, `BaseEmbeddingProvider`, `BaseVisionProvider`), Gemini async `httpx` clients, `Disabled*` and `Mock*` fallbacks, and independent factory selectors in [ai_providers.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/ai_providers.py), [vision_providers.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/vision_providers.py), [gemini_provider.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/gemini_provider.py), [gemini_vision_provider.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/gemini_vision_provider.py), and [ai_factory.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/ai_factory.py).
- **Deterministic Progress Aggregation (Phase 8.5):** Scope-normalized RCC component weighting, stage/condition mapping, sufficiency gates, and `create_ai_progress_record()` wiring in [progress_aggregation_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_aggregation_service.py).
- **Delay Detection & RAG Explanations (Phase 7):** Rule-based delay classification in [delay_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/delay_service.py); RAG formatting, incremental SHA-256 + `pgvector` indexing, project-isolated cosine retrieval, and grounded LLM explanations in [rag_document_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_document_service.py), [rag_indexing_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_indexing_service.py), [rag_retrieval_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_retrieval_service.py), [delay_explanation_prompt.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/delay_explanation_prompt.py), and [delay_explanation_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/delay_explanation_service.py).

---

## 3. Verification of Known Potential Gaps (Source-Verified)

| # | Audit Question | Verified Answer & Evidence |
| --- | --- | --- |
| 1 | **Is deterministic progress aggregation automatically connected to successful vision analysis execution?** | **No.** `execute_vision_analysis_job()` in [analysis_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/analysis_service.py) stops after persisting `AnalysisResult`, marking `AnalysisJob` `completed`, and calling `sync_project_rag_safely()`. Neither `execute_vision_analysis_job()` nor any API route calls `aggregate_and_persist_ai_progress()` in [progress_aggregation_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_aggregation_service.py). |
| 2 | **Does a dedicated API exist to retrieve persisted `AnalysisResult` records?** | **No.** [analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py) only exposes `AnalysisJob` routes (`/analysis-jobs` and `/analysis-jobs/{job_id}`). No route returns `AnalysisResult` rows (`result` JSON, recognized components, observed stage, limitations, frame timestamps). |
| 3 | **Can component-level progress estimates and insufficient-evidence results be retrieved through APIs?** | **No.** `ActivityProgressAggregation` (`component_estimates`, `status=INSUFFICIENT_EVIDENCE`, `insufficiency_reasons`, coverage ratios) is returned only as a Python dataclass by `estimate_activity_progress_from_observation()` / `aggregate_and_persist_ai_progress()` and is not persisted as structured API-accessible fields or exposed via HTTP. |
| 4 | **Is duplicate AI progress protection sufficient under concurrent execution?** | **Partially — service-level lock exists, DB-level constraint is missing.** `aggregate_and_persist_ai_progress()` locks `AnalysisJob` with `with_for_update()` before checking `ProgressRecord`. However, `progress_records` in [progress_record.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/progress_record.py) has no unique constraint on `(analysis_job_id, source)`, and direct callers of `progress_service.create_ai_progress_record()` bypass the lock and duplicate check completely. |
| 5 | **Does manager-confirmed progress consistently take precedence over AI estimates?** | **Consistent in delay detection, inconsistent in `GET .../progress/latest`.** `_get_latest_progress_record()` in [delay_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/delay_service.py) prioritizes `source="manual_confirmation"` and `create_ai_progress_record()` preserves `Activity.progress` when manual confirmation exists. However, `get_latest_activity_progress()` in [progress_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_service.py) (`GET .../progress/latest`) orders purely by `(recorded_at DESC, id DESC)`, so it can return a newer `ai_estimate` as "latest" even when delay detection treats an older `manual_confirmation` as authoritative. |
| 6 | **Does RAG indexing include all required project information?** | **Mostly yes (8 source types), with minor gaps.** [rag_document_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_document_service.py) indexes `project`, `activity`, `milestone`, `progress_record`, `evidence`, `analysis_job`, `analysis_result`, and `delay_assessment`. `ProjectAssignment` (engineer roster per project) and `User` display names are not indexed, and `INSUFFICIENT_EVIDENCE` aggregation failures are not persisted/indexed (though `AnalysisResult.missing_visual_evidence` is). |
| 7 | **Can project managers retrieve all information required for project reporting?** | **No.** Missing `GET /api/projects/{project_id}` detail, `GET /api/projects/{project_id}/assignments` (assigned engineers), `GET /api/projects/{project_id}/analysis-results`, component-level progress / insufficiency breakdowns, and RAG index status inspection. |
| 8 | **Do any existing endpoints expose internal errors or insufficiently validate permissions?** | **No critical exposure found; minor validation/operational gaps exist.** Auth, ownership, engineer assignment, and cross-project `404` checks are consistently enforced across routes, and AI/file failures are sanitized (`_sanitize_error_message`, `_sanitize_log_text`, `_sanitize_failure_reason`). Gaps: `DEBUG=True` default in [config.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/core/config.py), unvalidated string `location_verification_status` filter in [evidence.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/evidence.py), no pagination on list endpoints, and no rate limiting on auth/AI routes. |

---

## 4. Workflow Audit (Project Manager & Site Engineer)

### 4.1 Project Manager Workflow

| Step | Existing Support | Status |
| --- | --- | --- |
| Register & authenticate | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` | **Complete** |
| Create & list projects | `POST /api/projects`, `GET /api/projects` | **Partial** — missing `GET /{project_id}`, `PATCH /{project_id}`, `DELETE /{project_id}` |
| Assign & remove site engineers | `POST /api/projects/{id}/assignments`, `DELETE /.../assignments/{eng_id}` | **Partial** — cannot `GET` assigned engineers list or discover `engineer_id` via API |
| Create & manage activities and milestones | Full CRUD in [schedule.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/schedule.py) | **Complete** |
| Configure site coordinates | `PATCH /api/projects/{id}/location` | **Complete** |
| View evidence & GPS verification | `GET /evidence`, `GET /evidence/{id}`, `GET /evidence/{id}/download` | **Complete** |
| View AI analysis & progress estimates | `GET /analysis-jobs`, `GET /progress` | **Broken / Incomplete** — cannot view `AnalysisResult` observations, cannot trigger/view `ActivityProgressAggregation` component breakdowns or `INSUFFICIENT_EVIDENCE` diagnostics, and `?execute=true` never generates `ai_estimate` `ProgressRecord` |
| Confirm progress manually | `POST /api/projects/{id}/activities/{aid}/progress/confirm` | **Complete** (note `GET .../progress/latest` ordering caveat vs. delay authority) |
| View delay assessments & explanations | `POST/GET /delay-assessments*`, `POST/GET .../explanation`, `POST /rag/synchronize` | **Complete** |

### 4.2 Site Engineer Workflow

| Step | Existing Support | Status |
| --- | --- | --- |
| Authenticate | `POST /api/auth/login`, `GET /api/auth/me` | **Complete** |
| View assigned projects | `GET /api/projects/assigned` | **Partial** — no `GET /api/projects/{project_id}` detail endpoint |
| View activities & milestones | `GET /activities*`, `GET /milestones*` | **Complete** |
| Upload evidence & view GPS status | `POST /evidence`, `GET /evidence*`, `DELETE /evidence/{id}` | **Complete** |
| Request & execute vision analysis | `POST /evidence/{id}/analysis?execute=true`, `GET /analysis-jobs*` | **Partial** — executes up to `AnalysisResult`, does not run progress aggregation; if `execute=false` is used (default), **no separate execute endpoint exists** to trigger execution of a `pending` job over HTTP |
| Access analysis results & progress history | `GET /progress`, `GET /progress/latest` | **Incomplete** — cannot read `AnalysisResult` records or component-level estimates via HTTP |

---

## 5. Missing APIs Summary

1. **High:** `GET /api/projects/{project_id}/analysis-results` and `GET /api/projects/{project_id}/analysis-results/{result_id}` (and/or `GET /analysis-jobs/{job_id}/result`) in [analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py).
2. **High:** API connection / endpoint to run or inspect deterministic progress aggregation (`aggregate_and_persist_ai_progress()` & component-level / `INSUFFICIENT_EVIDENCE` details), plus an option for pending `AnalysisJob` execution (`POST /analysis-jobs/{job_id}/execute` or automatic/optional aggregation flag on `POST .../analysis?execute=true`).
3. **High:** `GET /api/projects/{project_id}`, `PATCH /api/projects/{project_id}`, `DELETE /api/projects/{project_id}`, and `GET /api/projects/{project_id}/assignments` in [projects.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/projects.py).
4. **Medium:** Endpoint or schema field exposing authoritative progress vs. raw latest progress on `GET /api/projects/{project_id}/activities/{activity_id}/progress` (or aligning `get_latest_activity_progress()`).
5. **Low:** `GET /api/projects/{project_id}/rag/status` (document count / last updated timestamp per project) and `GET /api/projects/{project_id}/engineers` or user lookup for assignment UX.

---

## 6. Security & Reliability Findings (Classified by Severity)

### Critical
*None identified.* Authentication, Argon2 hashing, JWT validation, SQL `project_id` isolation, traversal-safe file download, and secret sanitization in AI failure paths are properly implemented.

### High
1. **[High] Unwired Vision-to-Progress Pipeline & Missing `AnalysisResult` / Aggregation Read APIs**
   - *Where:* [analysis_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/analysis_service.py) (`execute_vision_analysis_job`), [progress_aggregation_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_aggregation_service.py) (`aggregate_and_persist_ai_progress`), [analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py), [progress.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/progress.py).
   - *Impact:* End-to-end automated progress monitoring cannot be completed via HTTP APIs.

2. **[High] Project Management Read/Update/Delete & Assignment Listing Gaps**
   - *Where:* [projects.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/projects.py) and [project_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/project_service.py).
   - *Impact:* Managers cannot view a single project by ID, edit project dates/status/name, delete a project via API, or list assigned engineers on a project.

3. **[High] Missing Database-Level Uniqueness for AI `ProgressRecord` per `AnalysisJob`**
   - *Where:* [progress_record.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/progress_record.py) (`analysis_job_id`) and [progress_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_service.py) (`create_ai_progress_record`).
   - *Impact:* Direct callers of `create_ai_progress_record()` bypass `aggregate_and_persist_ai_progress()`'s `SELECT ... FOR UPDATE` lock, allowing duplicate `ai_estimate` rows for the same `analysis_job_id` under concurrent or repeated calls.

### Medium
4. **[Medium] Inconsistency Between `GET .../progress/latest` and Delay Authority**
   - *Where:* `get_latest_activity_progress()` in [progress_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_service.py) vs. `_get_latest_progress_record()` in [delay_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/delay_service.py).
   - *Impact:* When a manager confirms `20%` and a newer `ai_estimate` records `66.3%`, delay detection rightly uses `20%`, while `GET .../progress/latest` returns `66.3%`.

5. **[Medium] Synchronous Long-Running Execution & Blocking Risk on `POST .../analysis?execute=true`**
   - *Where:* `create_evidence_analysis_job()` in [analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py) and `execute_vision_analysis_job()` in [analysis_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/analysis_service.py).
   - *Impact:* Video preprocessing + `VISION_TIMEOUT_SECONDS` (`30s`) + synchronous RAG embedding sync can block the ASGI worker response past typical HTTP client/proxy timeouts, and `execute=false` leaves `pending` jobs with no HTTP execution endpoint. (Project managers also receive `403` on analysis requests since only `site_engineer` is permitted.)

6. **[Medium] No `AnalysisJob` / `Evidence` Foreign Keys on `AnalysisResult` & Missing Composite Project FKs on `AnalysisJob`/`AnalysisResult`**
   - *Where:* [analysis_result.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/analysis_result.py) and [analysis_job.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/analysis_job.py).
   - *Impact:* Linking `AnalysisResult` to `analysis_job_id`/`evidence_id` solely inside JSON prevents SQL FK integrity and efficient indexed queries; `AnalysisJob` also lacks composite `(activity_id, project_id)` and `(evidence_id, project_id)` DB constraints.

7. **[Medium] Orphaned Disk File Risk in `delete_evidence()` & Memory/Validation Details**
   - *Where:* `delete_evidence()` in [evidence_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/evidence_service.py) deletes the DB record before unlinking the file (`stored_file.unlink(missing_ok=True)` without error logging); `list_project_evidence()` and `list_project_delay_assessments()` silently return `[]` for invalid `location_verification_status` strings or cross-project `activity_id` query filters.

8. **[Medium] `DEBUG=True` Default & Plain `str` Secret Fields in `Settings`**
   - *Where:* [config.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/core/config.py) (`DEBUG: bool = True`, `JWT_SECRET_KEY: str`, `DATABASE_URL: str`) and [.env.example](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/.env.example).
   - *Impact:* Unlike `GEMINI_API_KEY: SecretStr`, `JWT_SECRET_KEY` and `DATABASE_URL` are plain `str` so accidental `repr(settings)` exposes them; `DEBUG=True` default should be hardened for non-dev environments. *(Future hardening recommendation: switch `JWT_SECRET_KEY` / `DATABASE_URL` to `SecretStr` and add CORS / rate limiting / global 500 handler in [main.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/main.py).)*

9. **[Medium] Unbounded `captured_at` & Missing Pagination on All List Endpoints**
   - *Where:* [evidence.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/evidence.py), [projects.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/projects.py), [schedule.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/schedule.py), [progress.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/progress.py), [delays.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/delays.py), [analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py).
   - *Impact:* Large projects return unbounded result sets in memory. *(Future hardening recommendation: add `limit`/`offset` pagination.)*

### Low
10. **[Low] `ProgressUpdate` Legacy Table Unused:** [progress_update.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/progress_update.py) creates `progress_updates`, which has no services, routes, or RAG indexing.
11. **[Low] No `pool_pre_ping=True` in Async Engine:** `create_async_engine` in [database.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/db/database.py) omits `pool_pre_ping=True` for recovering stale Docker/PostgreSQL connections.
12. **[Low] Fixed `VECTOR(768)` Dimension Coupling:** Changing `EMBEDDING_DIMENSION` in `.env` without a migration breaks inserts into `rag_documents.embedding` ([rag_document.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/rag_document.py)).
13. **[Low] Missing `pgvector` ANN Index (HNSW/IVFFlat):** Sequential scan on `rag_documents` filtered by `project_id` works for small datasets, but will slow down at high document counts.
14. **[Low] `ProjectAssignment` Not Indexed in RAG:** [rag_document_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_document_service.py) omits engineer assignment context.
15. **[Low] Outdated `backend/README.md`:** [README.md](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/README.md) lacks Alembic, Docker port `5433`, AI/Vision `.env` variables, and `pytest` instructions.

---

## 7. Database & Migration Audit

- **Migration Chain Verified (`258a4c74a5e4 (head)`):**
  `43eb2a37b015` → `a45da5f829a7` → `a7e81e38bf69` → `06fbcff438b0` → `40f6dfe8e25b` → `f0f9562e2d69` → `d8646fe89f84` → `a002adc5bf7d` → `258a4c74a5e4` (`head`), all applied cleanly in PostgreSQL (`alembic current` confirmed `258a4c74a5e4 (head)`).
- **Strong Invariants Already Protected at DB Level:**
  - `users.role` check constraint (`ck_users_role_valid`), unique `username`/`email`.
  - `project_assignments` unique `(project_id, engineer_id)`.
  - `projects` coordinate-pair and positive geofence checks (`ck_projects_site_coordinates_pair`, `ck_projects_geofence_radius_positive`).
  - Composite project-activity foreign keys (`fk_evidences_activity_project`, `fk_progress_records_activity_project`, `fk_delay_assessments_activity_project`, `fk_rag_documents_activity_project`) and assessment-project FK (`fk_delay_explanations_assessment_project`).
  - Partial unique active-job constraint (`uq_analysis_jobs_active_evidence` where `status IN ('pending', 'processing')`).
  - `rag_documents` unique `(project_id, source_type, source_id)`, non-empty content check, and `VECTOR(768)`.
- **Missing DB Constraints (Future Migration Candidates):**
  1. Partial unique index on `progress_records(analysis_job_id)` where `source = 'ai_estimate' AND analysis_job_id IS NOT NULL`.
  2. Dedicated nullable `analysis_job_id` & `evidence_id` FKs + composite `(activity_id, project_id)` FK on `analysis_results` (and composite `(evidence_id, project_id)` / `(activity_id, project_id)` FKs on `analysis_jobs`).
  3. Date-order checks `planned_end_date >= planned_start_date` on `projects` and `activities`, plus valid `status` check constraints on `projects`, `activities`, and `milestones`.
  4. Decision on retiring unused `progress_updates` table.

---

## 8. Testing Audit

- **Current Suite (`72 passed`, 15 files):** Strong coverage of auth, permissions, schedule CRUD, geofence math, RAG `pgvector` operations on real PostgreSQL, media preprocessing with synthetic JPEGs/MP4s, mocked Gemini HTTP requests/timeouts, and deterministic progress aggregation rules.
- **Verified Testing Gaps:**
  1. **Zero real concurrency tests:** No `asyncio.gather` race tests against PostgreSQL for concurrent `aggregate_and_persist_ai_progress()`, concurrent `create_ai_progress_record()`, or concurrent `POST .../analysis` hitting `uq_analysis_jobs_active_evidence`.
  2. **Missing API tests for unimplemented routes:** No HTTP tests for `AnalysisResult` retrieval, `ActivityProgressAggregation` exposure, `GET/PATCH/DELETE /api/projects/{id}`, or `GET /assignments`.
  3. **End-to-end RAG + `analysis_result` → `DelayExplanation` gap:** `test_vision_pipeline.py` verifies `rag_documents` stores `source_type="analysis_result"`, and `test_delay_explanation.py` tests explanations, but no single test verifies `retrieve_relevant_documents()` + `generate_delay_explanation()` citing a real `analysis_result` + `ai_estimate` + `manual_confirmation` together.
  4. **Evidence upload/delete edge cases:** Missing tests for rollback file cleanup on DB failure during `upload_evidence()`, streaming `413` video size limit (`MAX_VIDEO_SIZE_MB=50`), and `404` on `download_evidence()` after `delete_evidence()`.
  5. **Live Gemini smoke test:** All Gemini LLM/Embedding/Vision calls are mocked via `httpx.MockTransport` or `Mock*` providers; live schema acceptance of `VISION_RESPONSE_SCHEMA` (notably `"nullable": True` on `cannot_assess_reason`) on the configured `VISION_MODEL` (`gemini-3.5-flash-lite`) has not been verified against Google's live endpoint without a configured `GEMINI_API_KEY`.

---

## 9. Prioritized Implementation Roadmap to Completion

| Priority | Task | Scope & Target Files |
| --- | --- | --- |
| **P0 (High)** | **Connect Vision Analysis → Deterministic Progress Aggregation** | Wire optional/explicit aggregation after `execute_vision_analysis_job()` (while preserving Phase 8.4 tests or adding `aggregate: bool` / dedicated trigger) and persist/return `ActivityProgressAggregation` details ([analysis_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/analysis_service.py), [progress_aggregation_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_aggregation_service.py)). |
| **P0 (High)** | **Add `AnalysisResult` & Progress Aggregation Read APIs** | Add `GET /api/projects/{id}/analysis-results` (filterable by `activity_id` / `evidence_id` / `analysis_job_id`), detail route, and component/insufficiency breakdown endpoints ([analysis.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/analysis.py), [progress.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/progress.py)). |
| **P0 (High)** | **Complete Project & Assignment Read/Manage Endpoints** | Add `GET /api/projects/{id}`, `PATCH /api/projects/{id}`, `DELETE /api/projects/{id}`, and `GET /api/projects/{id}/assignments` ([projects.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/api/routes/projects.py), [project_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/project_service.py)). |
| **P1 (High/Med)** | **Database Hardening Migration** | Add partial unique index on `progress_records(analysis_job_id)` for `ai_estimate` (plus `IntegrityError` handling in `create_ai_progress_record`), `analysis_job_id`/`evidence_id` FKs on `analysis_results`, and composite project FKs on `analysis_jobs`. |
| **P1 (Med)** | **Align `GET .../progress/latest` with Delay Authority** | Make `get_latest_activity_progress()` reflect `manual_confirmation` precedence (or return both authoritative & latest AI estimate clearly) in [progress_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_service.py). |
| **P1 (Med)** | **Pending Job Execution Endpoint & Query Filter Validation** | Allow executing an existing `pending` `AnalysisJob` (and allow owning managers if desired), validate `location_verification_status` enum on `GET /evidence`, and add `pool_pre_ping=True` in [database.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/db/database.py). |
| **P2 (Med/Low)** | **Concurrency, End-to-End RAG/Vision, & Config Hardening** | Add PostgreSQL `asyncio.gather` concurrency tests, end-to-end `analysis_result` → RAG → `DelayExplanation` tests, `SecretStr` for `JWT_SECRET_KEY`/`DATABASE_URL`, `limit`/`offset` pagination, optional live Gemini smoke test, and updated [backend/README.md](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/README.md). |

---

## 10. Definition of Backend Functional Completion

The SiteSightAI backend can be considered **functionally complete** when all of the following are verified against Docker PostgreSQL:

1. **Full Manager & Engineer HTTP Workflows:** Every workflow step in Section 4 works exclusively via documented REST endpoints—including project detail/update/delete, viewing assigned engineers, retrieving `AnalysisResult` observations, inspecting component-level estimates and `INSUFFICIENT_EVIDENCE` diagnostics, and viewing authoritative progress.
2. **Closed-Loop Vision-to-Delay Pipeline:** Executing vision analysis produces validated `AnalysisResult` rows, deterministically triggers progress aggregation (`ProgressRecord(source="ai_estimate")` when sufficient, explicit `INSUFFICIENT_EVIDENCE` without fake percentages when insufficient), feeds `DelayAssessment` when no manager confirmation exists, respects manager-confirmed precedence when both exist, and syncs RAG documents for grounded `DelayExplanation` generation.
3. **Database-Enforced Concurrency & Integrity:** Concurrent processing cannot create duplicate active `AnalysisJob` or duplicate `ai_estimate` `ProgressRecord` rows (protected at both service and PostgreSQL unique-index layers), and `AnalysisResult`/`AnalysisJob` cross-project relationships are enforced by foreign keys.
4. **Verification Gate:** Complete `pytest` suite passes with zero failures, including real PostgreSQL concurrency tests, permission checks, failure-path tests, and a documented manual verification against the live Gemini API (when a valid `GEMINI_API_KEY` is supplied).
