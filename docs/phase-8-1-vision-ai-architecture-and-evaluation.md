# SiteSightAI — Phase 8.1: Vision AI Architecture and Model Evaluation

> **Status:** Architecture Design & Technical Evaluation (No inference code, dependencies, endpoints, or database changes implemented in this step.)
> **Target Environment:** Windows 11 x64, Intel Core i7-13620H, 16 GB DDR5 RAM, Intel integrated graphics (no dedicated NVIDIA GPU).

---

## 1. Executive Summary

SiteSightAI already has a complete backend foundation for project management, activity schedules, GPS-verified photo/video evidence uploads, asynchronous job tracking (`AnalysisJob`), storage models (`AnalysisResult`, `ProgressRecord`), deterministic delay detection (`DelayAssessment`), and RAG-grounded LLM explanations (`DelayExplanation`, `pgvector`).

To analyze uploaded construction photos and videos reliably without asking an LLM to guess whole-building completion percentages from a single image, SiteSightAI should adopt a **provider-independent hybrid architecture**:

1. **Deterministic Python preprocessing** validates images, inspects video metadata, extracts representative keyframes, and filters out blurry or near-duplicate frames.
2. **A cloud multimodal Vision-Language Model (recommended initial provider: Google Gemini Flash)** performs structured visual perception — identifying the scene, visible construction components, construction stage, visible conditions, and explicit visibility limitations — using strict JSON Schema output.
3. **Deterministic Python post-processing** aggregates component observations into `ProgressRecord(source="ai_estimate")` **only when defensible coverage and confidence criteria are met**, keeps AI estimates strictly separate from `ProgressRecord(source="manual_confirmation")`, and triggers existing RAG synchronization (`sync_project_rag_safely`).

Local open-weight VLM inference (such as Qwen2.5-VL-7B or Qwen3-VL-8B) is **not practical** on the current CPU-only 16 GB RAM laptop hardware, so local VLM execution should remain an optional future deployment target for dedicated GPU servers behind the same provider-independent interface.

---

## 2. Existing Codebase Audit (Reuse vs. Extend)

### 2.1 Components Ready to Reuse Directly

| Existing Module / Model | Current Role | How Phase 8.2+ Reuses It |
| --- | --- | --- |
| [config.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/core/config.py) | Centralizes `LLM_PROVIDER`, `GEMINI_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `UPLOAD_DIR`, `MAX_PHOTO_SIZE_MB` (10 MB), `MAX_VIDEO_SIZE_MB` (50 MB) | Reuse `GEMINI_API_KEY`, upload directories, and timeout patterns; add vision-specific settings cleanly in Phase 8.2 |
| [evidence.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/evidence.py) & [evidence_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/evidence_service.py) | Stores validated `.jpg/.jpeg/.png/.webp` photos and `.mp4/.mov/.webm` videos outside web roots with UUID filenames, `captured_at`, and Haversine GPS status | Reuse private local storage, MIME validation, `resolve_evidence_file_path()`, and location metadata |
| [analysis_job.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/analysis_job.py) & [analysis_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/analysis_service.py) | Tracks `pending` → `processing` → `completed` / `failed`, enforces single active job per evidence (`uq_analysis_jobs_active_evidence`), defines `BaseAnalysisProvider` | Reuse full job lifecycle, permissions, duplicate prevention, and safe failure recording (`failure_reason`) |
| [analysis_result.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/analysis_result.py) | Stores `analysis_type`, `result` (`JSON`), `confidence` (`0..1`), `model_version`, `created_at` linked to `project_id` and nullable `activity_id` | Reuse to persist rich structured vision observations (`VisionAnalysisOutput.model_dump()`) |
| [progress_record.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/progress_record.py) & [progress_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/progress_service.py) | Separates `ai_estimate` from `manual_confirmation`; `create_ai_progress_record()` already rejects placeholder or incomplete jobs | Reuse `create_ai_progress_record()` once deterministic aggregation confirms an estimate is defensible |
| [ai_providers.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/ai_providers.py) & [ai_factory.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/ai_factory.py) | Provider abstraction (`Disabled*`, `Mock*`, `Gemini*`) and factory missing-key fallback | Mirror the exact same pattern for `BaseVisionProvider`, `DisabledVisionProvider`, `MockVisionProvider`, and `GeminiVisionProvider` |
| [rag_document_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_document_service.py), [rag_indexing_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/rag_indexing_service.py), & [delay_explanation_service.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/delay_explanation_service.py) | Indexes metadata (never raw media bytes) and explains deterministic `DelayAssessment` rows | Reuse automatically: once vision produces `AnalysisJob` updates and `ProgressRecord(source="ai_estimate")`, existing RAG sync indexes them cleanly |

### 2.2 Gaps Requiring Extension in Future Steps

1. **No Media Processing Libraries Installed:** [requirements.txt](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/requirements.txt) has no image or video manipulation libraries (`Pillow`, `opencv-python-headless`, `imagehash`, or `ffmpeg` wrapper) yet.
2. **Text-Only Multimodal Client:** `GeminiLLMProvider` in [gemini_provider.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/gemini_provider.py) currently sends only text parts (`{"text": user_prompt}`), not `inlineData` or Files API URIs.
3. **Traceability Between `AnalysisResult` and `AnalysisJob` / `Evidence`:** `AnalysisResult` currently has `project_id` and `activity_id` foreign keys, without `evidence_id` or `analysis_job_id` columns (whereas `ProgressRecord` has both). Extending `AnalysisResult` (or storing job/evidence IDs inside `result` JSON) is an explicit decision item in Section 9.
4. **Placeholder Provider Only:** `PlaceholderAnalysisProvider` returns `"AI analysis not configured"`; a real vision orchestrator must wire preprocessing → `BaseVisionProvider` → deterministic validation → `AnalysisResult` → optional `ProgressRecord`.

---

## 3. Vision Model & Approach Evaluation

> **Evidence Note:** Model capabilities, context limits, pricing structures, and license terms below distinguish **verified facts** from current official documentation (`ai.google.dev`, Qwen repositories, Ultralytics/Meta license docs) vs. **engineering estimates** for SiteSightAI workloads. No accuracy percentages are invented or claimed.

### 3.1 Option A: Google Gemini Multimodal API

- **Capabilities (Verified):**
  - Native multimodal input accepting images, video, audio, and text within a **1,048,576-token** context window and up to **65,536 output tokens**, with native JSON Schema structured output (`responseMimeType: "application/json"` + `responseSchema`).
  - Supports inline `base64` payloads up to **20 MB total request size** and larger assets (up to **2 GB** standard) via the **Gemini Files API**.
  - Video input consumes approximately **100 tokens/second** at default/low media resolution or **300 tokens/second** at high resolution; images consume tiled token budgets (~258+ tokens baseline depending on resolution/tiling).
- **Model Lifecycle Note (Verified):**
  - The repository currently configures `gemini-2.5-flash` in [config.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/core/config.py). Official `ai.google.dev` documentation marks earlier 2.5-series endpoints as transitioning/deprecated in favor of current Flash releases / `gemini-flash-latest` aliases, so `VISION_MODEL` must remain configurable via `.env`.
- **Pricing & Free Tier (Verified):**
  - **Free Tier (Google AI Studio):** Zero cost for prototyping with rate limits (region-dependent, historically ~1,500 RPD cap for Flash tiers; unavailable in EU, UK, and Switzerland). **Data privacy caveat:** free-tier prompts and uploaded media may be used by Google to improve products/models.
  - **Pay-As-You-Go Tier:** Inputs and outputs are **not** used to train Google models. Historical Gemini 2.5 Flash rates were ~$0.30 / 1M input tokens (text/image/video) and ~$2.50 / 1M output tokens (with ~50% discounts available via Batch API).
- **Construction Suitability (Engineering Assessment):**
  - **Strengths:** Strong zero-shot scene understanding, understands complex relationships (rebar vs. formwork vs. cured concrete, MEP rough-ins, finishing work), handles multi-image and short video walk-throughs without building custom object classes from scratch, and zero local GPU footprint.
  - **Limitations:** Cannot measure physical dimensions reliably from monocular photos; prone to overconfident guessing if asked directly for an overall percentage without strict schema & uncertainty rules.

### 3.2 Option B: Open-Weight Vision-Language Models (`Qwen2.5-VL` / `Qwen3-VL`)

- **Capabilities (Verified):**
  - Dynamic image resolution and multi-frame temporal video reasoning (`Qwen3-VL` adds Text-Timestamp Alignment and Interleaved-MRoPE up to 256K native context).
- **Licensing (Verified):**
  - **Qwen2.5-VL-7B** and **Qwen2.5-VL-32B** (and Qwen3-VL standard variants) are **Apache 2.0** (permissive commercial use).
  - **Qwen2.5-VL-3B** and **Qwen2.5-VL-72B** use the custom **Qwen License** (includes scale/competitive-training restrictions requiring legal review before commercial scaling).
- **Hardware Requirements (Verified / Estimated):**
  - **3B–4B quantized (INT4):** ~6–8 GB VRAM (still weak on subtle construction details and multi-frame reasoning).
  - **7B–8B (`Qwen2.5-VL-7B` / `Qwen3-VL-8B`):** ~16–18 GB VRAM in BF16, ~12–16 GB VRAM in INT4/FP8; **24 GB VRAM GPU** (e.g., RTX 3090/4090) recommended once video frame tokens and KV cache are factored in.
  - **32B / 72B:** Requires datacenter GPUs (A100/H100 80 GB or multi-GPU nodes).
- **Feasibility on Target Machine (i7-13620H, 16 GB DDR5, Intel iGPU, No NVIDIA GPU):**
  - **Not practical.** Running a 7B+ VLM on CPU + 16 GB shared RAM alongside Windows 11, Docker Desktop PostgreSQL, and FastAPI leaves insufficient memory and yields multi-minute per-image/video latency. Useful only if SiteSightAI later deploys a separate GPU inference server (e.g., vLLM) behind `BaseVisionProvider`.

### 3.3 Option C: Dedicated Computer Vision Models (`YOLO11` / `YOLOv8`, `RT-DETR`, `SAM 2`)

- **Capabilities (Verified):**
  - Fast bounding-box detection (`YOLO11`/`YOLOv8`, `RT-DETR`) and zero-shot/promptable pixel segmentation (`SAM 2`).
- **Licensing (Verified — Critical Distinction):**
  - **Ultralytics YOLOv8 / YOLO11:** Dual-licensed under **AGPL-3.0** or paid **Ultralytics Enterprise License**. Using Ultralytics in a proprietary/closed-source SaaS or on-site commercial product without open-sourcing the full stack violates AGPL-3.0 unless a paid enterprise license is purchased.
  - **RT-DETR (Apache 2.0 base implementations)** & **SAM 2 (Apache 2.0):** Permissive for commercial and academic deployment without copyleft disclosure requirements.
- **Training Data & Construction Suitability (Verified / Estimated):**
  - Public construction datasets such as **ACID** (~10,000+ images), **MOCS** (~41,000+ images, 13 classes), and **SODA** predominantly label **equipment, vehicles, workers, and PPE** — *not* structural completion stages (excavation, rebar tying, formwork, concrete pouring, masonry, plastering).
  - Pre-trained COCO models cannot classify construction stage or component completion out of the box. Training a dedicated CV detector for building components requires collecting, defining, and pixel-annotating a custom structural dataset (though **SAM 2** under Apache 2.0 is well suited to accelerate future dataset annotation!).
  - Can run small exported ONNX/OpenVINO models on CPU, but without a labeled structural dataset, dedicated CV alone is unsuitable as the primary engine for SiteSightAI Phase 8.

### 3.4 Comparison Matrix

| Criterion | Gemini Multimodal API (Cloud VLM) | Qwen2.5-VL / Qwen3-VL (Open-Weight VLM) | Dedicated CV (`YOLO11` / `RT-DETR` / `SAM 2`) |
| --- | --- | --- | --- |
| **Scene & Stage Reasoning** | Strong zero-shot reasoning across stages | Strong on 7B+/32B variants | None out-of-box without custom classifier/rules |
| **Component Recognition** | Good semantic naming; no pixel masks by default | Good semantic + grounding boxes | High geometric precision *only* for trained classes |
| **Video Understanding** | Native video + multi-frame context | Native multi-frame + timestamps (`Qwen3-VL`) | Frame-by-frame detection; needs tracker/rules |
| **Hardware on Dev Laptop (16 GB RAM, iGPU)** | **Feasible** (lightweight HTTP call) | **Impractical** (needs 12–24+ GB discrete VRAM) | Small CPU ONNX feasible, training needs GPU |
| **Licensing** | Proprietary API; free tier allows model training; paid tier protects data | Apache 2.0 (7B/14B/32B); Qwen License (3B/72B) | Ultralytics YOLO = **AGPL-3.0**; RT-DETR & SAM 2 = **Apache 2.0** |
| **Dataset Readiness** | Works zero-shot + prompt calibration | Works zero-shot; fine-tuning needs GPU + data | Requires custom labeled structural dataset |
| **Cost Profile** | Free prototyping tier; ~$0.30/1M in, ~$2.50/1M out (2.5 Flash historical ref.) | Self-hosted GPU cost / hardware purchase | Training GPU cost + annotation labor; paid license if YOLO commercial |

---

## 4. Recommended Architecture (Cloud vs. Local & Responsibility Split)

### 4.1 Cloud vs. Local Inference Recommendation

- **Recommended Primary Mode:** **Cloud inference** via `GeminiVisionProvider` (through a provider-independent `BaseVisionProvider` interface), paired with **lightweight local deterministic Python preprocessing** (image validation/resizing and video keyframe extraction).
- **Why:** Matches the i7-13620H / 16 GB RAM / no-NVIDIA-GPU development machine, requires zero large model downloads, supports structured JSON output immediately, and keeps the door open to swap in a self-hosted Apache-2.0 VLM (`Qwen2.5-VL-7B`/`32B` or `Qwen3-VL`) or `RT-DETR`/`SAM 2` microservice later without changing business logic.

### 4.2 High-Level Data Flow

```mermaid
flowchart TD
    A["Site Engineer uploads Evidence (photo/video + GPS)"] --> B["Existing Evidence & Location Verification"]
    B --> C["Engineer triggers POST /evidence/{id}/analysis"]
    C --> D["Existing AnalysisJob (pending -> processing)"]
    D --> E["Stage 1: Deterministic Media Preprocessing (Local Python)"]
    E --> F{"Preprocess OK?"}
    F -- "No (corrupt/unreadable)" --> G["AnalysisJob failed (safe error)"]
    F -- "Yes (normalized images / keyframes)" --> H["Stage 2: BaseVisionProvider (Cloud Multimodal VLM)"]
    H --> I{"Valid VisionAnalysisOutput?"}
    I -- "Disabled / Timeout / Bad JSON" --> G
    I -- "Yes" --> J["Stage 3: Deterministic Progress & Coverage Rules"]
    J --> K["Persist AnalysisResult (JSON + confidence)"]
    K --> L{"progress_estimation_defensible?"}
    L -- "Yes" --> M["progress_service.create_ai_progress_record()"]
    L -- "No (partial view / occluded)" --> N["Skip ProgressRecord; retain qualitative AnalysisResult"]
    M --> O["AnalysisJob completed + sync_project_rag_safely()"]
    N --> O
```

### 4.3 Responsibility Split: Vision Model vs. Deterministic Python

| Responsibility | Owner | Rationale |
| --- | --- | --- |
| Media decoding, integrity checks, resizing, EXIF normalization | **Deterministic Python** | Fast, predictable, avoids sending corrupt/oversized files to cloud APIs |
| Video metadata check, FPS/keyframe sampling, blur & duplicate filtering | **Deterministic Python** | Prevents paying tokens for 30 identical/blurry frames per second |
| Scene description, stage naming, component identification, visibility caveats | **Vision Model (`BaseVisionProvider`)** | Requires open-world visual comprehension |
| Component-level observation & bounded range estimate (only when visible) | **Vision Model + Schema Validation** | Vision model proposes grounded observations; Pydantic enforces bounds & types |
| Deciding whether overall activity progress is *defensible* from visible coverage | **Deterministic Python** | Prevents an LLM from extrapolating whole-building `%` from one narrow photo |
| Overall activity progress aggregation & clamping `[0, 100]` | **Deterministic Python** | Auditable math (weighted/averaged only when required components & views exist) |
| Historical camera-angle / comparability gate & GPS metadata checks | **Deterministic Python + Vision Hints** | Avoids false progress deltas across incompatible viewpoints |
| Persistence (`AnalysisJob`, `AnalysisResult`, `ProgressRecord`), permissions, RAG sync | **Deterministic Python** | Enforces project isolation, role rules, and manual vs. AI separation |

---

## 5. Proposed Media-Processing Pipeline (Phase 8.2 Scope)

Because `backend/requirements.txt` currently has no media-processing libraries, Phase 8.2 should evaluate lightweight, CPU-friendly packages (e.g., `Pillow` for images and OpenCV headless or `ffmpeg`/`imageio` for video keyframes):

1. **Photo Preprocessing (`.jpg`, `.jpeg`, `.png`, `.webp`, ≤ 10 MB):**
   - Resolve `Evidence.file_path` via existing `resolve_evidence_file_path()` (never trusting client paths).
   - Verify image integrity (catch truncated/corrupt files before calling any AI API).
   - Apply EXIF orientation normalization, convert to standard RGB, and downscale longest side (e.g., max `1280px`–`1536px`) to preserve structural clarity while bounding token cost and staying far below Gemini's 20 MB inline limit.
   - Compute simple sharpness metric (e.g., Laplacian variance) so severe motion blur is flagged in `visibility_limitations` rather than misclassified as low progress.
2. **Video Preprocessing (`.mp4`, `.mov`, `.webm`, ≤ 50 MB):**
   - Read container metadata (duration, resolution, frame count, FPS).
   - Extract keyframes at a bounded cadence (e.g., 1 frame every 2 seconds, capped at e.g. 8–12 keyframes per short clip) rather than submitting raw high-FPS streams.
   - Filter near-duplicate frames (perceptual hash / pixel histogram delta) and severely blurred/dark frames.
   - Attach deterministic frame identifiers (`frame_001@t=2.0s`, `frame_002@t=6.0s`) so vision observations can cite exact supporting frame references.
   - **Trade-off Note:** Extracting keyframes locally allows inspecting videos using multi-image requests (`< 20 MB` inline) without managing Gemini Files API uploads/TTL cleanup; see Section 9 Decision #2.

---

## 6. Proposed Provider Interfaces & Output Contract (Design Only)

### 6.1 Provider-Independent Interfaces

Mirroring [ai_providers.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/ai_providers.py) and [ai_factory.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/services/ai_factory.py):

```python
# Conceptual contract for Phase 8.2/8.3 — NOT implemented yet

class PreprocessedMediaFrame(BaseModel):
    frame_ref: str          # e.g., "evidence_14_image" or "frame_002@t=4.0s"
    mime_type: str          # e.g., "image/jpeg"
    data_bytes: bytes       # Normalized image payload (never logged or persisted)
    quality_warnings: list[str]

class VisionAnalysisRequest(BaseModel):
    project_name: str
    activity_name: str
    activity_description: str | None
    expected_stage_hint: str | None
    frames: list[PreprocessedMediaFrame]
    prior_observations_summary: list[str] = []  # Optional prior inspection context

class BaseVisionProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def analyze_media(
        self,
        request: VisionAnalysisRequest,
        response_schema: dict[str, Any],
        timeout_seconds: float | None = None,
    ) -> VisionProviderResponse:
        """Analyze preprocessed frames and return a structured VisionAnalysisOutput."""
```

Implementations planned for future phases:
- `DisabledVisionProvider` — returned when API key is missing or vision AI is disabled; fails safely without fabricating progress.
- `MockVisionProvider` — deterministic in-memory outputs for `pytest` without live API calls.
- `GeminiVisionProvider` — async `httpx` multimodal client sending normalized frames + strict JSON schema (reusing existing secret masking and timeout handling).

### 6.2 Proposed Structured Output Contract (Pydantic)

```python
# Conceptual schema for Phase 8.2/8.3 — NOT implemented yet

class ConstructionStage(str, Enum):
    SITE_PREPARATION = "site_preparation"
    EXCAVATION = "excavation"
    FOUNDATION = "foundation"
    SUBSTRUCTURE = "substructure"
    SUPERSTRUCTURE = "superstructure"
    MASONRY_ENCLOSURE = "masonry_enclosure"
    MEP_ROUGH_IN = "mep_rough_in"
    FINISHING = "finishing"
    EXTERNAL_WORKS = "external_works"
    INDETERMINATE = "indeterminate"

class ObservedComponent(BaseModel):
    component_type: str                     # Controlled taxonomy: column, slab, beam, foundation, wall, roof, staircase, plastering, etc.
    location_hint: str | None = None        # e.g., "foreground north bay"
    construction_stage: ConstructionStage
    observed_condition: str                 # Objective visible state, e.g., "rebar cage erected; formwork partial"
    estimated_completion_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    supporting_frame_refs: list[str]        # e.g., ["frame_001@t=2.0s"]
    visibility_limitations: list[str] = Field(default_factory=list)

class HistoricalComparisonResult(BaseModel):
    previous_evidence_id: int
    viewpoint_comparable: bool
    comparison_status: str                  # "progress_observed", "no_visible_change", "inconclusive"
    visible_changes: list[str] = Field(default_factory=list)
    comparability_warnings: list[str] = Field(default_factory=list)

class VisionAnalysisOutput(BaseModel):
    scene_description: str
    construction_stage: ConstructionStage
    components: list[ObservedComponent]
    overall_progress_estimate: float | None = Field(default=None, ge=0.0, le=100.0)
    progress_estimation_defensible: bool
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    supporting_evidence_refs: list[str]
    visibility_limitations: list[str]
    uncertainty_notes: list[str]
    missing_information: list[str]
    historical_comparison: HistoricalComparisonResult | None = None
```

### 6.3 Guardrails on Overall Progress & AI vs. Manual Separation

- **No Forced Percentage:** If `progress_estimation_defensible` is `False` (e.g., heavy occlusion, extreme blur, narrow closeup, or missing critical components), deterministic Python MUST enforce `overall_progress_estimate = None` and MUST NOT insert a `ProgressRecord`.
- **Separation Preserved:** Validated numeric estimates produce `ProgressRecord(source="ai_estimate", evidence_id=..., analysis_job_id=..., confidence_score=...)` via `progress_service.create_ai_progress_record()`, completely separate from `ProgressRecord(source="manual_confirmation", recorded_by_id=...)`.
- **Existing RAG & Delay Integration:** `AnalysisResult` and `ProgressRecord` remain grounded inputs for deterministic `DelayAssessment` and `DelayExplanation`, never inventing visual claims for evidence that only has failed/skipped analysis.

---

## 7. Historical Comparison & Data / Accuracy Considerations

### 7.1 Historical Comparison Safeguards

When prior `Evidence` and `AnalysisResult` records exist for the same `(project_id, activity_id)`:
- Fetch the most recent completed prior evidence metadata + keyframes (bounded to avoid token bloat, e.g., 1–2 prior reference images).
- **Mandatory comparability check:** If GPS status/distance changed drastically, capture lighting/night conditions obscure components, or the camera viewpoint shows an unrelated wall/bay, set `viewpoint_comparable = False` and `comparison_status = "inconclusive"`. Never emit synthetic progress increases from unmatched angles.

### 7.2 Training, Evaluation Data & Class Taxonomy

1. **Public Dataset Limitations:** Benchmark datasets like **ACID**, **MOCS**, and **SODA** cover construction equipment, workers, and safety PPE rather than structural component completion states. SiteSightAI should define a bounded, documented component taxonomy aligned with building activities (`excavation`, `foundation`, `column`, `beam`, `slab`, `masonry_wall`, `roofing`, `plastering_finishing`, `mep_conduit_piping`) and stage checklists (`not_started`, `formwork_rebar`, `in_progress`, `cured_complete`).
2. **Evaluation Set Collection:** Curate a small, real-world validation dataset from public creative-commons construction progress timelapses and student/partner site walk-through photos spanning multiple stages (excavation → framing → slab → finishes), annotated with expert/manager reference progress labels and visibility tags (full view vs. occluded closeup).
3. **Ground-Truth Validation:** Benchmark outputs against manager-confirmed `ProgressRecord(source="manual_confirmation")` ratings (measuring mean absolute error where defensible, abstention accuracy on ambiguous photos, and stage classification agreement) rather than assuming a target accuracy percentage in advance.

### 7.3 Physical & Photographic Factors Limiting Accuracy

- **Single-Photo Insufficiency:** One exterior facade shot cannot show interior slabs, plumbing/electrical rough-ins, concealed curing quality, or rear elevations — so it can never establish whole-building completion.
- **Occlusion & Clutter:** Scaffolding, safety netting, tarps, formwork props, and stacked materials block structural surfaces.
- **Camera Angle & Scale Ambiguity:** Oblique or zoomed views distort proportions and omit unstarted bays of the same activity.
- **Lighting, Weather & Dust:** Backlighting, shadows, rain, dust, and night lamps degrade texture recognition (e.g., raw concrete vs. plastered wall).
- **Inconsistent Inspection Coverage:** Unstandardized walk-through paths make before/after comparisons noisy unless checked explicitly for comparability.

---

## 8. Risks, Limitations & Staged Implementation Roadmap

### 8.1 Key Risks

1. **Overconfident Percentage Hallucination:** Mitigated by requiring component-level observations, deterministic aggregation rules, and explicit `progress_estimation_defensible = False` abstention.
2. **Free-Tier Data Privacy Exposure:** Sending private site photos over a free-tier API permits provider model-improvement reuse (addressed via user approval decision below).
3. **API Rate Limits & Timeouts on Videos:** Submitting long videos hits token/rate caps; mitigated by local keyframe sampling and bounding frame counts.
4. **License Contamination (AGPL-3.0):** Avoid Ultralytics YOLO dependencies unless explicitly approved for open-source or paid Enterprise compliance.

### 8.2 Proposed Staged Roadmap (Phase 8.2 Onward)

- **Phase 8.2 — Media Preprocessing Foundation:** Install approved lightweight image/video preprocessing libraries (`Pillow` + keyframe extractor), implement image normalization and video keyframe/quality filtering, unit test with synthetic media.
- **Phase 8.3 — Vision Provider Interface, Output Contract & Persistence Wiring:** Implement `BaseVisionProvider`, `GeminiVisionProvider`, `MockVisionProvider`, `DisabledVisionProvider`, Pydantic `VisionAnalysisOutput`, deterministic coverage/progress rules, and approved `AnalysisResult` linkage (plus Alembic migration if approved).
- **Phase 8.4 — AnalysisJob Integration & `ProgressRecord` Pipeline:** Wire `process_analysis_job()` (and trigger/endpoint flow) to run preprocessing → vision → `AnalysisResult` → conditional `ProgressRecord(source="ai_estimate")` → RAG sync, keeping manual confirmation separate.
- **Phase 8.5 — Historical Comparison & Ground-Truth Evaluation Suite:** Add bounded comparison against prior `Evidence`, comparability guards, and a repeatable evaluation script measuring agreement against labeled reference photos.

---

## 9. Decisions Requiring User Approval

Before beginning **Phase 8.2**, please review and approve the following architectural decisions:

1. **Cloud Model Alias & Privacy Tier:**
   - *Option A (Free prototyping):* Keep Google AI Studio free tier (`gemini-flash-latest` or configured model) for academic testing, accepting rate limits and Google's free-tier data-improvement terms (using non-sensitive sample photos only).
   - *Option B (Paid Pay-As-You-Go billing):* Link a billing-enabled Gemini API / Vertex AI project so uploaded site photos are excluded from model training.
   - *Model string check:* `.env.example` currently specifies `gemini-2.5-flash`, which `ai.google.dev` is transitioning toward newer Flash releases; confirm whether to move default `VISION_MODEL` to `gemini-flash-latest` or an explicit newer Flash version.

2. **Video Analysis Transport Strategy:**
   - *Option A (Recommended for MVP):* Extract 6–12 quality-filtered keyframes locally in Python and submit them as a single multi-image inline request (`< 20 MB`). Lower token cost, predictable payload sizes, no remote file cleanup required.
   - *Option B (Files API):* Upload the whole video via Gemini Files API (~100–300 tokens/sec) and clean up remote file handles afterward. Better temporal continuity, higher token usage and lifecycle complexity.

3. **Media Preprocessing Dependencies (Phase 8.2):**
   - Approve adding `Pillow` (image validation/resizing, BSD/HPND permissive license) and either `opencv-python-headless` (Apache 2.0) or `imageio[ffmpeg]` / `av` for extracting video keyframes locally.

4. **`AnalysisResult` Schema Linkage:**
   - *Option A:* Add nullable `evidence_id` and `analysis_job_id` foreign keys to [analysis_result.py](file:///d:/Kushagra/Minor%20Project/Site_Sight_Ai/backend/app/models/analysis_result.py) via a clean Alembic migration in Phase 8.3 (strong relational integrity and easy API querying per job/evidence).
   - *Option B:* Keep `AnalysisResult` schema untouched and store `evidence_id` / `analysis_job_id` inside `AnalysisResult.result` JSON.

5. **`ProgressRecord` Creation Policy:**
   - *Option A (Recommended):* Automatically create `ProgressRecord(source="ai_estimate")` **only** when deterministic Python verifies `progress_estimation_defensible == True` and `confidence_score >= threshold` (e.g., `0.65`), leaving `manual_confirmation` separate and authoritative if a manager overrides it.
   - *Option B:* Always save only `AnalysisResult` and require an explicit manager action before writing any `ProgressRecord`.
