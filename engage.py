"""FadeKit engage: two small jobs that run on GitHub Actions next to the autoposter.

  python engage.py replies   Replies to comments on FadeKit's own posts that ask about price/link/buying,
                             on Instagram and Facebook. Never comments on anyone else's posts.
  python engage.py list      Writes ENGAGE.md: about 15 recent posts from relevant hashtags for you to
                             like and comment on by hand.

Environment: META_PAGE_TOKEN, FB_PAGE_ID, IG_USER_ID (same as post.py), DRY_RUN=1 to change nothing.
The token needs these permissions on top of the autoposter's:
  instagram_manage_comments   read and reply to comments on your Instagram posts
  pages_manage_engagement     reply to comments on your Facebook posts
  pages_read_user_content     read comments on your Facebook posts
Hashtag search (for the list) also needs instagram_basic; if Meta refuses it, ENGAGE.md falls back to
hashtag links you can open yourself.
"""
import json, os, re, sys
from datetime import datetime, timezone

import requests
from post import PostError, call

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(HERE, "queue.json")
STORE = "https://fadekit.gumroad.com"
LINKS = {
    "kit": ("$39 for all 5 sites", STORE + "/l/local-business-website-kit"),
    "barber": ("$19", STORE + "/l/barbershop-website-template"),
    "salon": ("$19", STORE + "/l/hair-salon-website-template"),
    "clinic": ("$19", STORE + "/l/clinic-website-template"),
    "gym": ("$19", STORE + "/l/gym-website-template"),
    "restaurant": ("$19", STORE + "/l/restaurant-website-template"),
}
ASKS = re.compile(r"price|pric|cost|how much|\blink\b|buy|purchase|where (can|do) i|get (this|it|one)|interested|\bdm\b|"
                  r"info|available|template\?|kitne|kitna|rate|\$|order|want (this|it|one)|send", re.I)
IG_REPLIES = [
    "Thanks for asking! It's {price}. The link is in our bio 🙌",
    "Hey! It's {price}, you'll find it through the link in our bio.",
    "Glad you like it! {price}. Tap the link in our bio to grab it.",
]
FB_REPLIES = [
    "Thanks for asking! It's {price}: {url}",
    "Hey! It's {price}, here's the link: {url}",
    "Glad you like it! {price}. You can get it here: {url}",
]


def product_of(item):
    text = " ".join([item.get("id", ""), item.get("video", ""), item.get("image", ""), item.get("caption_ig", "")]).lower()
    if re.search(r"\bkit\b|kit-|kit5|\$39|all 5 for", text):
        return "kit"
    for k in ("barber", "salon", "clinic", "gym", "restaurant"):
        if k in text:
            return k
    return "kit"


def wants_info(text):
    return bool(text and ASKS.search(text))


def reply_ig(item, media_id, me, session, dry, log):
    price, _ = LINKS[product_of(item)]
    data = call("GET", f"{media_id}/comments", session, fields="id,text,username,replies{username}", limit=50)
    n = 0
    for c in data.get("data", []):
        if c.get("username") == me or not wants_info(c.get("text")):
            continue
        if any(r.get("username") == me for r in c.get("replies", {}).get("data", [])):
            continue  # already answered
        msg = IG_REPLIES[hash(c["id"]) % len(IG_REPLIES)].format(price=price)
        log.append(f"IG reply to @{c.get('username')}: {c.get('text')!r} -> {msg!r}")
        if not dry:
            call("POST", f"{c['id']}/replies", session, message=msg)
        n += 1
    return n


def reply_fb(item, post_id, page_id, session, dry, log):
    price, url = LINKS[product_of(item)]
    data = call("GET", f"{post_id}/comments", session, fields="id,message,from,comments{from}", limit=50)
    n = 0
    for c in data.get("data", []):
        if (c.get("from") or {}).get("id") == page_id or not wants_info(c.get("message")):
            continue
        if any((r.get("from") or {}).get("id") == page_id for r in c.get("comments", {}).get("data", [])):
            continue
        msg = FB_REPLIES[hash(c["id"]) % len(FB_REPLIES)].format(price=price, url=url)
        log.append(f"FB reply to {(c.get('from') or {}).get('name', 'someone')}: {c.get('message')!r} -> {msg!r}")
        if not dry:
            call("POST", f"{c['id']}/comments", session, message=msg)
        n += 1
    return n


def run_replies(session=None):
    session = session or requests.Session()
    token = os.environ["META_PAGE_TOKEN"]
    session.params = {"access_token": token}
    dry = os.environ.get("DRY_RUN") == "1"
    ig, page = os.environ["IG_USER_ID"], os.environ["FB_PAGE_ID"]
    items = [p for p in json.load(open(QUEUE))["posts"] if p.get("posted")]
    log, errors, total = [], [], 0
    me = None
    for item in items[-30:]:  # recent posts are where comments happen
        posted = item["posted"]
        if posted.get("instagram"):
            try:
                me = me or call("GET", ig, session, fields="username")["username"]
                total += reply_ig(item, posted["instagram"]["id"], me, session, dry, log)
            except PostError as e:
                if "does not exist" not in str(e):  # archived or deleted posts can't be read; skip them
                    errors.append(f"instagram {item['id']}: {e}")
        if posted.get("facebook"):
            try:
                total += reply_fb(item, posted["facebook"]["id"], page, session, dry, log)
            except PostError as e:
                if "does not exist" not in str(e):
                    errors.append(f"facebook {item['id']}: {e}")
    print("\n".join(log) or "No new comments asking about price or links.")
    if errors:
        print("\nProblems:\n" + "\n".join(errors[:10]))
        if any("(#10)" in e or "(#200)" in e or "permission" in e.lower() and "does not exist" not in e for e in errors):
            print("\nThe token is missing comment permissions. See the top of engage.py.")
    return total, errors


HASHTAGS = ["barbershop", "barberlife", "barbershopconnect", "hairsalon", "salonowner", "gymowner",
            "smallbusinessowner", "webdesigner", "freelancewebdesigner", "restaurantowner", "clinic", "localbusiness"]
TIPS = {
    "barber": "Say something specific about the cut (the fade, the line-up).",
    "salon": "Compliment the colour or the cut, ask how long it took.",
    "gym": "React to the lift or the space; gym owners love that.",
    "web": "Say what you like about the design; designers are your buyers.",
    "food": "Say what you'd order. Restaurant accounts reply a lot.",
    "biz": "Ask a short question about their business.",
}


def tip_for(tag):
    for k, words in (("barber", "barber"), ("salon", "salon hair"), ("gym", "gym"), ("web", "web design"),
                     ("food", "restaurant"), ):
        if any(w in tag for w in words.split()):
            return TIPS[k]
    return TIPS["biz"]


def run_list(session=None, today=None, out=os.path.join(HERE, "ENGAGE.md")):
    session = session or requests.Session()
    session.params = {"access_token": os.environ["META_PAGE_TOKEN"]}
    ig = os.environ["IG_USER_ID"]
    today = today or datetime.now(timezone.utc).date()
    day = today.toordinal()
    tags = [HASHTAGS[(day + i * 5) % len(HASHTAGS)] for i in range(5)]  # 5 mixed hashtags a day, rotating
    picks, problem = [], None
    for tag in tags:
        try:
            hid = call("GET", "ig_hashtag_search", session, user_id=ig, q=tag)["data"][0]["id"]
            media = call("GET", f"{hid}/recent_media", session, user_id=ig,
                         fields="permalink,caption,comments_count,like_count,timestamp", limit=40).get("data", [])
        except (PostError, KeyError, IndexError) as e:
            problem = str(e)
            continue
        good = [m for m in media if m.get("permalink") and 0 < (m.get("like_count") or 0) < 2000]
        good.sort(key=lambda m: -(m.get("comments_count") or 0))
        picks += [(tag, m) for m in good[:3]]
    lines = [f"# Posts to engage with: {today.isoformat()}", "",
             "Open each one, like it and leave a real comment (not a sales pitch). 10 minutes is enough.", ""]
    if picks:
        for i, (tag, m) in enumerate(picks[:15], 1):
            cap = re.sub(r"\s+", " ", (m.get("caption") or "")).strip()[:90]
            lines.append(f"{i}. [{cap or 'Open post'}]({m['permalink']})  #{tag} · {m.get('like_count', 0)} likes · tip: {tip_for(tag)}")
    else:
        lines.append("Meta didn't allow hashtag search for this account yet, so here are today's hashtags to open yourself.")
        lines.append("Pick 3 recent posts in each and comment:")
        lines.append("")
        for tag in tags:
            lines.append(f"- [#{tag}](https://www.instagram.com/explore/tags/{tag}/) · tip: {tip_for(tag)}")
        if problem:
            lines += ["", f"_(Reason from Meta: {problem[:200]})_"]
    open(out, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return picks


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "replies"
    if mode == "list":
        run_list()
    else:
        _, errs = run_replies()
        sys.exit(0)  # comment problems should not mark the run failed every hour; they are printed
