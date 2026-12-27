import json, os, sys, tempfile, unittest
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engage


class R:
    def __init__(self, body, code=200): self.body, self.status_code, self.text = body, code, json.dumps(body)
    def json(self): return self.body


class FakeGraph:
    """Pretends to be the Graph API for comments and hashtag search."""
    def __init__(self, hashtags_ok=True):
        self.calls, self.params, self.hashtags_ok = [], {}, hashtags_ok
        self.ig_comments = {"IGM1": [
            {"id": "c1", "text": "price?", "username": "joe"},
            {"id": "c2", "text": "fire 🔥", "username": "amy"},
            {"id": "c3", "text": "how much is it", "username": "sam", "replies": {"data": [{"username": "fadekit.templates"}]}},
            {"id": "c4", "text": "link pls", "username": "fadekit.templates"}]}
        self.fb_comments = {"P_1": [
            {"id": "f1", "message": "Interested, where can I buy?", "from": {"id": "50", "name": "Ali"}},
            {"id": "f2", "message": "nice", "from": {"id": "98", "name": "Sara"}}]}

    def request(self, method, url, data=None, params=None, timeout=None, **kw):
        path = url.split("/v26.0/")[1]
        self.calls.append((method, path, data or params))
        if method == "GET" and path == "IG1":
            return R({"username": "fadekit.templates"})
        if method == "GET" and path.endswith("/comments"):
            mid = path.split("/")[0]
            if mid in self.ig_comments: return R({"data": self.ig_comments[mid]})
            return R({"data": self.fb_comments.get(mid, [])})
        if method == "POST" and (path.endswith("/replies") or path.endswith("/comments")):
            return R({"id": "new"})
        if path == "ig_hashtag_search":
            if not self.hashtags_ok:
                return R({"error": {"message": "(#10) To use 'Instagram Public Content Access' your app must be approved"}}, 400)
            return R({"data": [{"id": "H_" + params["q"]}]})
        if path.endswith("/recent_media"):
            return R({"data": [{"permalink": f"https://instagram.com/p/{path[:8]}{i}", "caption": "Fresh fade today", "comments_count": i,
                                "like_count": 50 + i} for i in range(5)]})
        return R({"error": {"message": "unexpected " + path}}, 400)


class Base(unittest.TestCase):
    def setUp(self):
        os.environ.update(META_PAGE_TOKEN="t", IG_USER_ID="IG1", FB_PAGE_ID="99", DRY_RUN="0")
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"posts": [
            {"id": "10-vo-salon-a", "video": "reels/vo-salon-a.mp4", "caption_ig": "x $19",
             "posted": {"instagram": {"id": "IGM1"}, "facebook": {"id": "P_1"}}},
            {"id": "11-vo-kit", "video": "reels/vo-kit.mp4", "caption_ig": "All 5 for $39"}]}, self.tmp)
        self.tmp.close()
        engage.QUEUE = self.tmp.name


class ReplyTests(Base):
    def test_replies_only_to_new_price_questions(self):
        g = FakeGraph()
        n, errs = engage.run_replies(g)
        posts = [c for c in g.calls if c[0] == "POST"]
        self.assertEqual(errs, [])
        self.assertEqual(n, 2)
        self.assertEqual({p[1] for p in posts}, {"c1/replies", "f1/comments"})  # not amy, not already-answered sam, not ourselves
        fb = [p for p in posts if p[1] == "f1/comments"][0][2]["message"]
        self.assertIn("hair-salon-website-template", fb)  # right product link for a salon reel
        ig = [p for p in posts if p[1] == "c1/replies"][0][2]["message"]
        self.assertIn("$19", ig)
        self.assertNotIn("http", ig)  # links don't work in IG comments, so point to bio

    def test_dry_run_posts_nothing(self):
        os.environ["DRY_RUN"] = "1"
        g = FakeGraph()
        n, _ = engage.run_replies(g)
        self.assertEqual(n, 2)
        self.assertFalse([c for c in g.calls if c[0] == "POST"])

    def test_product_detection(self):
        self.assertEqual(engage.product_of({"id": "11-vo-kit", "video": "reels/vo-kit.mp4"}), "kit")
        self.assertEqual(engage.product_of({"id": "12-vo-barber-a", "caption_ig": "$19"}), "barber")
        self.assertEqual(engage.product_of({"id": "20-kit-cl-01-phone", "image": "v2/kit-cl-01-phone.jpg", "caption_ig": "5 sites, $39"}), "kit")
        self.assertEqual(engage.product_of({"id": "13-vo-restaurant-b", "caption_ig": "$19"}), "restaurant")

    def test_question_detection(self):
        for t in ["Price?", "how much", "link?", "where can I buy", "kitne ka hai", "dm me", "interested"]:
            self.assertTrue(engage.wants_info(t), t)
        for t in ["nice", "🔥🔥", "clean cut bro", ""]:
            self.assertFalse(engage.wants_info(t), t)


class ListTests(Base):
    def test_list_uses_hashtag_posts(self):
        out = tempfile.mktemp(suffix=".md")
        picks = engage.run_list(FakeGraph(), today=date(2026, 12, 27), out=out)
        self.assertEqual(len(picks), 15)
        md = open(out).read()
        self.assertIn("2026-12-27", md)
        self.assertEqual(md.count("https://instagram.com/p/"), 15)

    def test_list_falls_back_when_meta_refuses(self):
        out = tempfile.mktemp(suffix=".md")
        picks = engage.run_list(FakeGraph(hashtags_ok=False), today=date(2026, 12, 27), out=out)
        self.assertEqual(picks, [])
        md = open(out).read()
        self.assertEqual(md.count("instagram.com/explore/tags/"), 5)
        self.assertIn("Public Content Access", md)

    def test_hashtags_rotate_daily(self):
        a, b = tempfile.mktemp(), tempfile.mktemp()
        engage.run_list(FakeGraph(hashtags_ok=False), today=date(2026, 12, 27), out=a)
        engage.run_list(FakeGraph(hashtags_ok=False), today=date(2026, 12, 28), out=b)
        self.assertNotEqual(open(a).read().split("\n")[5:], open(b).read().split("\n")[5:])


if __name__ == "__main__":
    unittest.main()
