from dataclasses import dataclass, field
import io
import math
from pathlib import Path
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.models.evidence import Evidence
from app.services.evidence_service import resolve_evidence_file_path

SUPPORTED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}

DEFAULT_MAX_IMAGE_DIMENSION = 1280
DEFAULT_JPEG_QUALITY = 88
DEFAULT_MAX_VIDEO_FRAMES = 8
DEFAULT_MAX_CANDIDATE_FRAMES = 24
DEFAULT_FRAME_INTERVAL_SECONDS = 2.0
DEFAULT_BLUR_THRESHOLD = 40.0
DEFAULT_DUPLICATE_MAD_THRESHOLD = 4.0


class MediaPreprocessingError(Exception):
    """Base error raised when uploaded evidence media cannot be preprocessed."""


class InvalidMediaError(MediaPreprocessingError):
    """Raised when an image or video is corrupt, unreadable, or unsupported."""


class NoUsableFramesError(MediaPreprocessingError):
    """Raised when video frame extraction/filtering leaves zero usable frames."""

    def __init__(
        self,
        message: str,
        *,
        sampled_count: int = 0,
        blurry_filtered_count: int = 0,
        duplicate_filtered_count: int = 0,
    ) -> None:
        super().__init__(message)
        self.sampled_count = sampled_count
        self.blurry_filtered_count = blurry_filtered_count
        self.duplicate_filtered_count = duplicate_filtered_count


@dataclass(frozen=True)
class PreprocessedFrame:
    """Normalized JPEG frame payload and metadata ready for downstream vision models."""

    frame_ref: str
    mime_type: str
    data_bytes: bytes
    width: int
    height: int
    timestamp_seconds: float | None = None
    sharpness_score: float = 0.0
    quality_warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ImagePreprocessingResult:
    """Result of preprocessing a single construction photo."""

    frame: PreprocessedFrame
    original_width: int
    original_height: int
    original_format: str
    was_resized: bool
    exif_orientation_applied: bool


@dataclass(frozen=True)
class VideoMetadata:
    """Technical metadata inspected from a construction video container."""

    width: int
    height: int
    fps: float
    frame_count: int
    duration_seconds: float


@dataclass(frozen=True)
class FrameFilterResult:
    """Outcome of deterministic blur and duplicate filtering over candidate frames."""

    kept_frames: list[PreprocessedFrame]
    sampled_count: int
    blurry_filtered_count: int
    duplicate_filtered_count: int
    rejection_reason: str | None = None


@dataclass(frozen=True)
class VideoPreprocessingResult:
    """Result of inspecting and extracting usable keyframes from a construction video."""

    metadata: VideoMetadata
    frames: list[PreprocessedFrame]
    sampled_count: int
    blurry_filtered_count: int
    duplicate_filtered_count: int


def _compute_sharpness_from_bgr(bgr_frame: np.ndarray) -> float:
    """Estimate frame sharpness via Laplacian variance (higher means sharper edges)."""
    gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
    return round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 3)


def _compute_thumbnail_from_bgr(bgr_frame: np.ndarray) -> np.ndarray:
    """Create a tiny grayscale thumbnail for deterministic near-duplicate comparison."""
    gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA)


def _compute_mean_abs_diff(thumb_a: np.ndarray, thumb_b: np.ndarray) -> float:
    """Return mean absolute intensity difference (0..255) between two thumbnails."""
    diff = np.abs(thumb_a.astype(np.float32) - thumb_b.astype(np.float32))
    return float(np.mean(diff))


def _normalize_pil_to_rgb(image: Image.Image) -> Image.Image:
    """Convert any Pillow image mode into clean RGB (compositing alpha onto white)."""
    if image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    ):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        rgba.close()
        return background

    if image.mode != "RGB":
        return image.convert("RGB")
    return image.copy()


def _encode_rgb_pil_to_jpeg(image: Image.Image, quality: int = DEFAULT_JPEG_QUALITY) -> bytes:
    """Encode a normalized RGB Pillow image into JPEG bytes in memory."""
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()


def _resize_bgr_if_needed(bgr_frame: np.ndarray, max_dimension: int) -> np.ndarray:
    """Downscale an OpenCV BGR frame while preserving aspect ratio."""
    height, width = bgr_frame.shape[:2]
    longest = max(width, height)
    if longest <= max_dimension:
        return bgr_frame
    scale = max_dimension / float(longest)
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    return cv2.resize(bgr_frame, (new_width, new_height), interpolation=cv2.INTER_AREA)


def preprocess_image(
    image_path: Path | str,
    *,
    frame_ref: str = "image",
    max_dimension: int = DEFAULT_MAX_IMAGE_DIMENSION,
    jpeg_quality: int = DEFAULT_JPEG_QUALITY,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD,
) -> ImagePreprocessingResult:
    """Validate, EXIF-orient, RGB-normalize, and safely downscale a construction photo."""
    if max_dimension <= 0:
        raise ValueError("max_dimension must be positive.")

    path = Path(image_path)
    if not path.is_file() or path.stat().st_size == 0:
        raise InvalidMediaError("Image file does not exist or is empty.")

    try:
        with Image.open(path) as probe_img:
            image_format = (probe_img.format or "").upper()
            if image_format not in SUPPORTED_IMAGE_FORMATS:
                raise InvalidMediaError(
                    f"Unsupported image format '{image_format or 'unknown'}'. "
                    "Allowed formats: JPEG, PNG, WEBP."
                )
            probe_img.verify()

        with Image.open(path) as raw_img:
            raw_img.load()
            original_width, original_height = raw_img.size
            if original_width <= 0 or original_height <= 0:
                raise InvalidMediaError("Image has invalid zero dimensions.")

            exif = raw_img.getexif()
            orientation = exif.get(274, 1) if exif else 1
            exif_orientation_applied = orientation != 1

            transposed = ImageOps.exif_transpose(raw_img)
            try:
                rgb_image = _normalize_pil_to_rgb(transposed)
            finally:
                if transposed is not raw_img:
                    transposed.close()
    except InvalidMediaError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise InvalidMediaError("Corrupt or unreadable image file.") from exc

    try:
        was_resized = max(rgb_image.size) > max_dimension
        if was_resized:
            rgb_image.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

        width, height = rgb_image.size
        bgr_array = cv2.cvtColor(np.asarray(rgb_image), cv2.COLOR_RGB2BGR)
        sharpness = _compute_sharpness_from_bgr(bgr_array)
        warnings: list[str] = []
        if sharpness < blur_threshold:
            warnings.append(
                f"Image appears severely blurred (sharpness={sharpness:.2f} < {blur_threshold:.2f})."
            )

        jpeg_bytes = _encode_rgb_pil_to_jpeg(rgb_image, quality=jpeg_quality)
    finally:
        rgb_image.close()

    return ImagePreprocessingResult(
        frame=PreprocessedFrame(
            frame_ref=frame_ref,
            mime_type="image/jpeg",
            data_bytes=jpeg_bytes,
            width=width,
            height=height,
            timestamp_seconds=None,
            sharpness_score=sharpness,
            quality_warnings=warnings,
        ),
        original_width=original_width,
        original_height=original_height,
        original_format=image_format,
        was_resized=was_resized,
        exif_orientation_applied=exif_orientation_applied,
    )


def inspect_video_metadata(video_path: Path | str) -> VideoMetadata:
    """Inspect duration, dimensions, and FPS of a video file and release resources cleanly."""
    path = Path(video_path)
    if not path.is_file() or path.stat().st_size == 0:
        raise InvalidMediaError("Video file does not exist or is empty.")

    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise InvalidMediaError("Corrupt or unsupported video file.")

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS))
        frame_count = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))

        if width <= 0 or height <= 0:
            raise InvalidMediaError("Video stream has invalid frame dimensions.")

        fps = raw_fps if (math.isfinite(raw_fps) and raw_fps > 0) else 0.0
        duration_seconds = round(frame_count / fps, 3) if (fps > 0 and frame_count > 0) else 0.0

        return VideoMetadata(
            width=width,
            height=height,
            fps=round(fps, 3),
            frame_count=frame_count,
            duration_seconds=duration_seconds,
        )
    finally:
        cap.release()


def filter_video_frames(
    candidate_frames: list[tuple[np.ndarray, float]],
    *,
    max_dimension: int = DEFAULT_MAX_IMAGE_DIMENSION,
    jpeg_quality: int = DEFAULT_JPEG_QUALITY,
    max_frames: int = DEFAULT_MAX_VIDEO_FRAMES,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD,
    duplicate_threshold: float = DEFAULT_DUPLICATE_MAD_THRESHOLD,
) -> FrameFilterResult:
    """Filter blurry and near-duplicate BGR video frames deterministically."""
    kept_frames: list[PreprocessedFrame] = []
    prev_kept_thumb: np.ndarray | None = None
    blurry_filtered = 0
    duplicate_filtered = 0

    for bgr_frame, timestamp_seconds in candidate_frames:
        if len(kept_frames) >= max_frames:
            break

        sharpness = _compute_sharpness_from_bgr(bgr_frame)
        if sharpness < blur_threshold:
            blurry_filtered += 1
            continue

        thumb = _compute_thumbnail_from_bgr(bgr_frame)
        if prev_kept_thumb is not None:
            mad = _compute_mean_abs_diff(thumb, prev_kept_thumb)
            if mad < duplicate_threshold:
                duplicate_filtered += 1
                continue

        resized_bgr = _resize_bgr_if_needed(bgr_frame, max_dimension=max_dimension)
        rgb_array = cv2.cvtColor(resized_bgr, cv2.COLOR_BGR2RGB)
        height, width = rgb_array.shape[:2]

        pil_img = Image.fromarray(rgb_array)
        try:
            jpeg_bytes = _encode_rgb_pil_to_jpeg(pil_img, quality=jpeg_quality)
        finally:
            pil_img.close()

        frame_num = len(kept_frames) + 1
        kept_frames.append(
            PreprocessedFrame(
                frame_ref=f"frame_{frame_num:03d}@t={timestamp_seconds:.2f}s",
                mime_type="image/jpeg",
                data_bytes=jpeg_bytes,
                width=width,
                height=height,
                timestamp_seconds=timestamp_seconds,
                sharpness_score=sharpness,
                quality_warnings=[],
            )
        )
        prev_kept_thumb = thumb

    sampled_count = len(candidate_frames)
    rejection_reason = None
    if not kept_frames:
        rejection_reason = (
            f"No usable video frames remained from {sampled_count} sampled frame(s) "
            f"({blurry_filtered} blurry, {duplicate_filtered} duplicate)."
        )

    return FrameFilterResult(
        kept_frames=kept_frames,
        sampled_count=sampled_count,
        blurry_filtered_count=blurry_filtered,
        duplicate_filtered_count=duplicate_filtered,
        rejection_reason=rejection_reason,
    )


def preprocess_video(
    video_path: Path | str,
    *,
    frame_interval_seconds: float = DEFAULT_FRAME_INTERVAL_SECONDS,
    max_frames: int = DEFAULT_MAX_VIDEO_FRAMES,
    max_candidate_frames: int = DEFAULT_MAX_CANDIDATE_FRAMES,
    max_dimension: int = DEFAULT_MAX_IMAGE_DIMENSION,
    jpeg_quality: int = DEFAULT_JPEG_QUALITY,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD,
    duplicate_threshold: float = DEFAULT_DUPLICATE_MAD_THRESHOLD,
) -> VideoPreprocessingResult:
    """Stream-sample keyframes from a video, filter blurry/duplicate frames, and enforce limits."""
    if frame_interval_seconds <= 0:
        raise ValueError("frame_interval_seconds must be positive.")
    if max_frames <= 0 or max_candidate_frames <= 0:
        raise ValueError("max_frames and max_candidate_frames must be positive.")

    metadata = inspect_video_metadata(video_path)
    effective_interval = frame_interval_seconds
    if metadata.duration_seconds > 0:
        min_span_interval = metadata.duration_seconds / float(max_candidate_frames)
        effective_interval = max(frame_interval_seconds, min_span_interval)

    candidate_frames: list[tuple[np.ndarray, float]] = []
    cap = cv2.VideoCapture(str(video_path))
    try:
        if not cap.isOpened():
            raise InvalidMediaError("Corrupt or unsupported video file.")

        frame_index = 0
        next_target_time = 0.0
        decoded_any_frame = False

        while len(candidate_frames) < max_candidate_frames:
            grabbed = cap.grab()
            if not grabbed:
                break

            if metadata.fps > 0:
                current_time = round(frame_index / metadata.fps, 3)
            else:
                pos_msec = float(cap.get(cv2.CAP_PROP_POS_MSEC))
                current_time = round(max(0.0, pos_msec / 1000.0), 3)

            if current_time + 1e-6 >= next_target_time:
                ok, frame_bgr = cap.retrieve()
                if ok and frame_bgr is not None and frame_bgr.size > 0:
                    decoded_any_frame = True
                    candidate_frames.append((frame_bgr, current_time))
                    next_target_time = current_time + effective_interval

            frame_index += 1

        if not decoded_any_frame:
            raise InvalidMediaError("Video file contains no readable frames.")
    finally:
        cap.release()

    filter_result = filter_video_frames(
        candidate_frames,
        max_dimension=max_dimension,
        jpeg_quality=jpeg_quality,
        max_frames=max_frames,
        blur_threshold=blur_threshold,
        duplicate_threshold=duplicate_threshold,
    )
    if not filter_result.kept_frames:
        raise NoUsableFramesError(
            filter_result.rejection_reason or "No usable frames remained after filtering.",
            sampled_count=filter_result.sampled_count,
            blurry_filtered_count=filter_result.blurry_filtered_count,
            duplicate_filtered_count=filter_result.duplicate_filtered_count,
        )

    return VideoPreprocessingResult(
        metadata=metadata,
        frames=filter_result.kept_frames,
        sampled_count=filter_result.sampled_count,
        blurry_filtered_count=filter_result.blurry_filtered_count,
        duplicate_filtered_count=filter_result.duplicate_filtered_count,
    )


def preprocess_media_bytes(
    data: bytes,
    *,
    media_type: str,
    extension: str,
    max_dimension: int = DEFAULT_MAX_IMAGE_DIMENSION,
) -> ImagePreprocessingResult | VideoPreprocessingResult:
    """Preprocess raw image/video bytes via a temporary file that is always cleaned up."""
    if not data:
        raise InvalidMediaError("Media payload cannot be empty.")

    safe_ext = extension if extension.startswith(".") else f".{extension}"
    with tempfile.NamedTemporaryFile(suffix=safe_ext, delete=False) as temp_file:
        temp_path = Path(temp_file.name)
        temp_file.write(data)

    try:
        if media_type == "photo":
            return preprocess_image(temp_path, max_dimension=max_dimension)
        if media_type == "video":
            return preprocess_video(temp_path, max_dimension=max_dimension)
        raise InvalidMediaError(f"Unsupported media_type '{media_type}'.")
    finally:
        temp_path.unlink(missing_ok=True)


def preprocess_evidence_media(
    evidence: Evidence,
    *,
    max_dimension: int = DEFAULT_MAX_IMAGE_DIMENSION,
) -> ImagePreprocessingResult | VideoPreprocessingResult:
    """Resolve stored Evidence safely without altering the original file and preprocess it."""
    file_path = resolve_evidence_file_path(evidence.file_path)
    if evidence.media_type == "photo":
        return preprocess_image(
            file_path,
            frame_ref=f"evidence_{evidence.id}_image",
            max_dimension=max_dimension,
        )
    if evidence.media_type == "video":
        return preprocess_video(
            file_path,
            max_dimension=max_dimension,
        )
    raise InvalidMediaError(f"Unsupported evidence media type '{evidence.media_type}'.")
