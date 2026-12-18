"""Offline tests for the discovery pipeline (no network, fake YouTube responses)."""
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery import (Discovery, QuotaExceeded, evaluate, initial_queue, interleave,  # noqa: E402
                       is_on_topic, parse_duration)


def item(vid="aaaaaaaaaaa", duration="PT1M", title="ITIL incident management explained", **over):
    it = {
        "id": vid,
        "snippet": {"title": title, "channelTitle": "Chan", "channelId": "UC1", "description": "",
                    "liveBroadcastContent": "none", "thumbnails": {"high": {"url": "https://i.ytimg.com/x.jpg"}}},
        "contentDetails": {"duration": duration, "contentRating": {}},
        "status": {"privacyStatus": "public", "uploadStatus": "processed", "embeddable": True, "madeForKids": False},
        "player": {"embedWidth": "405", "embedHeight": "720"},
    }
    for path, value in over.items():
        section, key = path.split("__")
        it[section][key] = value
    return it


class PureHelpers(unittest.TestCase):
    def test_parse_duration(self):
        self.assertEqual(parse_duration("PT45S"), 45)
        self.assertEqual(parse_duration("PT1M5S"), 65)
        self.assertEqual(parse_duration("PT3M"), 180)
        self.assertEqual(parse_duration("PT1H"), 3600)
        self.assertEqual(parse_duration("P1DT1S"), 86401)
        self.assertEqual(parse_duration("P0D"), 0)  # what live streams report
        self.assertIsNone(parse_duration("PT"))
        self.assertIsNone(parse_duration(""))
        self.assertIsNone(parse_duration("garbage"))

    def test_topic_keywords_use_accent_insensitive_matching(self):
        self.assertTrue(is_on_topic("agritech", "Irrigation goutte à goutte"))
        self.assertTrue(is_on_topic("agritech", "Récolte de tomates"))
        self.assertTrue(is_on_topic("itsm", "Gestion des problèmes ITIL"))
        self.assertFalse(is_on_topic("itsm", "Funny cat compilation"))
        self.assertTrue(is_on_topic("ai", "What is AI?"))
        self.assertFalse(is_on_topic("ai", "I said hello"))  # 'ai' must be a whole word

    def test_interleave_and_queue(self):
        self.assertEqual(interleave([[1, 2, 3], ["a"]]), [1, "a", 2, 3])
        q = initial_queue("itsm")
        self.assertEqual([e[1] for e in q[:4]], ["en", "fr", "en", "fr"])
        self.assertTrue(all(e[2] is None for e in q))


class Evaluate(unittest.TestCase):
    def ok(self, it, region="FR"):
        video, reason = evaluate(it, "itsm", region)
        self.assertIsNone(reason, reason)
        return video

    def rejected(self, it, expected, region="FR"):
        video, reason = evaluate(it, "itsm", region)
        self.assertIsNone(video)
        self.assertEqual(reason, expected)

    def test_accepts_valid_vertical_video(self):
        v = self.ok(item())
        self.assertEqual(v["durationSec"], 60)
        self.assertEqual(v["orientation"], "vertical")
        self.assertAlmostEqual(v["aspect"], 0.5625)
        self.assertIsNone(v["lang"])  # language not declared -> not invented

    def test_duration_bounds(self):
        self.ok(item(duration="PT15S"))
        self.ok(item(duration="PT3M"))
        self.rejected(item(duration="PT14S"), "too_short")
        self.rejected(item(duration="PT3M1S"), "too_long")
        self.rejected(item(duration="P0D"), "too_short")
        self.rejected(item(duration=None), "no_duration")

    def test_status_filters(self):
        self.rejected(item(status__embeddable=False), "not_embeddable")
        self.rejected(item(status__privacyStatus="unlisted"), "not_public")
        self.rejected(item(status__uploadStatus="uploaded"), "not_processed")
        self.rejected(item(status__madeForKids=True), "made_for_kids")
        self.rejected(item(snippet__liveBroadcastContent="upcoming"), "live_or_upcoming")
        self.rejected(item(contentDetails__contentRating={"ytRating": "ytAgeRestricted"}), "age_restricted")

    def test_region_restrictions(self):
        self.rejected(item(contentDetails__regionRestriction={"blocked": ["FR"]}), "region_blocked")
        self.rejected(item(contentDetails__regionRestriction={"allowed": ["US"]}), "region_blocked")
        self.rejected(item(contentDetails__regionRestriction={"allowed": []}), "region_blocked")
        self.ok(item(contentDetails__regionRestriction={"allowed": ["FR", "US"]}))
        self.ok(item(contentDetails__regionRestriction={"blocked": ["US"]}))

    def test_language_and_topic(self):
        self.ok(item(snippet__defaultAudioLanguage="fr-FR"))
        self.rejected(item(snippet__defaultAudioLanguage="hi"), "other_language")
        self.rejected(item(title="My vlog in Paris"), "off_topic")
        self.assertIsNone(evaluate(item(title="My vlog"), "itsm", "FR", check_topic=False)[1])

    def test_unknown_aspect_ratio_is_not_guessed(self):
        it = item()
        del it["player"]
        v = self.ok(it)
        self.assertIsNone(v["aspect"])
        self.assertIsNone(v["orientation"])


class FakeYouTube:
    """Answers search.list / videos.list URLs from canned data and records calls."""

    def __init__(self, search_pages, videos, quota_after=None):
        self.search_pages = search_pages  # query -> list of ids
        self.videos = videos              # id -> item
        self.calls = []
        self.quota_after = quota_after

    def __call__(self, url):
        parsed = urllib.parse.urlparse(url)
        params = dict(urllib.parse.parse_qsl(parsed.query))
        endpoint = parsed.path.rsplit("/", 1)[-1]
        self.calls.append((endpoint, params))
        assert params["key"] == "test-key"
        if endpoint == "search":
            if self.quota_after is not None and sum(c[0] == "search" for c in self.calls) > self.quota_after:
                raise QuotaExceeded("quota")
            for flag in ("videoEmbeddable", "videoSyndicated"):
                assert params[flag] == "true"
            assert params["type"] == "video" and params["videoDuration"] == "short"
            ids = self.search_pages.get(params["q"], [])
            return {"items": [{"id": {"videoId": i}} for i in ids]}
        if endpoint == "videos":
            ids = params["id"].split(",")
            assert len(ids) <= 50
            return {"items": [self.videos[i] for i in ids if i in self.videos]}
        raise AssertionError(url)


class DiscoveryFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        q = initial_queue("itsm")
        self.q = [e[0] for e in q]
        vids = {f"vid{n:08d}": item(f"vid{n:08d}") for n in range(30)}
        vids["vid00000005"] = item("vid00000005", duration="PT10M")          # too long
        vids["vid00000006"] = item("vid00000006", status__embeddable=False)  # not embeddable
        pages = {
            self.q[0]: [f"vid{n:08d}" for n in range(0, 10)] + ["missing0001"],
            self.q[1]: [f"vid{n:08d}" for n in range(8, 18)],  # 8, 9 duplicate the first page
            self.q[2]: [f"vid{n:08d}" for n in range(18, 24)],
            self.q[3]: [f"vid{n:08d}" for n in range(24, 30)],
        }
        self.fake = FakeYouTube(pages, vids)
        self.d = Discovery("test-key", "FR", Path(self.tmp.name), fetch=self.fake)

    def tearDown(self):
        self.tmp.cleanup()

    def test_seed_filters_dedupes_and_caches(self):
        data = self.d.feed("itsm")
        ids = [v["id"] for v in data["videos"]]
        self.assertEqual(len(ids), len(set(ids)), "no duplicate video IDs")
        self.assertNotIn("vid00000005", ids)
        self.assertNotIn("vid00000006", ids)
        self.assertNotIn("missing0001", ids)
        self.assertEqual(len(ids), 28)
        self.assertEqual(data["stats"]["duplicate"], 2)
        self.assertEqual(data["stats"]["too_long"], 1)
        self.assertEqual(data["stats"]["not_embeddable"], 1)
        self.assertEqual(data["stats"]["unavailable"], 1)
        searches = sum(c[0] == "search" for c in self.fake.calls)
        self.assertEqual(searches, 4)

        # Second load is served from cache: no new API calls.
        before = len(self.fake.calls)
        again = Discovery("test-key", "FR", Path(self.tmp.name), fetch=self.fake).feed("itsm")
        self.assertEqual(len(self.fake.calls), before)
        self.assertEqual([v["id"] for v in again["videos"]], ids)

    def test_mark_dead_removes_video(self):
        self.d.feed("itsm")
        self.d.mark_dead("vid00000001")
        self.assertNotIn("vid00000001", [v["id"] for v in self.d.feed("itsm")["videos"]])

    def test_quota_error_surfaces_when_nothing_was_searched(self):
        fake = FakeYouTube({}, {}, quota_after=0)
        d = Discovery("test-key", "FR", Path(self.tmp.name) / "other", fetch=fake)
        with self.assertRaises(QuotaExceeded):
            d.feed("agritech")

    def test_missing_key_does_not_count_quota(self):
        from discovery import MissingKey
        d = Discovery("", "FR", Path(self.tmp.name) / "nokey", fetch=self.fake)
        with self.assertRaises(MissingKey):
            d.feed("itsm")
        self.assertEqual(d.quota()["searchCalls"], 0)
        self.assertEqual(self.fake.calls, [])

    def test_local_search_budget(self):
        d = Discovery("test-key", "FR", Path(self.tmp.name) / "budget", daily_search_limit=1, fetch=self.fake)
        d.discover("itsm", 1)
        with self.assertRaises(QuotaExceeded):
            d.discover("itsm", 1)


if __name__ == "__main__":
    unittest.main()
