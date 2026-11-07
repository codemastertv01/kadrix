"""Publishing: private + publishAt. Real upload only when YOUTUBE_UPLOAD=true."""

import html
import json
import logging
import uuid

from factory.notify.events import notify_event
from factory.pipeline import Production, get_slot, save_slot, slot_dir
from factory.settings import get_settings
from factory.timeutil import fmt_local, utcnow

log = logging.getLogger("factory")


def publish_slot(slot_id: str, uploader=None) -> str:
    slot = get_slot(slot_id)
    d = slot_dir(slot_id)
    meta = json.loads((d / "package.json").read_text("utf-8"))["metadata"]
    synthetic = Production(slot).synthetic()
    s = get_settings()
    if s.youtube_upload or uploader is not None:
        if uploader is None:
            from factory.youtube.auth import get_credentials
            from factory.youtube.upload import YouTubeUploader

            uploader = YouTubeUploader(get_credentials(slot.channel_id))
        publish_at = slot.publish_at if slot.publish_at > utcnow() else None
        vid = uploader.upload(d / "final.mp4", meta, publish_at, synthetic)
        try:
            uploader.set_thumbnail(vid, d / "thumbnail.jpg")
        except Exception as e:  # noqa: BLE001 - thumbnails need a verified channel
            log.warning("thumbnail o'rnatilmadi: %s", e)
            notify_event(slot.channel_id, "thumb_failed", f"slot/{slot.id}")
        link = f"https://youtu.be/{vid}"
    else:
        vid = "dry-" + uuid.uuid4().hex[:8]
        link = f"(DRY: yuklanmadi) {d / 'final.mp4'}"
    slot.video_id, slot.title, slot.status = vid, meta["title"], "scheduled"
    save_slot(slot)
    (d / "published.json").write_text(
        json.dumps(
            {
                "video_id": vid,
                "privacy": "private",
                "publish_at_utc": str(slot.publish_at),
                "synthetic": synthetic,
            },
            indent=2,
        ),
        "utf-8",
    )
    title = html.escape(meta["title"])
    if vid.startswith("dry-"):
        notify_event(slot.channel_id, "dry", f"slot/{slot.id}", title=title)
    else:
        notify_event(
            slot.channel_id,
            "scheduled",
            f"slot/{slot.id}",
            title=title,
            when=fmt_local(slot.publish_at),
            link=link,
        )
    return vid
