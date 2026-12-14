"""Uploads the videos tools/clips.py made (a folder of *.mp4 with *.meta.json) to the
@Sejmomat channel, in their order, into one playlist per folder (made if missing).

Login: the same SEJMOMAT_YT_* as the stream's chat (tools/live_chat.py auth); its scope
(youtube.force-ssl) covers uploads. The channel may upload only so many videos a day (10 on
14 December 2026, "uploadLimitExceeded", before the API quota ran out), so a sitting's videos
may take more than a day: this stops there, and the next run goes on from the first video
without a video_id in its meta.json.

Never on a sitting day or the day before (Warsaw time): the channel's upload limit runs over 24 hours
and the stream makes its broadcast up to 12 hours ahead, so uploads keep clear of the live stream's
days (--force overrides). The dates come from the Sejm's API (sejmomat.sitting_days).

YouTube keeps videos uploaded through an API project that has not passed its audit private
(the "YouTube API Services - Audit and Quota Extension Form"), whatever privacy is asked.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_chat  # noqa: E402

UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
CHUNK = 32 * 1024 * 1024
NEWS = "25"   # YouTube's category "News & Politics"


class QuotaExceeded(Exception):
    pass


def _reason(e):
    try:
        return json.loads(e.read())["error"]["errors"][0]["reason"]
    except Exception:
        return str(e)


def call(yt, method, path, params, body=None):
    try:
        return yt._call(method, path, params, body)
    except urllib.error.HTTPError as e:
        reason = _reason(e)
        if reason in ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded"):
            raise QuotaExceeded(reason)
        raise SystemExit(f"YouTube: {method} {path}: {e.code} {reason}")


def playlist(yt, folder, title, privacy):
    """The folder's playlist (its id kept in playlist.json), made if there is none yet."""
    kept = folder / "playlist.json"
    if kept.exists():
        return json.loads(kept.read_text(encoding="utf-8"))["id"]
    got = call(yt, "POST", "playlists", {"part": "snippet,status"},
               {"snippet": {"title": title[:150], "defaultLanguage": "pl",
                            "description": "Debaty i głosowania z napisami Sejmomatu. Nagranie: Kancelaria Sejmu."},
                "status": {"privacyStatus": privacy}})
    kept.write_text(json.dumps({"id": got["id"], "title": title}, ensure_ascii=False) + "\n", encoding="utf-8")
    return got["id"]


def send(yt, path, meta, privacy):
    """A resumable upload in CHUNK pieces; returns the video id."""
    size = path.stat().st_size
    body = {"snippet": {"title": meta["title"][:100], "description": meta["description"][:5000],
                        "tags": meta.get("tags", []), "categoryId": NEWS,
                        "defaultLanguage": "pl", "defaultAudioLanguage": "pl"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "embeddable": True}}
    req = urllib.request.Request(f"{UPLOAD}?{urllib.parse.urlencode({'uploadType': 'resumable', 'part': 'snippet,status'})}",
                                 method="POST", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {yt._access()}",
                                          "Content-Type": "application/json; charset=UTF-8",
                                          "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            where = r.headers["Location"]
    except urllib.error.HTTPError as e:
        reason = _reason(e)
        if "imit" in reason or "quota" in reason.lower():
            raise QuotaExceeded(reason)
        raise SystemExit(f"YouTube: upload of {path.name} refused: {e.code} {reason}")
    done = 0
    with path.open("rb") as f:
        while done < size:
            f.seek(done)
            piece = f.read(CHUNK)
            end = done + len(piece) - 1
            req = urllib.request.Request(where, method="PUT", data=piece, headers={
                "Authorization": f"Bearer {yt._access()}", "Content-Length": str(len(piece)),
                "Content-Range": f"bytes {done}-{end}/{size}"})
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    return json.load(r)["id"]     # 200/201: the last piece, the video made
            except urllib.error.HTTPError as e:
                if e.code != 308:                  # 308: piece taken, go on from what it says it has
                    raise SystemExit(f"YouTube: upload of {path.name} failed at {done}: {e.code} {_reason(e)}")
                got = e.headers.get("Range")
                done = int(got.rsplit("-", 1)[1]) + 1 if got else 0
            print(f"    {done * 100 // size}%", flush=True)
    raise SystemExit(f"YouTube: upload of {path.name} ended without a video id")


KINDS = {"debate": 0, "votes": 1, "club": 2}


def stream_day_near():
    """The sitting day that keeps uploads away now (today or tomorrow, Warsaw time), or None. If the
    dates cannot be had, a day is assumed near: better no upload than one in the stream's way."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from sejmomat.sitting_days import sitting_dates
    today = datetime.now(ZoneInfo("Europe/Warsaw")).date()
    try:
        dates = sitting_dates()
    except Exception as e:
        print(f"sitting days unknown ({e}): not uploading")
        return today
    return next((d for d in (today, today + timedelta(days=1)) if d in dates), None)   # what goes up first when the quota will not cover all


def upload_folders(folders, privacy="private", dry_run=False, force=False):
    """The folders' videos, the debates of every folder first (in the folders' order), then the
    vote compilations, then the clubs' statements: a day's quota goes to the main videos."""
    metas = [(k, f, json.loads(f.read_text(encoding="utf-8"))) for k, folder in enumerate(folders)
             for f in folder.glob("*.meta.json")]
    metas.sort(key=lambda t: (KINDS.get(t[2].get("kind"), 0), t[0], t[2]["order"]))
    todo = [(f, m) for _, f, m in metas if not m.get("video_id")]
    if not todo:
        print("Nothing left to upload.")
        return
    for f, m in todo:
        video = f.parent / m["file"]
        print(f"{m['order']:>2}. {m['title']}  ({video.stat().st_size / 1e6:.0f} MB)" if video.exists()
              else f"{m['order']:>2}. {m['title']}  (FILE MISSING: {video.name})")
    if dry_run:
        lists = sorted({m["playlist"] for _, m in todo})
        print(f"\n{len(todo)} to upload, {privacy}, playlists: {'; '.join(lists)}. Nothing sent (--dry-run).")
        return
    near = None if force else stream_day_near()
    if near:
        print(f"\nNot uploading: the Sejm sits on {near:%d.%m.%Y}, and uploads keep clear of the live stream's days "
              f"(the day before and the day itself). --force to upload anyway.")
        return
    if not live_chat.configured():
        sys.exit("No YouTube login: set SEJMOMAT_YT_CLIENT_ID, _CLIENT_SECRET, _REFRESH_TOKEN "
                 "(python tools/live_chat.py auth prints them).")
    yt = live_chat.Chat()
    try:
        for f, m in todo:
            pl = playlist(yt, f.parent, m["playlist"], privacy)
            video = f.parent / m["file"]
            if not video.exists():
                print(f"skipped, no file: {video.name}")
                continue
            if not force and stream_day_near():   # an upload run going on into the day before a sitting
                print("\nStopping: a sitting is tomorrow or today; the rest after it.")
                return
            print(f"→ {m['title']}", flush=True)
            vid = send(yt, video, m, privacy)
            m["video_id"] = vid
            f.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            call(yt, "POST", "playlistItems", {"part": "snippet"},
                 {"snippet": {"playlistId": pl, "resourceId": {"kind": "youtube#video", "videoId": vid}}})
            print(f"  https://youtu.be/{vid}")
    except QuotaExceeded as e:
        left = sum(1 for _, f, _ in metas if not json.loads(f.read_text(encoding="utf-8")).get("video_id"))
        print(f"\nYouTube's daily quota is used up ({e}); {left} left. Run the same command tomorrow.")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--privacy", default=os.environ.get("SEJMOMAT_CLIPS_PRIVACY", "private"),
                    choices=("private", "unlisted", "public"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="upload even on a sitting day or the day before")
    a = ap.parse_args()
    upload_folders([Path(f) for f in a.folders], a.privacy, a.dry_run, a.force)
