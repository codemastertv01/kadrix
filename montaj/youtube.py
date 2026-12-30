#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
youtube.py — tayyor montajni YouTube'ga yuklash.

Nima yuklaydi:
  * video (resumable — internet uzilsa davom ettiradi)
  * muqova (thumbnail)           — kanal telefon orqali tasdiqlangan bo'lishi kerak
  * subtitr (SRT, o'zbekcha)     — qidiruv va ko'rish uchun foydali
  * tavsifga boblar (chapters)   — YouTube avtomatik bo'limlarga ajratadi
  * rejalashtirish (publishAt)   — belgilangan vaqtda o'zi e'lon qilinadi

BIR MARTALIK SOZLASH (batafsil README.md da):
  1. https://console.cloud.google.com — yangi loyiha
  2. "YouTube Data API v3" ni yoqish
  3. OAuth consent screen -> External -> Test users ga o'z emailingiz
  4. Credentials -> OAuth client ID -> Desktop app -> JSON yuklab olish
  5. Faylni shu papkaga  client_secret.json  nomi bilan qo'yish
  6. pip install google-api-python-client google-auth-oauthlib

MUHIM CHEKLOV: Google tekshiruvidan (audit) o'tmagan loyihadan yuklangan
videolar YouTube tomonidan "private" rejimda qulflanadi. Ommaviy qilish
uchun loyiha auditdan o'tishi kerak (README.md ga qarang).

Ishlatish:
  python3 youtube.py --manifest out/natija.json --format youtube \\
                     --title "..." --privacy private
"""

import argparse
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT_SECRET = os.path.join(HERE, "client_secret.json")
TOKEN_FILE = os.path.join(HERE, "youtube_token.json")
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",   # subtitr yuklash uchun
]
CATEGORIES = {
    "27": "Education", "28": "Science & Technology", "22": "People & Blogs",
    "24": "Entertainment", "19": "Travel & Events", "26": "Howto & Style",
}
RETRY_STATUS = {500, 502, 503, 504}
MAX_RETRIES = 8


# ---------------------------------------------------------------------------
# Holat
# ---------------------------------------------------------------------------
def libs_available():
    try:
        import googleapiclient.discovery   # noqa: F401
        import google_auth_oauthlib.flow   # noqa: F401
        return True
    except ImportError:
        return False


def status():
    """Interfeys uchun: nima tayyor, nima yetishmaydi."""
    return {
        "libs": libs_available(),
        "secret": os.path.exists(CLIENT_SECRET),
        "token": os.path.exists(TOKEN_FILE),
    }


# ---------------------------------------------------------------------------
# Avtorizatsiya
# ---------------------------------------------------------------------------
LANG_NAMES = {"uz": "Oʻzbekcha", "en": "English", "ru": "Русский", "tr": "Türkçe",
              "kk": "Қазақша", "ky": "Кыргызча", "tg": "Тоҷикӣ", "ar": "العربية"}


def get_credentials(interactive=True, log=print, on_url=None):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if os.path.exists(TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        except Exception:
            creds = None
    if creds and creds.valid and creds.has_scopes(SCOPES):
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds)
            return creds
        except Exception as e:
            log(f"  Token refresh failed ({e}) — asking for permission again.")
    if not interactive:
        raise RuntimeError("Not connected to YouTube. Authorize first.")
    if not os.path.exists(CLIENT_SECRET):
        raise RuntimeError(f"client_secret.json not found: {CLIENT_SECRET}")
    flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET, SCOPES)
    log("  Opening the Google consent window in your browser...")
    # Flatpak ichida brauzer ochilmasligi mumkin — havolani interfeysga ham beramiz
    import webbrowser
    orig_open = webbrowser.open

    def _open(url, *a, **k):
        if on_url:
            on_url(url)
        try:
            return orig_open(url, *a, **k)
        except Exception:
            return False
    webbrowser.open = _open
    try:
        creds = flow.run_local_server(
            port=0, open_browser=True, prompt="consent",
            authorization_prompt_message="  Agar brauzer ochilmasa, havolani oching: {url}",
            success_message="Access granted. Close this window and return to Montaj Pro.",
            timeout_seconds=600)
    finally:
        webbrowser.open = orig_open
    if not creds:
        raise RuntimeError("Access was not granted (no response within 10 minutes).")
    _save_token(creds)
    return creds


def _save_token(creds):
    with open(TOKEN_FILE, "w") as f:
        f.write(creds.to_json())
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass


def get_service(interactive=True, log=print, on_url=None):
    from googleapiclient.discovery import build
    creds = get_credentials(interactive, log, on_url)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def channel_info(youtube):
    r = youtube.channels().list(part="snippet", mine=True).execute()
    items = r.get("items", [])
    return items[0]["snippet"]["title"] if items else None


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------
def clean_title(title):
    t = re.sub(r"[<>]", "", (title or "").strip())
    t = re.sub(r"\s+", " ", t)
    return t[:100] or "Nomsiz video"


def clean_tags(tags):
    """YouTube: jami 500 belgi; bo'shliqli teg qo'shtirnoqda hisoblanadi."""
    if isinstance(tags, str):
        tags = [t for t in re.split(r"[,\n]", tags)]
    out, total = [], 0
    for t in tags:
        t = re.sub(r"[<>]", "", t.strip().lstrip("#"))
        if not t:
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + cost > 500:
            break
        out.append(t)
        total += cost
    return out


def build_description(description, chapters_text=None, hashtags=None):
    parts = [re.sub(r"[<>]", "", (description or "").strip())]
    if chapters_text and chapters_text.strip().startswith("0:00"):
        parts.append("Boblar:\n" + chapters_text.strip())
    if hashtags:
        tags = " ".join("#" + h.strip().lstrip("#").replace(" ", "")
                        for h in hashtags if h.strip())
        if tags:
            parts.append(tags)
    text = "\n\n".join(p for p in parts if p)
    raw = text.encode("utf-8")
    if len(raw) > 5000:
        text = raw[:4990].decode("utf-8", "ignore").rstrip() + "…"
    return text


def parse_publish_at(value):
    """'2026-09-25 18:00' (mahalliy vaqt) -> '2026-09-25T13:00:00Z' (UTC)."""
    if not value:
        return None
    value = value.strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            local = datetime.strptime(value, fmt).astimezone()
            break
        except ValueError:
            local = None
    if local is None:
        raise ValueError(f"Invalid date format: {value}  (e.g. 2026-09-25 18:00)")
    utc = local.astimezone(timezone.utc)
    if utc <= datetime.now(timezone.utc):
        raise ValueError("The scheduled time must be in the future.")
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_body(title, description, tags, category="27", privacy="private",
               publish_at=None, made_for_kids=False, synthetic=False, language="uz"):
    status = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": bool(made_for_kids),
        "containsSyntheticMedia": bool(synthetic),
        "embeddable": True,
    }
    if publish_at:
        status["privacyStatus"] = "private"          # API talabi
        status["publishAt"] = publish_at
    return {
        "snippet": {
            "title": clean_title(title),
            "description": description,
            "tags": clean_tags(tags or []),
            "categoryId": str(category),
            "defaultLanguage": language,
            "defaultAudioLanguage": language,
        },
        "status": status,
    }


# ---------------------------------------------------------------------------
# Yuklash
# ---------------------------------------------------------------------------
def _execute_resumable(request, on_progress, log):
    import httplib2
    from googleapiclient.errors import HttpError

    response, retry = None, 0
    while response is None:
        err = None
        try:
            st, response = request.next_chunk()
            if st and on_progress:
                on_progress(st.progress() * 100)
        except HttpError as e:
            if e.resp.status in RETRY_STATUS:
                err = f"server xatosi {e.resp.status}"
            else:
                raise
        except (httplib2.HttpLib2Error, IOError, ConnectionError) as e:
            err = f"tarmoq xatosi: {e}"
        if err:
            retry += 1
            if retry > MAX_RETRIES:
                raise RuntimeError(f"Upload stopped: {err}")
            wait = min(60, 2 ** retry) + random.random()
            log(f"  {err} — retrying in {wait:.0f}s ({retry}/{MAX_RETRIES})")
            time.sleep(wait)
    return response


def upload(video_path, title, description="", tags=None, category="27",
           privacy="private", publish_at=None, made_for_kids=False,
           synthetic=False, thumbnail=None, srt=None, language="uz",
           on_progress=None, log=print, youtube=None):
    """Videoni yuklaydi. Qaytaradi: {"id", "url", "warnings": [...]}"""
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    youtube = youtube or get_service(True, log)
    body = build_body(title, description, tags, category, privacy,
                      publish_at, made_for_kids, synthetic, language)
    size = os.path.getsize(video_path) / 1e6
    log(f"  Uploading to YouTube: {os.path.basename(video_path)} ({size:.1f} MB)")
    media = MediaFileUpload(video_path, mimetype="video/mp4",
                            chunksize=8 * 1024 * 1024, resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = _execute_resumable(req, on_progress, log)
    vid = resp["id"]
    url = f"https://youtu.be/{vid}"
    log(f"  Video uploaded: {url}")
    warnings = []

    if thumbnail and os.path.exists(thumbnail):
        try:
            youtube.thumbnails().set(
                videoId=vid, media_body=MediaFileUpload(thumbnail, mimetype="image/jpeg")
            ).execute()
            log("  Thumbnail set")
        except HttpError as e:
            msg = ("Thumbnail not set — the channel may not be phone-verified "
                   "(youtube.com/verify)." if e.resp.status == 403
                   else f"Thumbnail error: {e.resp.status}")
            warnings.append(msg)
            log("  !  " + msg)

    if srt and os.path.exists(srt):
        try:
            youtube.captions().insert(
                part="snippet",
                body={"snippet": {"videoId": vid, "language": language,
                                  "name": LANG_NAMES.get(language, language),
                                  "isDraft": False}},
                media_body=MediaFileUpload(srt, mimetype="application/octet-stream"),
            ).execute()
            log("  Caption track added")
        except HttpError as e:
            msg = f"Captions not uploaded ({e.resp.status})"
            warnings.append(msg)
            log("  !  " + msg)

    uploaded_status = resp.get("status", {})
    if (privacy != "private" and not publish_at
            and uploaded_status.get("privacyStatus") == "private"):
        msg = ("YouTube set the video to 'private' — your API project has not passed "
               "Google's audit yet. See the 'Audit' section in README.md.")
        warnings.append(msg)
        log("  !  " + msg)
    return {"id": vid, "url": url, "warnings": warnings}


def upload_from_manifest(manifest_path, fmt=None, log=print, on_progress=None, **meta):
    """montaj.py yaratgan .json manifestdan yuklash."""
    with open(manifest_path, encoding="utf-8") as f:
        man = json.load(f)
    base = os.path.dirname(os.path.abspath(manifest_path))
    outs = man["outputs"]
    out = next((o for o in outs if o["format"] == fmt), None) if fmt else None
    if out is None:
        out = next((o for o in outs if o["format"] == "youtube"), outs[0])
    is_short = out["height"] > out["width"] and man["duration"] <= 180
    desc = build_description(
        meta.pop("description", ""),
        man.get("chapters_text") if not is_short else None,   # Shorts'da boblar yo'q
        meta.pop("hashtags", None))
    return upload(
        os.path.join(base, out["file"]),
        title=meta.pop("title", None) or man.get("title") or "Nomsiz video",
        description=desc,
        thumbnail=os.path.join(base, man["thumbnail"])
        if man.get("thumbnail") and not is_short else None,
        srt=os.path.join(base, man["srt"]) if man.get("srt") else None,
        log=log, on_progress=on_progress, **meta)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Upload a montage to YouTube")
    ap.add_argument("--manifest", help="montaj.py yaratgan .json fayl")
    ap.add_argument("--format", default=None, help="youtube / shorts / ...")
    ap.add_argument("--title", default=None)
    ap.add_argument("--description", default="")
    ap.add_argument("--tags", default="", help="vergul bilan: qum, tabiat, fan")
    ap.add_argument("--hashtags", default="", help="vergul bilan: qum, fan")
    ap.add_argument("--category", default="27", choices=list(CATEGORIES))
    ap.add_argument("--privacy", default="private",
                    choices=["private", "unlisted", "public"])
    ap.add_argument("--publish-at", default=None, help="2026-09-25 18:00 (mahalliy)")
    ap.add_argument("--kids", action="store_true", help="made for kids")
    ap.add_argument("--synthetic", action="store_true",
                    help="mark as realistic AI / synthetic content")
    ap.add_argument("--auth", action="store_true", help="authorize only")
    ap.add_argument("--dry-run", action="store_true",
                    help="show what would be sent without uploading")
    a = ap.parse_args()

    if not libs_available():
        raise SystemExit("Libraries missing:\n  pip install google-api-python-client "
                         "google-auth-oauthlib")
    if a.auth:
        yt = get_service(True)
        print(f"  Ulandi: {channel_info(yt)}")
        return
    if not a.manifest:
        raise SystemExit("--manifest is required")

    publish_at = parse_publish_at(a.publish_at)
    meta = dict(title=a.title, description=a.description, tags=a.tags,
                hashtags=[h for h in a.hashtags.split(",") if h.strip()],
                category=a.category, privacy=a.privacy, publish_at=publish_at,
                made_for_kids=a.kids, synthetic=a.synthetic)
    if a.dry_run:
        with open(a.manifest, encoding="utf-8") as f:
            man = json.load(f)
        desc = build_description(a.description, man.get("chapters_text"),
                                 meta["hashtags"])
        body = build_body(a.title or man.get("title"), desc, a.tags, a.category,
                          a.privacy, publish_at, a.kids, a.synthetic)
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return
    res = upload_from_manifest(
        a.manifest, a.format,
        on_progress=lambda p: print(f"\r  {p:5.1f}%", end="", flush=True), **meta)
    print(f"\n  DONE: {res['url']}")


if __name__ == "__main__":
    main()
