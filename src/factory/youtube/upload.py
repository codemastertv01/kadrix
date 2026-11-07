"""Upload: ALWAYS private (+ publishAt). Never public, never delete."""

from datetime import datetime
from pathlib import Path
from typing import Any

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from factory.timeutil import rfc3339, utcnow
from factory.youtube import quota


class UploadError(RuntimeError):
    pass


def build_body(meta: dict[str, Any], publish_at: datetime | None, synthetic: bool) -> dict[str, Any]:
    status: dict[str, Any] = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": synthetic,
    }
    if publish_at and publish_at > utcnow():
        status["publishAt"] = rfc3339(publish_at)
    assert status["privacyStatus"] == "private"
    lang = meta.get("language", "uz")
    body: dict[str, Any] = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta.get("description", "")[:5000],
            "tags": meta.get("tags", [])[:30],
            "categoryId": str(meta.get("category_id", "22")),
            "defaultLanguage": lang,
            "defaultAudioLanguage": lang,
        },
        "status": status,
    }
    locs = {
        k: {"title": v["title"][:100], "description": v.get("description", "")[:5000]}
        for k, v in (meta.get("localizations") or {}).items()
        if k != lang and v.get("title")
    }
    if locs:
        body["localizations"] = locs
    return body


def parts_for(body: dict[str, Any]) -> str:
    return "snippet,status" + (",localizations" if body.get("localizations") else "")


class YouTubeUploader:
    def __init__(self, creds=None, service=None):
        self.yt = service or build("youtube", "v3", credentials=creds, cache_discovery=False)

    def upload(self, video: Path, meta: dict[str, Any], publish_at: datetime | None, synthetic: bool) -> str:
        body = build_body(meta, publish_at, synthetic)
        media = MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        req = self.yt.videos().insert(part=parts_for(body), body=body, media_body=media)
        quota.add("upload")
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        if "id" not in resp:
            raise UploadError(f"upload javobida id yo'q: {resp}")
        return resp["id"]

    def find_recent_upload(self, title: str, limit: int = 15) -> str | None:
        """Id of a recent upload with exactly this title (duplicate guard, ~2 quota units)."""
        try:
            quota.add("list", 2)
            ch = self.yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
            pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
            items = self.yt.playlistItems().list(part="snippet", playlistId=pl, maxResults=limit).execute()
        except Exception:  # noqa: BLE001 - guard only; never block an upload on it
            return None
        want = title[:100].strip()
        for it in items.get("items", []):
            if it["snippet"]["title"].strip() == want:
                return it["snippet"]["resourceId"]["videoId"]
        return None

    def set_thumbnail(self, video_id: str, thumb: Path) -> None:
        quota.add("thumbnail")
        self.yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumb))).execute()
