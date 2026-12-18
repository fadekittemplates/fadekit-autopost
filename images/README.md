# FadeKit autopost

Posts the next item in `queue.json` to Instagram and Facebook once a day, using GitHub Actions (free). No PC needs to be on.

## How it works

- `queue.json` is the list of posts, in order. Each has an image (in `images/`), an Instagram caption and a Facebook caption.
- Every day at 18:43 Pakistan time, `.github/workflows/autopost.yml` runs `post.py`.
- `post.py` publishes the first post that isn't published yet, then writes the result (post IDs or the error) back into `queue.json` and commits it.
- If one platform fails, the other still posts, the error is saved in `queue.json`, GitHub emails you that the run failed, and the next run retries only the failed platform.
- When the queue runs out, it does nothing until new posts are added.

## One-time setup

### 1. Put this folder on GitHub
Create a **public** repository called `fadekit-autopost` and upload everything in this folder, including the `.github` folder. It must be public so Instagram can fetch the images.

### 2. Link Instagram to the Facebook Page
Facebook Page → Settings → Linked accounts → Instagram → connect @fadekit.templates.

### 3. Create a Meta app and get a Page token
1. developers.facebook.com → My Apps → Create app → use case "Other" → type **Business**.
2. Add the products **Instagram** (API setup with Facebook login) and **Facebook Login for Business**.
3. Open Tools → **Graph API Explorer**. Select your app, then "Get User Access Token" with these permissions:
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `business_management`, `instagram_basic`, `instagram_content_publish`
4. Make the token long-lived: Tools → **Access Token Debugger** → paste the token → "Extend Access Token".
5. In Graph API Explorer, with the long-lived user token, run `GET me/accounts`. Copy the FadeKit Page's `access_token` (this Page token does not expire) and its `id`.
6. Run `GET <page id>?fields=instagram_business_account`. Copy the `id` inside: that's the Instagram user ID.

### 4. Add the secrets on GitHub
Repository → Settings → Secrets and variables → Actions → New repository secret:

| Name | Value |
|---|---|
| `META_PAGE_TOKEN` | the Page access token from step 3.5 |
| `FB_PAGE_ID` | the Page id from step 3.5 |
| `IG_USER_ID` | the Instagram id from step 3.6 |

Never paste these into chat, code or `queue.json`.

### 5. Test
Repository → Actions → FadeKit autopost → Run workflow, with **Dry run** ticked. The log shows the next post without publishing. Then run it once with Dry run unticked to publish the first post for real.

## Adding posts
Add a 1080x1350 JPEG to `images/` and an entry at the end of `queue.json`:

```json
{
  "id": "11-new-thing",
  "image": "new-thing.jpg",
  "caption_ig": "Text... Link in bio.\n\n#hashtags",
  "caption_fb": "Text...\n\nhttps://fadekit.gumroad.com/...",
  "platforms": ["instagram", "facebook"],
  "posted": {}
}
```

## Limits
- Instagram allows a limited number of API posts per day; one a day is far below it.
- Images must be JPEG and reachable at their raw GitHub URL.
- Run tests: `python -m unittest discover -s tests`
