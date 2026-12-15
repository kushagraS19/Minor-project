import hashlib
import io
from pathlib import Path
import tempfile

import cv2
import numpy as np
from PIL import Image
import pytest

from app.services import media_preprocessing_service
from app.services.media_preprocessing_service import (
    InvalidMediaError,
    NoUsableFramesError,
    filter_video_frames,
    inspect_video_metadata,
    preprocess_image,
    preprocess_media_bytes,
    preprocess_video,
)


def _make_sharp_bgr(width: int = 320, height: int = 240, seed_shift: int = 0) -> np.ndarray:
    """Create a deterministic high-contrast geometric pattern with sharp edges."""
    img = np.full((height, width, 3), 235, dtype=np.uint8)
    step = 24
    for y in range(0, height, step):
        for x in range(0, width, step):
            if ((x // step) + (y // step)) % 2 == 0:
                img[y : y + step, x : x + step] = (30, 60, 120)
    # Vary a bold moving bar so consecutive scenes are visually distinct
    bar_x = (seed_shift * 55) % max(40, width - 40)
    cv2.rectangle(img, (bar_x, 20), (bar_x + 38, height - 20), (0, 180, 255), -1)
    cv2.line(img, (0, (seed_shift * 30) % height), (width, height - 1), (255, 255, 255), 3)
    return img


def _make_blurry_bgr(width: int = 320, height: int = 240) -> np.ndarray:
    """Create a heavily blurred frame whose Laplacian variance falls well below threshold."""
    sharp = _make_sharp_bgr(width=width, height=height, seed_shift=1)
    return cv2.GaussianBlur(sharp, (51, 51), 20.0)


def _write_test_mp4(path: Path, frames_bgr: list[np.ndarray], fps: float = 10.0) -> None:
    height, width = frames_bgr[0].shape[:2]
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height),
    )
    assert writer.isOpened()
    try:
        for frame in frames_bgr:
            writer.write(frame)
    finally:
        writer.release()


def test_valid_image_preprocessing_rgb_and_preserves_original(tmp_path: Path):
    """Verify RGBA PNG normalization to RGB, JPEG bytes output, and original file preservation."""
    src_path = tmp_path / "rgba_photo.png"
    rgba = Image.new("RGBA", (400, 300), (20, 90, 180, 128))
    # Add sharp white cross so sharpness score is clearly measurable
    for i in range(50, 350):
        rgba.putpixel((i, 150), (255, 255, 255, 255))
    rgba.save(src_path, format="PNG")
    original_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()

    result = preprocess_image(src_path, frame_ref="test_png")

    assert result.original_format == "PNG"
    assert result.original_width == 400
    assert result.original_height == 300
    assert result.was_resized is False
    assert result.exif_orientation_applied is False
    assert result.frame.frame_ref == "test_png"
    assert result.frame.mime_type == "image/jpeg"
    assert result.frame.width == 400
    assert result.frame.height == 300
    assert hashlib.sha256(src_path.read_bytes()).hexdigest() == original_sha

    with Image.open(io.BytesIO(result.frame.data_bytes)) as out_img:
        assert out_img.format == "JPEG"
        assert out_img.mode == "RGB"
        assert out_img.size == (400, 300)


def test_exif_orientation_and_image_resizing(tmp_path: Path):
    """Verify EXIF orientation normalization and proportional downscaling."""
    # Create a 200x400 image whose top half is red and bottom half is blue,
    # then rotate 90 deg CCW (into 400x200) and tag EXIF Orientation=6 (90 deg CW needed)
    upright = Image.new("RGB", (200, 400), (0, 0, 255))
    for y in range(200):
        for x in range(200):
            upright.putpixel((x, y), (220, 20, 20))
    rotated = upright.rotate(90, expand=True)
    exif = Image.Exif()
    exif[274] = 6  # EXIF Orientation = Rotate 90 CW

    exif_path = tmp_path / "exif_rotated.jpg"
    rotated.save(exif_path, format="JPEG", exif=exif, quality=95)

    exif_res = preprocess_image(exif_path, max_dimension=1280)
    assert exif_res.exif_orientation_applied is True
    assert exif_res.frame.width == 200
    assert exif_res.frame.height == 400
    with Image.open(io.BytesIO(exif_res.frame.data_bytes)) as normalized:
        top_pixel = normalized.getpixel((100, 20))
        bottom_pixel = normalized.getpixel((100, 380))
        assert top_pixel[0] > 150 and top_pixel[2] < 80  # Red top restored
        assert bottom_pixel[2] > 150 and bottom_pixel[0] < 80  # Blue bottom restored

    # Oversized 2400x1200 image should downscale to 1200x600 with max_dimension=1200
    large_path = tmp_path / "oversized.jpg"
    large_rgb = Image.fromarray(cv2.cvtColor(_make_sharp_bgr(2400, 1200), cv2.COLOR_BGR2RGB))
    large_rgb.save(large_path, format="JPEG", quality=92)

    resized = preprocess_image(large_path, max_dimension=1200)
    assert resized.was_resized is True
    assert resized.original_width == 2400
    assert resized.original_height == 1200
    assert resized.frame.width == 1200
    assert resized.frame.height == 600


def test_corrupt_and_unsupported_images_rejected(tmp_path: Path):
    """Verify corrupt, empty, and unsupported image formats raise InvalidMediaError."""
    empty_path = tmp_path / "empty.jpg"
    empty_path.write_bytes(b"")
    with pytest.raises(InvalidMediaError):
        preprocess_image(empty_path)

    corrupt_path = tmp_path / "corrupt.jpg"
    corrupt_path.write_bytes(b"\xff\xd8\xff\xe0not-a-valid-jpeg-stream")
    with pytest.raises(InvalidMediaError):
        preprocess_image(corrupt_path)

    gif_path = tmp_path / "disguised.jpg"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(gif_path, format="GIF")
    with pytest.raises(InvalidMediaError, match="Unsupported image format"):
        preprocess_image(gif_path)

    missing_path = tmp_path / "does_not_exist.jpg"
    with pytest.raises(InvalidMediaError):
        preprocess_image(missing_path)


def test_video_metadata_extraction_timestamps_and_filtering(tmp_path: Path):
    """Verify video metadata inspection, deterministic interval sampling, resize, and filters."""
    video_path = tmp_path / "site_walkthrough.mp4"
    # 30 frames at 10 fps = 3.0 seconds:
    # 0.0-0.9s: Scene 0 (sharp)
    # 1.0-1.9s: Scene 0 repeated (duplicate!)
    # 2.0-2.9s: Blurry frame
    # Plus let's make 4.0s total (40 frames) so 3.0-3.9s is distinct sharp Scene 2
    frames: list[np.ndarray] = []
    frames.extend([_make_sharp_bgr(640, 480, seed_shift=0) for _ in range(10)])
    frames.extend([_make_sharp_bgr(640, 480, seed_shift=0) for _ in range(10)])
    frames.extend([_make_blurry_bgr(640, 480) for _ in range(10)])
    frames.extend([_make_sharp_bgr(640, 480, seed_shift=3) for _ in range(10)])
    _write_test_mp4(video_path, frames, fps=10.0)
    original_sha = hashlib.sha256(video_path.read_bytes()).hexdigest()

    meta = inspect_video_metadata(video_path)
    assert meta.width == 640
    assert meta.height == 480
    assert meta.fps == 10.0
    assert meta.frame_count == 40
    assert meta.duration_seconds == 4.0

    result = preprocess_video(
        video_path,
        frame_interval_seconds=1.0,
        max_frames=8,
        max_dimension=320,
    )
    assert result.sampled_count == 4
    assert result.duplicate_filtered_count == 1
    assert result.blurry_filtered_count == 1
    assert len(result.frames) == 2

    assert result.frames[0].timestamp_seconds == 0.0
    assert result.frames[0].frame_ref == "frame_001@t=0.00s"
    assert result.frames[0].width == 320
    assert result.frames[0].height == 240

    assert result.frames[1].timestamp_seconds == 3.0
    assert result.frames[1].frame_ref == "frame_002@t=3.00s"
    assert result.frames[1].width == 320
    assert result.frames[1].height == 240

    # Original video file stays completely untouched
    assert hashlib.sha256(video_path.read_bytes()).hexdigest() == original_sha


def test_corrupt_video_empty_usable_frames_and_resource_cleanup(tmp_path: Path, monkeypatch):
    """Verify corrupt videos, all-blurry NoUsableFramesError, VideoCapture.release(), and temp cleanup."""
    corrupt_vid = tmp_path / "corrupt.mp4"
    corrupt_vid.write_bytes(b"corrupt-mp4-header-bytes")
    with pytest.raises(InvalidMediaError):
        inspect_video_metadata(corrupt_vid)
    with pytest.raises(InvalidMediaError):
        preprocess_video(corrupt_vid)

    # All-blurry video -> NoUsableFramesError with clear breakdown
    blurry_vid = tmp_path / "all_blurry.mp4"
    _write_test_mp4(blurry_vid, [_make_blurry_bgr() for _ in range(20)], fps=10.0)
    with pytest.raises(NoUsableFramesError) as exc_info:
        preprocess_video(blurry_vid, frame_interval_seconds=1.0)
    assert exc_info.value.sampled_count == 2
    assert exc_info.value.blurry_filtered_count == 2
    assert "No usable video frames remained" in str(exc_info.value)

    # Direct filter_video_frames check returns empty list + explicit explanation
    filter_empty = filter_video_frames([(_make_blurry_bgr(), 0.0), (_make_blurry_bgr(), 1.0)])
    assert filter_empty.kept_frames == []
    assert filter_empty.blurry_filtered_count == 2
    assert filter_empty.rejection_reason is not None

    # Verify cv2.VideoCapture.release() is called even when retrieve() raises mid-stream
    release_calls: list[bool] = []
    real_video_capture = cv2.VideoCapture

    class TrackingVideoCapture:
        def __init__(self, *args, **kwargs):
            self._cap = real_video_capture(*args, **kwargs)
            self._fail_retrieve = True

        def isOpened(self):
            return self._cap.isOpened()

        def get(self, prop_id):
            return self._cap.get(prop_id)

        def grab(self):
            return self._cap.grab()

        def retrieve(self):
            if self._fail_retrieve:
                raise RuntimeError("Simulated decoder crash")
            return self._cap.retrieve()

        def release(self):
            release_calls.append(True)
            return self._cap.release()

    monkeypatch.setattr(media_preprocessing_service.cv2, "VideoCapture", TrackingVideoCapture)
    with pytest.raises(RuntimeError, match="Simulated decoder crash"):
        preprocess_video(blurry_vid, frame_interval_seconds=1.0)
    # 1 release from inspect_video_metadata + 1 release from preprocess_video finally block
    assert len(release_calls) == 2

    # Undo monkeypatch before testing preprocess_media_bytes temp cleanup
    monkeypatch.undo()

    temp_dir = Path(tempfile.gettempdir())
    before_tmp = {p.name for p in temp_dir.iterdir() if p.suffix in (".jpg", ".mp4")}

    valid_jpeg_buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(_make_sharp_bgr(), cv2.COLOR_BGR2RGB)).save(
        valid_jpeg_buf, format="JPEG"
    )
    byte_res = preprocess_media_bytes(valid_jpeg_buf.getvalue(), media_type="photo", extension=".jpg")
    assert byte_res.frame.width == 320

    with pytest.raises(InvalidMediaError):
        preprocess_media_bytes(b"corrupt-bytes", media_type="photo", extension=".jpg")

    after_tmp = {p.name for p in temp_dir.iterdir() if p.suffix in (".jpg", ".mp4")}
    assert after_tmp == before_tmp
