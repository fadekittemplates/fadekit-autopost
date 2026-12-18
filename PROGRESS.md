# PROGRESS: FadeKit autopost agent

## Built
- `post.py`: posts next queue item to Instagram (container → status poll → media_publish) and Facebook Page (/photos with url+caption) via Graph API (default v26.0, env GRAPH_VERSION). DRY_RUN and ONLY modes. Saves IDs/errors back to queue.json; retries only failed platform next run; exit 1 on any failure (GitHub emails).
- `.github/workflows/autopost.yml`: daily 13:43 UTC (18:43 PKT) + manual run with dry-run toggle; commits queue.json.
- `queue.json`: 10 posts (8 kit, 2 barbershop), images in images/ (1080x1350 JPEG).
- `tests/test_post.py`: 9 tests with fake Graph API, all passing. Dry run checked locally.

## Not verified (needs live keys)
- Real posting to Instagram/Facebook, token permissions, raw.githubusercontent image fetch by Instagram.

## Left
1. User creates public GitHub repo fadekit-autopost (account: fadekit.templates@gmail.com) and uploads this folder.
2. Link IG @fadekit.templates to FB Page FadeKit; create Meta app; get Page token, Page id, IG user id (README step 3).
3. User adds 3 secrets on GitHub (Claude never handles the token).
4. Dry run from Actions, then one live run; check both posts appear.
5. Pinterest later (needs Pinterest API app approval).

## Decisions
- GitHub Actions (free, runs with PC off), public repo so Instagram can fetch images.
- Facebook Login flow + Page token (doesn't expire) instead of Instagram Login, so one token covers both platforms.
- Gumroad uploads stay manual: no Gumroad upload API; Claude can't use browser file pickers.
