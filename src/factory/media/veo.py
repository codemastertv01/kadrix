"""Veo 3.1 (Gemini API) client. DRY_RUN -> FFmpeg test clip with scene text ($0)."""

import logging
import time
from pathlib import Path

from factory import budget
from factory.media import ffmpeg
from factory.media.specs import FPS
from factory.settings import get_settings

log = logging.getLogger("factory")
CLIP_S = 8


VEO_LENGTHS = (4, 6, 8)  # Veo 3.1 clip lengths; a 5 s or 7 s scene is generated longer and trimmed


def clip_seconds(scene_s: float) -> int:
    return next((n for n in VEO_LENGTHS if n >= scene_s - 0.01), VEO_LENGTHS[-1])


def estimate_cost(scene_lengths: list[float]) -> float:
    from factory.settings import get_settings

    return round(sum(clip_seconds(d) for d in scene_lengths) * get_settings().veo_price_per_s, 2)


class VeoClient:
    def __init__(self, channel_id: str):
        self.channel_id = channel_id
        self.s = get_settings()

    def generate(
        self,
        prompt: str,
        size: tuple[int, int],
        aspect: str,
        out: Path,
        label: str = "",
        duration_s: float = CLIP_S,
        reference_images: list[Path] | None = None,
    ) -> Path:
        if self.s.dry_run:
            return fake_clip(out, size, duration_s, label or prompt[:40])
        gen_s = clip_seconds(duration_s)
        cost = gen_s * self.s.veo_price_per_s
        budget.authorize(self.channel_id, "veo", cost)  # raises PaidCallRefused
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.s.gemini_api_key)
        cfg = types.GenerateVideosConfig(aspect_ratio=aspect, number_of_videos=1, duration_seconds=gen_s)
        if reference_images:  # keep the channel character consistent (Veo 3.1 "ingredients")
            cfg.reference_images = [
                types.VideoGenerationReferenceImage(
                    image=types.Image.from_file(location=str(p), mime_type="image/jpeg"),
                    reference_type=types.VideoGenerationReferenceType.ASSET,
                )
                for p in reference_images[:3]
            ]
        op = client.models.generate_videos(model=self.s.veo_model, prompt=prompt, config=cfg)
        deadline = time.time() + 900
        while not op.done:
            if time.time() > deadline:
                raise TimeoutError("Veo 15 daqiqada javob bermadi")
            time.sleep(10)
            op = client.operations.get(op)
        if not op.response or not op.response.generated_videos:
            raise RuntimeError("Veo video qaytarmadi (siyosat filtri bo'lishi mumkin)")
        vid = op.response.generated_videos[0]
        client.files.download(file=vid.video)
        vid.video.save(str(out))
        budget.record(self.channel_id, "veo", cost, note=prompt[:80])
        log.info("veo clip saved %s ($%.2f)", out, cost)
        return out


def fake_clip(out: Path, size: tuple[int, int], duration_s: float, text: str) -> Path:
    w, h = size
    font = get_settings().font_path
    draw = (
        f"drawtext=fontfile={font}:text='{ffmpeg.esc_text(text[:40])}':fontcolor=white:"
        f"fontsize={w // 18}:x=(w-text_w)/2:y=h*0.2:box=1:boxcolor=black@0.4:boxborderw=20"
    )
    ffmpeg.run(
        [
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={w}x{h}:rate={FPS}:duration={duration_s}",
            "-vf",
            f"hue=s=0.4,{draw}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out),
        ]
    )
    return out
