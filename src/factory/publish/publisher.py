"""Publishing: private + publishAt. Real upload only when YOUTUBE_UPLOAD=true.

Idempotent: a slot is uploaded to YouTube at most once. The video id is saved the moment the upload
returns, before anything else (thumbnail, notifications) that could fail and trigger a retry."""

import html
import json
import logging
import uuid

from factory.notify.events import notify_event
from factory.pipeline import Production, get_slot, save_slot, slot_dir
from factory.settings import get_settings
from factory.timeutil import fmt_local, utcnow

log = logging.getLogger("factory")


def _real(vid: str) -> bool:
    return bool(vid) and not vid.startswith("dry-")


def _safe(fn, *a, **k) -> None:
    """Side effects after upload must never fail the publish."""
    try:
        fn(*a, **k)
    except Exception as e:  # noqa: BLE001
        log.warning("publish side-effect %s: %s", getattr(fn, "__name__", fn), e)


def publish_slot(slot_id: str, uploader=None) -> str:
    slot = get_slot(slot_id)
    d = slot_dir(slot_id)
    meta = json.loads((d / "package.json").read_text("utf-8"))["metadata"]
    synthetic = Production(slot).synthetic()
    s = get_settings()
    real = s.youtube_upload or uploader is not None
    fresh = False
    if real and _real(slot.video_id):
        vid = slot.video_id  # already on YouTube -> never upload twice
        log.info("%s allaqachon yuklangan: %s", slot.id, vid)
    elif real:
        if uploader is None:
            from factory.youtube.auth import get_credentials
            from factory.youtube.upload import YouTubeUploader

            uploader = YouTubeUploader(get_credentials(slot.channel_id))
        # A previous run may have crashed right after uploading: adopt that copy instead of a duplicate.
        find = getattr(uploader, "find_recent_upload", None)
        vid = find(meta["title"]) if find else None
        if vid:
            log.warning("%s: kanalda shu nomli video bor (%s) — qayta yuklanmaydi", slot.id, vid)
        else:
            publish_at = slot.publish_at if slot.publish_at > utcnow() else None
            vid = uploader.upload(d / "final.mp4", meta, publish_at, synthetic)
            fresh = True
        slot.video_id, slot.title = vid, meta["title"]
        save_slot(slot)  # persist immediately
    else:
        vid = "dry-" + uuid.uuid4().hex[:8]
        slot.video_id, slot.title = vid, meta["title"]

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
    if fresh:
        try:
            uploader.set_thumbnail(vid, d / "thumbnail.jpg")
        except Exception as e:  # noqa: BLE001 - thumbnails need a phone-verified channel
            log.warning("thumbnail o'rnatilmadi: %s", e)
            _safe(notify_event, slot.channel_id, "thumb_failed", f"slot/{slot.id}")
    slot.status, slot.error = "scheduled", ""
    save_slot(slot)

    title = html.escape(meta["title"])
    if not _real(vid):
        _safe(notify_event, slot.channel_id, "dry", f"slot/{slot.id}", title=title)
    elif fresh:
        _safe(
            notify_event,
            slot.channel_id,
            "scheduled",
            f"slot/{slot.id}",
            title=title,
            when=fmt_local(slot.publish_at),
            link=f"https://youtu.be/{vid}",
        )
    return vid
