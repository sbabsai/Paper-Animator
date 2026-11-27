import logging
import os
from typing import Dict, List, Optional, Sequence

import numpy as np
from moviepy import AudioClip, AudioFileClip, ImageSequenceClip, concatenate_audioclips
from PIL import Image

logger = logging.getLogger(__name__)


class VideoRenderer:
    """Renders processed PIL frames and optional per-frame audio into an MP4 video."""

    def save_video(
        self,
        frames: List[Image.Image],
        output_path: str,
        audio_path: Optional[str] = None,
        wps: float = 1.5,
        fps: int = 24,
        durations: Optional[Sequence[float]] = None,
    ) -> bool:
        """Save frames as an H.264 MP4 video with optional synced transition audio."""
        if not frames:
            logger.warning("No frames provided to VideoRenderer.save_video")
            return False

        if fps <= 0:
            raise ValueError(f"fps must be positive, got {fps}")

        if durations is not None:
            frame_durations = [float(d) for d in durations]
            if len(frame_durations) != len(frames):
                raise ValueError(
                    f"durations count ({len(frame_durations)}) must match frames count ({len(frames)})"
                )
            if any(d <= 0 for d in frame_durations):
                raise ValueError("All frame durations must be positive")
        else:
            if wps <= 0:
                raise ValueError(f"wps must be positive, got {wps}")
            frame_durations = [1.0 / wps] * len(frames)

        total_clips = len(frames)
        logger.info(
            "Rendering %d frames (total %.2fs) to %s",
            total_clips,
            sum(frame_durations),
            output_path,
        )

        output_dir = os.path.dirname(os.path.abspath(output_path))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        numpy_frames = [np.asarray(img) for img in frames]
        clip = ImageSequenceClip(numpy_frames, durations=frame_durations)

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
