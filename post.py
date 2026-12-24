"""FadeKit autopost: publishes the next post in queue.json to Instagram and Facebook.

Runs once per call. GitHub Actions calls it on a schedule (see .github/workflows/autopost.yml).

Environment:
  META_PAGE_TOKEN   Facebook Page access token (long-lived) with pages_manage_posts,
                    pages_read_engagement, instagram_basic, instagram_content_publish
  FB_PAGE_ID        numeric id of the FadeKit Facebook Page
  IG_USER_ID        numeric id of the Instagram professional account linked to the Page
  IMAGE_BASE_URL    public URL of the images folder, e.g.
                    https://raw.githubusercontent.com/<user>/<repo>/main/images
                    (if empty, built from GITHUB_REPOSITORY on GitHub Actions)
  GRAPH_VERSION     Graph API version, default v26.0
  DRY_RUN           "1" = print what would be posted, call nothing, change nothing
  ONLY              optional: "instagram" or "facebook" to post to one platform only

A queue item with "video": "reels/name.mp4" (a file in this repo) is posted as a Reel on both
Instagram and Facebook, uploaded straight from the file (no public URL needed). Items with
"image" are posted as photos, as before.
"""
import json, os, sys, time
from datetime import datetime, timezone

import requests

QUEUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "queue.json")
PLATFORMS = ("instagram", "facebook")


class PostError(Exception):
    pass


def graph_url(path):
    return f"https://graph.facebook.com/{os.environ.get('GRAPH_VERSION', 'v26.0')}/{path.lstrip('/')}"


def call(method, path, session, **params):
    r = session.request(method, graph_url(path), data=params if method == "POST" else None,
                        params=params if method == "GET" else None, timeout=60)
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code >= 400 or "error" in body:
        err = body.get("error", body)
        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        raise PostError(f"{method} {path} failed ({r.status_code}): {msg}")
    return body


def rupload(session, url, token, path):
    """Send a video file to Meta's upload host (resumable upload, sent in one piece)."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        r = session.request("POST", url, data=fh.read(), timeout=600,
                            headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code >= 400 or "error" in body or body.get("success") is False:
        raise PostError(f"Video upload failed ({r.status_code}): {body.get('error', body)}")
    return body


def video_path(item):
    path = os.path.join(os.path.dirname(QUEUE), item["video"])
    if not os.path.exists(path):
        raise PostError(f"Video file {item['video']} is not in the repo.")
    return path


def wait_ready(container, token, session, wait, tries, what):
    for _ in range(tries):
        status = call("GET", container, session, fields="status_code", access_token=token).get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise PostError(f"Instagram could not process the {what} (status {status}).")
        time.sleep(wait)
    raise PostError(f"Instagram took too long to process the {what}.")


def post_instagram_reel(item, token, session, wait=6, tries=60):
    ig = os.environ["IG_USER_ID"]
    path = video_path(item)
    container = call("POST", f"{ig}/media", session, media_type="REELS", upload_type="resumable",
                     caption=item["caption_ig"], share_to_feed="true", thumb_offset="600", access_token=token)["id"]
    ver = os.environ.get("GRAPH_VERSION", "v26.0")
    rupload(session, f"https://rupload.facebook.com/ig-api-upload/{ver}/{container}", token, path)
    wait_ready(container, token, session, wait, tries, "video")
    return call("POST", f"{ig}/media_publish", session, creation_id=container, access_token=token)["id"]


def post_facebook_reel(item, token, session):
    page = os.environ["FB_PAGE_ID"]
    path = video_path(item)
    vid = call("POST", f"{page}/video_reels", session, upload_phase="start", access_token=token)["video_id"]
    ver = os.environ.get("GRAPH_VERSION", "v26.0")
    rupload(session, f"https://rupload.facebook.com/video-upload/{ver}/{vid}", token, path)
    done = call("POST", f"{page}/video_reels", session, upload_phase="finish", video_id=vid,
                video_state="PUBLISHED", description=item["caption_fb"], access_token=token)
    if not done.get("success", True):
        raise PostError(f"Facebook did not accept the reel: {done}")
    return vid


def image_url(item):
    base = os.environ.get("IMAGE_BASE_URL", "").rstrip("/")
    if not base:
        repo = os.environ.get("GITHUB_REPOSITORY")
        branch = os.environ.get("GITHUB_REF_NAME", "main")
        if not repo:
            raise PostError("Set IMAGE_BASE_URL (or run on GitHub Actions) so Instagram can fetch the image.")
        base = f"https://raw.githubusercontent.com/{repo}/{branch}/images"
    return f"{base}/{item['image']}"


def post_facebook(item, url, token, session):
    body = call("POST", f"{os.environ['FB_PAGE_ID']}/photos", session,
                url=url, caption=item["caption_fb"], access_token=token)
    return body.get("post_id") or body.get("id")


def post_instagram(item, url, token, session, wait=5, tries=24):
    ig = os.environ["IG_USER_ID"]
    container = call("POST", f"{ig}/media", session,
                     image_url=url, caption=item["caption_ig"], access_token=token)["id"]
    for _ in range(tries):  # Instagram processes the image before it can be published
        status = call("GET", container, session, fields="status_code", access_token=token).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise PostError(f"Instagram could not process the image (status {status}). Check the image URL opens in a browser and is a JPEG.")
        time.sleep(wait)
    else:
        raise PostError("Instagram took too long to process the image.")
    return call("POST", f"{ig}/media_publish", session, creation_id=container, access_token=token)["id"]


def next_item(queue):
    for item in queue["posts"]:
        if any(not item.get("posted", {}).get(p) for p in item.get("platforms", PLATFORMS)):
            return item
    return None


def run(session=None, now=None):
    with open(QUEUE) as f:
        queue = json.load(f)
    item = next_item(queue)
    if item is None:
        print("Queue is empty: every post has been published. Add more posts to queue.json.")
        return 0
    wanted = [p for p in item.get("platforms", PLATFORMS) if not item.get("posted", {}).get(p)]
    only = os.environ.get("ONLY")
    if only:
        wanted = [p for p in wanted if p == only]
    is_video = bool(item.get("video"))
    url = None if is_video else image_url(item)
    left = sum(1 for i in queue["posts"] if next_item({"posts": [i]}))
    media = f"video {item['video']}" if is_video else f"image {url}"
    print(f"Next post: {item['id']} -> {', '.join(wanted) or 'nothing'} | {media} | {left} post(s) left in queue")

    if os.environ.get("DRY_RUN") == "1":
        for p in wanted:
            print(f"--- {p} caption ---\n{item['caption_ig' if p == 'instagram' else 'caption_fb']}")
        print("DRY_RUN: nothing was posted.")
        return 0

    token = os.environ["META_PAGE_TOKEN"]
    session = session or requests.Session()
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    failures = []
    for p in wanted:
        try:
            if is_video:
                pid = post_instagram_reel(item, token, session) if p == "instagram" else post_facebook_reel(item, token, session)
            else:
                pid = post_instagram(item, url, token, session) if p == "instagram" else post_facebook(item, url, token, session)
            item.setdefault("posted", {})[p] = {"id": pid, "at": stamp}
            item.get("errors", {}).pop(p, None)
            print(f"Posted to {p}: {pid}")
        except (PostError, requests.RequestException) as e:
            item.setdefault("errors", {})[p] = {"message": str(e), "at": stamp}
            failures.append(f"{p}: {e}")
            print(f"FAILED on {p}: {e}", file=sys.stderr)

    with open(QUEUE, "w") as f:
        json.dump(queue, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run())
