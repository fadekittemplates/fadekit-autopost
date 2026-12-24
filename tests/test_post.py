"""Tests for post.py with a fake Graph API (no network, no real keys)."""
import json, os, shutil, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import post  # noqa: E402


class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)
    def json(self):
        return self._body


class FakeGraph:
    """Records calls and answers like the Graph API."""
    def __init__(self, fail_on=None, statuses=("IN_PROGRESS", "FINISHED")):
        self.calls, self.fail_on, self.statuses = [], fail_on, list(statuses)
    def request(self, method, url, data=None, params=None, timeout=None, headers=None):
        if url.startswith("https://rupload.facebook.com/"):
            self.calls.append((method, "RUPLOAD " + url.split("rupload.facebook.com/")[1], {"bytes": len(data), **(headers or {})}))
            return FakeResp(200, {"success": True})
        path = url.split("/v26.0/")[1]
        self.calls.append((method, path, data or params))
        if self.fail_on and self.fail_on in path:
            return FakeResp(400, {"error": {"message": "Invalid OAuth access token."}})
        if path.endswith("/photos"):
            return FakeResp(200, {"id": "photo1", "post_id": "page_post1"})
        if path.endswith("/media"):
            return FakeResp(200, {"id": "container1"})
        if path == "container1":
            return FakeResp(200, {"status_code": self.statuses.pop(0) if self.statuses else "FINISHED"})
        if path.endswith("/video_reels"):
            return FakeResp(200, {"video_id": "vid9"} if (data or {}).get("upload_phase") == "start" else {"success": True})
        if path.endswith("/media_publish"):
            return FakeResp(200, {"id": "igmedia1"})
        return FakeResp(404, {"error": {"message": "unknown"}})


class PostTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.queue = os.path.join(self.dir, "queue.json")
        with open(os.path.join(os.path.dirname(HERE), "queue.json")) as f:
            data = json.load(f)
        for p in data["posts"]:  # tests start from a fresh, unposted queue
            p["posted"] = {}
            p.pop("errors", None)
        with open(self.queue, "w") as f:
            json.dump(data, f)
        self.env = mock.patch.dict(os.environ, {"META_PAGE_TOKEN": "tok", "FB_PAGE_ID": "111", "IG_USER_ID": "222",
                                               "IMAGE_BASE_URL": "https://example.com/images", "GRAPH_VERSION": "v26.0",
                                               "DRY_RUN": "0", "ONLY": ""})
        self.env.start()
        self.q = mock.patch.object(post, "QUEUE", self.queue); self.q.start()
        self.sleep = mock.patch.object(post.time, "sleep"); self.sleep.start()

    def tearDown(self):
        self.env.stop(); self.q.stop(); self.sleep.stop(); shutil.rmtree(self.dir)

    def load(self):
        return json.load(open(self.queue))["posts"]

    def test_queue_file_is_valid_and_images_exist(self):
        root = os.path.dirname(HERE)
        posts = json.load(open(os.path.join(root, "queue.json")))["posts"]
        self.assertGreaterEqual(len(posts), 10)
        for p in posts:
            if p.get("video"):
                self.assertTrue(os.path.exists(os.path.join(root, p["video"])), p["video"])
                self.assertTrue(p["video"].endswith(".mp4"))
            else:
                self.assertTrue(os.path.exists(os.path.join(root, "images", p["image"])), p["image"])
                self.assertTrue(p["image"].endswith(".jpg"))
            self.assertLessEqual(len(p["caption_ig"]), 2200)
            self.assertLessEqual(p["caption_ig"].count("#"), 30)

    def test_dry_run_changes_nothing(self):
        os.environ["DRY_RUN"] = "1"
        before = open(self.queue).read()
        g = FakeGraph()
        self.assertEqual(post.run(session=g), 0)
        self.assertEqual(g.calls, [])
        self.assertEqual(open(self.queue).read(), before)

    def test_posts_first_item_to_both(self):
        g = FakeGraph()
        self.assertEqual(post.run(session=g), 0)
        paths = [c[1] for c in g.calls]
        self.assertEqual(paths, ["222/media", "container1", "container1", "222/media_publish", "111/photos"])
        first = self.load()[0]
        self.assertEqual(first["posted"]["instagram"]["id"], "igmedia1")
        self.assertEqual(first["posted"]["facebook"]["id"], "page_post1")
        self.assertEqual(g.calls[0][2]["image_url"], "https://example.com/images/kit-01-launch.jpg")
        self.assertEqual(self.load()[1]["posted"], {})

    def test_second_run_moves_to_next_item(self):
        post.run(session=FakeGraph())
        g = FakeGraph()
        post.run(session=g)
        self.assertEqual(g.calls[0][2]["image_url"], "https://example.com/images/barber-post2.jpg")

    def test_failure_on_one_platform_keeps_other_and_retries_later(self):
        g = FakeGraph(fail_on="/photos")
        self.assertEqual(post.run(session=g), 1)
        first = self.load()[0]
        self.assertIn("instagram", first["posted"])
        self.assertNotIn("facebook", first["posted"])
        self.assertIn("Invalid OAuth", first["errors"]["facebook"]["message"])
        g2 = FakeGraph()
        self.assertEqual(post.run(session=g2), 0)
        self.assertEqual([c[1] for c in g2.calls], ["111/photos"])  # only the missing platform is retried
        self.assertNotIn("facebook", self.load()[0].get("errors", {}))

    def test_instagram_processing_error_is_reported(self):
        g = FakeGraph(statuses=("ERROR",))
        self.assertEqual(post.run(session=g), 1)
        self.assertIn("could not process", self.load()[0]["errors"]["instagram"]["message"])

    def test_only_one_platform(self):
        os.environ["ONLY"] = "facebook"
        g = FakeGraph()
        post.run(session=g)
        self.assertEqual([c[1] for c in g.calls], ["111/photos"])

    def test_empty_queue(self):
        data = json.load(open(self.queue))
        for p in data["posts"]:
            p["posted"] = {"instagram": {"id": "x"}, "facebook": {"id": "y"}}
        json.dump(data, open(self.queue, "w"))
        g = FakeGraph()
        self.assertEqual(post.run(session=g), 0)
        self.assertEqual(g.calls, [])

    def test_image_url_from_github(self):
        os.environ["IMAGE_BASE_URL"] = ""
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "fadekit/fadekit-autopost", "GITHUB_REF_NAME": "main"}):
            self.assertEqual(post.image_url({"image": "a.jpg"}),
                             "https://raw.githubusercontent.com/fadekit/fadekit-autopost/main/images/a.jpg")


class ReelTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "reels"))
        with open(os.path.join(self.dir, "reels", "r1.mp4"), "wb") as f:
            f.write(b"x" * 4096)
        self.queue = os.path.join(self.dir, "queue.json")
        with open(self.queue, "w") as f:
            json.dump({"posts": [{"id": "r1", "video": "reels/r1.mp4", "caption_ig": "ig cap", "caption_fb": "fb cap",
                                  "platforms": ["instagram", "facebook"], "posted": {}}]}, f)
        self.env = mock.patch.dict(os.environ, {"META_PAGE_TOKEN": "tok", "FB_PAGE_ID": "111", "IG_USER_ID": "222",
                                               "IMAGE_BASE_URL": "", "GRAPH_VERSION": "v26.0", "DRY_RUN": "0", "ONLY": ""})
        self.env.start()
        self.q = mock.patch.object(post, "QUEUE", self.queue); self.q.start()
        self.sleep = mock.patch.object(post.time, "sleep"); self.sleep.start()

    def tearDown(self):
        self.env.stop(); self.q.stop(); self.sleep.stop(); shutil.rmtree(self.dir)

    def test_reel_goes_to_both_by_upload(self):
        g = FakeGraph()
        self.assertEqual(post.run(session=g), 0)
        posted = json.load(open(self.queue))["posts"][0]["posted"]
        self.assertEqual(posted["instagram"]["id"], "igmedia1")
        self.assertEqual(posted["facebook"]["id"], "vid9")
        ig_create = [c for c in g.calls if c[1] == "222/media"][0][2]
        self.assertEqual(ig_create["media_type"], "REELS")
        self.assertEqual(ig_create["upload_type"], "resumable")
        uploads = [c for c in g.calls if c[1].startswith("RUPLOAD")]
        self.assertEqual([u[1] for u in uploads], ["RUPLOAD ig-api-upload/v26.0/container1", "RUPLOAD video-upload/v26.0/vid9"])
        self.assertTrue(all(u[2]["bytes"] == 4096 and u[2]["Authorization"] == "OAuth tok" for u in uploads))
        finish = [c for c in g.calls if c[1] == "111/video_reels" and c[2].get("upload_phase") == "finish"][0][2]
        self.assertEqual(finish["description"], "fb cap")

    def test_missing_video_file_fails_cleanly(self):
        os.remove(os.path.join(self.dir, "reels", "r1.mp4"))
        self.assertEqual(post.run(session=FakeGraph()), 1)
        errs = json.load(open(self.queue))["posts"][0]["errors"]
        self.assertIn("not in the repo", errs["instagram"]["message"])

    def test_dry_run_mentions_video(self):
        os.environ["DRY_RUN"] = "1"
        g = FakeGraph()
        self.assertEqual(post.run(session=g), 0)
        self.assertEqual(g.calls, [])


if __name__ == "__main__":
    unittest.main()