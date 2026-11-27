import logging
import os
from typing import List, Optional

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
    ) -> bool:
        """Save frames as an H.264 MP4 video with optional synced transition audio."""
        if not frames:
            logger.warning("No frames provided to VideoRenderer.save_video")
            return False

        if wps <= 0:
            raise ValueError(f"wps must be positive, got {wps}")
        if fps <= 0:
            raise ValueError(f"fps must be positive, got {fps}")

        duration_per_clip = 1.0 / wps
        total_clips = len(frames)
        logger.info(
            "Rendering %d frames at %.2f wps (%.3fs/frame) to %s",
            total_clips,
            wps,
            duration_per_clip,
            output_path,
        )

        output_dir = os.path.dirname(os.path.abspath(output_path))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        numpy_frames = [np.asarray(img) for img in frames]
        clip = ImageSequenceClip(numpy_frames, durations=[duration_per_clip] * total_clips)

        sound_effect = None
        silence = None
        audio_unit = None
        final_audio = None

        try:
            if audio_path and os.path.exists(audio_path):
                try:
                    sound_effect = AudioFileClip(audio_path)
                    if sound_effect.duration >= duration_per_clip:
                        audio_unit = sound_effect.subclipped(0, duration_per_clip)
                    else:
                        padding_duration = duration_per_clip - sound_effect.duration
                        n_channels = sound_effect.nchannels

                        def make_silence(t):
                            if np.ndim(t) == 0:
                                return np.zeros(n_channels, dtype=np.float32)
                            return np.zeros((len(t), n_channels), dtype=np.float32)

                        silence = AudioClip(make_silence, duration=padding_duration, fps=sound_effect.fps)
                        audio_unit = concatenate_audioclips([sound_effect, silence])

                    final_audio = concatenate_audioclips([audio_unit] * total_clips)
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
            for resource in (final_audio, audio_unit, silence, sound_effect, clip):
                if resource is not None:
                    try:
                        resource.close()
                    except Exception:
                        pass
