# PROGRESS: FadeKit autopost agent

## Built
- `post.py`: posts next queue item to Instagram (container → status poll → media_publish) and Facebook Page (/photos with url+caption) via Graph API (default v26.0, env GRAPH_VERSION). DRY_RUN and ONLY modes. Saves IDs/errors back to queue.json; retries only failed platform next run; exit 1 on any failure (GitHub emails).
- `.github/workflows/autopost.yml`: daily 13:43 UTC (18:43 PKT) + manual run with dry-run toggle; commits queue.json.
- `queue.json`: 10 posts (8 kit, 2 barbershop), images in images/ (1080x1350 JPEG).
- `tests/test_post.py`: 9 tests with fake Graph API, all passing. Dry run checked locally.

## LIVE (2026-12-17)
- Repo: https://github.com/fadekittemplates/fadekit-autopost (public). Secrets META_PAGE_TOKEN, FB_PAGE_ID (1520830417778622), IG_USER_ID set by user.
- Meta app: FadeKit Autopost (id 1679607637190274), dev mode, use cases Pages + Instagram; permissions pages_show_list, pages_read_engagement, pages_manage_posts, business_management, instagram_basic, instagram_content_publish.
- First real run OK: post 01 published to Instagram (18064694792649431) and Facebook (1520830417778622_122099955795587074). queue.json updated by the workflow.
- Daily schedule: 13:43 UTC. 9 posts left in queue -> runs out around 2026-12-26.

## Left
- REFILL IN PROGRESS (2026-12-17): posts 11-20 made. Images saved to Downloads\fadekit-autopost\new-images; local queue.json here has all 20 (built on top of the live repo queue). TODO: user uploads the 10 images to repo images/ (github.com/fadekittemplates/fadekit-autopost/upload/main/images), then Claude replaces repo queue.json (re-fetch repo queue first and keep its posted data) and updates tests/test_post.py (fresh-queue reset).
- Refill queue.json before ~2026-12-26 (images must be uploaded by user via GitHub web drag-drop; text can be edited in GitHub web editor).
- Minor: bump actions/checkout@v5 + setup-python@v6 (Node 20 deprecation warning; still works).
- Pinterest later (needs Pinterest API app approval).
- Note: the FB Page ID in the API (1520830417778622) differs from the profile.php id (61597612235290).

## Decisions
- GitHub Actions (free, runs with PC off), public repo so Instagram can fetch images.
- Facebook Login flow + Page token (doesn't expire) instead of Instagram Login, so one token covers both platforms.
- Gumroad uploads stay manual: no Gumroad upload API; Claude can't use browser file pickers.
