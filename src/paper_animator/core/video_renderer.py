import bisect
import logging
import os
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from moviepy import AudioClip, AudioFileClip, VideoClip, concatenate_audioclips
from PIL import Image

logger = logging.getLogger(__name__)

VALID_TRANSITIONS = ("cut", "crossfade", "ken-burns")
VALID_OUTPUT_FORMATS = ("mp4", "webm", "gif")

_TRANSITION_ALIASES = {
    "cut": "cut",
    "none": "cut",
    "hard": "cut",
    "crossfade": "crossfade",
    "fade": "crossfade",
    "dissolve": "crossfade",
    "ken-burns": "ken-burns",
    "ken_burns": "ken-burns",
    "kenburns": "ken-burns",
    "zoom": "ken-burns",
}


def normalize_transition(value: str) -> str:
    """Normalize transition name to 'cut', 'crossfade', or 'ken-burns'."""
    key = value.strip().lower()
    if key in _TRANSITION_ALIASES:
        return _TRANSITION_ALIASES[key]
    raise ValueError(
        f"Invalid transition '{value}'. Choose from: cut, crossfade, ken-burns."
    )


def normalize_output_format(value: Optional[str], output_path: str) -> str:
    """Resolve output format ('mp4', 'webm', or 'gif') from explicit flag or file extension."""
    if value is not None and value.strip():
        fmt = value.strip().lower().lstrip(".")
        if fmt not in VALID_OUTPUT_FORMATS:
            raise ValueError(
                f"Invalid output format '{value}'. Choose from: mp4, webm, gif."
            )
        return fmt

    ext = os.path.splitext(output_path)[1].lower().lstrip(".")
    if ext in VALID_OUTPUT_FORMATS:
        return ext
    return "mp4"


def _apply_ken_burns(img: Image.Image, progress: float, max_zoom: float = 1.06) -> np.ndarray:
    """Subtly zoom into the center of *img* as *progress* moves from 0.0 to 1.0."""
    p = max(0.0, min(1.0, progress))
    scale = 1.0 + (max_zoom - 1.0) * p
    if scale <= 1.0005:
        return np.asarray(img)

    w, h = img.size
    crop_w = w / scale
    crop_h = h / scale
    x0 = (w - crop_w) / 2.0
    y0 = (h - crop_h) / 2.0
    cropped = img.crop((x0, y0, x0 + crop_w, y0 + crop_h))
    zoomed = cropped.resize((w, h), Image.Resampling.BILINEAR)
    return np.asarray(zoomed)


class _LazyFrameWindow:
    """Memory-efficient accessor that keeps at most 2 RGB NumPy arrays materialized at once."""

    def __init__(self, frames: Sequence[Image.Image]):
        self._frames = frames
        self._np_cache: Dict[int, np.ndarray] = {}

    def get_pil(self, idx: int) -> Image.Image:
        return self._frames[idx]

    def get_array(self, idx: int) -> np.ndarray:
        arr = self._np_cache.get(idx)
        if arr is not None:
            return arr
        if len(self._np_cache) >= 2:
            oldest = next(iter(self._np_cache))
            del self._np_cache[oldest]
        img = self._frames[idx]
        if img.mode != "RGB":
            img = img.convert("RGB")
        arr = np.asarray(img)
        self._np_cache[idx] = arr
        return arr


class VideoRenderer:
    """Renders processed PIL frames and optional per-frame audio into MP4, WebM, or GIF."""

    def save_video(
        self,
        frames: Iterable[Image.Image],
        output_path: str,
        audio_path: Optional[str] = None,
        wps: float = 1.5,
        fps: int = 24,
        durations: Optional[Sequence[float]] = None,
        *,
        output_format: Optional[str] = None,
        transition: str = "cut",
        transition_duration: float = 0.15,
    ) -> bool:
        """Save frames as an MP4, WebM, or animated GIF with optional transitions and audio."""
        frame_list: Sequence[Image.Image] = (
            frames if isinstance(frames, Sequence) else list(frames)
        )
        if not frame_list:
            logger.warning("No frames provided to VideoRenderer.save_video")
            return False

        if fps <= 0:
            raise ValueError(f"fps must be positive, got {fps}")

        resolved_transition = normalize_transition(transition)
        resolved_format = normalize_output_format(output_format, output_path)
        if transition_duration < 0:
            raise ValueError(f"transition_duration must be >= 0, got {transition_duration}")

        if durations is not None:
            frame_durations = [float(d) for d in durations]
            if len(frame_durations) != len(frame_list):
                raise ValueError(
                    f"durations count ({len(frame_durations)}) must match frames count ({len(frame_list)})"
                )
            if any(d <= 0 for d in frame_durations):
                raise ValueError("All frame durations must be positive")
        else:
            if wps <= 0:
                raise ValueError(f"wps must be positive, got {wps}")
            frame_durations = [1.0 / wps] * len(frame_list)

        total_duration = float(sum(frame_durations))
        logger.info(
            "Rendering %d frames (total %.2fs, format=%s, transition=%s) to %s",
            len(frame_list),
            total_duration,
            resolved_format,
            resolved_transition,
            output_path,
        )

        output_dir = os.path.dirname(os.path.abspath(output_path))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        if resolved_format == "gif":
            return self._save_gif(
                frame_list,
                frame_durations,
                output_path,
                fps=fps,
                transition=resolved_transition,
                transition_duration=transition_duration,
            )

        return self._save_moviepy_video(
            frame_list,
            frame_durations,
            output_path,
            audio_path=audio_path,
            fps=fps,
            output_format=resolved_format,
            transition=resolved_transition,
            transition_duration=transition_duration,
        )

    @staticmethod
    def _build_timeline(frame_durations: Sequence[float]) -> Tuple[List[float], List[float]]:
        starts: List[float] = []
        ends: List[float] = []
        cursor = 0.0
        for d in frame_durations:
            starts.append(cursor)
            cursor += d
            ends.append(cursor)
        return starts, ends

    def _make_frame_function(
        self,
        frame_list: Sequence[Image.Image],
        frame_durations: Sequence[float],
        transition: str,
        transition_duration: float,
    ):
        starts, ends = self._build_timeline(frame_durations)
        n_frames = len(frame_list)
        window = _LazyFrameWindow(frame_list)

        def make_frame(t: float) -> np.ndarray:
            idx = bisect.bisect_right(ends, t)
            if idx >= n_frames:
                idx = n_frames - 1

            local_t = max(0.0, t - starts[idx])
            dur = frame_durations[idx]

            if transition == "crossfade" and idx + 1 < n_frames and transition_duration > 0:
                eff_td = min(transition_duration, dur * 0.45, frame_durations[idx + 1] * 0.45)
                remaining = dur - local_t
                if eff_td > 0 and remaining < eff_td:
                    alpha = max(0.0, min(1.0, 1.0 - (remaining / eff_td)))
                    a = window.get_array(idx).astype(np.float32)
                    b = window.get_array(idx + 1).astype(np.float32)
                    return np.clip(a * (1.0 - alpha) + b * alpha, 0, 255).astype(np.uint8)

            if transition == "ken-burns" and dur > 0:
                return _apply_ken_burns(window.get_pil(idx), local_t / dur)

            return window.get_array(idx)

        return make_frame

    def _save_gif(
        self,
        frame_list: Sequence[Image.Image],
        frame_durations: Sequence[float],
        output_path: str,
        *,
        fps: int,
        transition: str,
        transition_duration: float,
    ) -> bool:
        try:
            if transition == "cut":
                gif_frames = [
                    (img.convert("RGB") if img.mode != "RGB" else img).convert(
                        "P", palette=Image.Palette.ADAPTIVE, colors=256
                    )
                    for img in frame_list
                ]
                durations_ms = [max(20, int(round(d * 1000))) for d in frame_durations]
            else:
                sample_fps = max(6, min(fps, 15))
                total_duration = sum(frame_durations)
                n_samples = max(1, int(round(total_duration * sample_fps)))
                make_frame = self._make_frame_function(
                    frame_list, frame_durations, transition, transition_duration
                )
                gif_frames = []
                for step in range(n_samples):
                    t = step / sample_fps
                    arr = make_frame(t)
                    pil_img = Image.fromarray(arr).convert(
                        "P", palette=Image.Palette.ADAPTIVE, colors=256
                    )
                    gif_frames.append(pil_img)
                durations_ms = [max(20, int(round(1000.0 / sample_fps)))] * len(gif_frames)

            gif_frames[0].save(
                output_path,
                format="GIF",
                save_all=True,
                append_images=gif_frames[1:],
                duration=durations_ms,
                loop=0,
                optimize=True,
            )
            return True
        except Exception as e:
            logger.error("GIF rendering failed: %s", e)
            return False

    def _save_moviepy_video(
        self,
        frame_list: Sequence[Image.Image],
        frame_durations: Sequence[float],
        output_path: str,
        *,
        audio_path: Optional[str],
        fps: int,
        output_format: str,
        transition: str,
        transition_duration: float,
    ) -> bool:
        total_duration = float(sum(frame_durations))
        make_frame = self._make_frame_function(
            frame_list, frame_durations, transition, transition_duration
        )
        clip = VideoClip(make_frame, duration=total_duration)

        sound_effect = None
        final_audio = None
        created_resources: List[object] = []

        try:
            if audio_path and os.path.exists(audio_path):
                try:
                    sound_effect = AudioFileClip(audio_path)
                    unit_cache: Dict[float, object] = {}
                    n_channels = sound_effect.nchannels

                    def make_silence(t):
                        if np.ndim(t) == 0:
                            return np.zeros(n_channels, dtype=np.float32)
                        return np.zeros((len(t), n_channels), dtype=np.float32)

                    audio_segments = []
                    for dur in frame_durations:
                        key = round(dur, 6)
                        if key not in unit_cache:
                            if sound_effect.duration >= dur:
                                unit = sound_effect.subclipped(0, dur)
                                created_resources.append(unit)
                            else:
                                padding_duration = dur - sound_effect.duration
                                silence = AudioClip(
                                    make_silence,
                                    duration=padding_duration,
                                    fps=sound_effect.fps,
                                )
                                unit = concatenate_audioclips([sound_effect, silence])
                                created_resources.extend([silence, unit])
                            unit_cache[key] = unit
                        audio_segments.append(unit_cache[key])

                    final_audio = concatenate_audioclips(audio_segments)
                    clip = clip.with_audio(final_audio)
                except Exception as e:
                    logger.warning("Failed to attach audio '%s': %s", audio_path, e)

            if output_format == "webm":
                clip.write_videofile(
                    output_path,
                    codec="libvpx",
                    audio_codec="libvorbis",
                    fps=fps,
                    logger=None,
                )
            else:
                clip.write_videofile(
                    output_path,
                    codec="libx264",
                    audio_codec="aac",
                    fps=fps,
                    preset="medium",
                    logger=None,
                )
            return True
        except Exception as e:
            logger.error("Video rendering failed: %s", e)
            return False
        finally:
            for resource in [final_audio, *reversed(created_resources), sound_effect, clip]:
                if resource is not None:
                    try:
                        resource.close()
                    except Exception:
                        pass
