"""YouTube discovery: search.list -> videos.list -> filter -> short-lived cache.

Everything shown in the feed comes from verified videos.list metadata:
public, processed, embeddable, not live, not age-restricted, not made for kids,
playable in the configured region, 15-180 s long, and on-topic.
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from topics import TOPICS

API_BASE = "https://www.googleapis.com/youtube/v3"
MIN_SECONDS = 15
MAX_SECONDS = 180
ALLOWED_LANGS = {"en", "fr"}

# Quota accounting. Google's quota table has listed search.list both as
# 100 units and as "1 per call, 100 calls per day"; both mean roughly
# 100 searches a day, so the app counts search calls and caps them locally.
SEARCH_UNITS = 100
VIDEOS_UNITS = 1

SEED_SEARCHES = 4        # first load of a topic: 2 English + 2 French queries
SEED_MAX_SEARCHES = 8    # keep searching on first load until MIN_POOL is met
REFRESH_SEARCHES = 2     # each Refresh press
MIN_POOL = 12
DAY = 86400
POLICY_MAX_AGE = 30 * DAY  # YouTube Developer Policies III.E.4: never keep API data > 30 days


class MissingKey(Exception):
    pass


class QuotaExceeded(Exception):
    pass


class ApiError(Exception):
    def __init__(self, status: int, reason: str, message: str):
        super().__init__(message)
        self.status = status
        self.reason = reason
        self.message = message


# --------------------------------------------------------------------------- #
# Pure helpers (unit-tested)
# --------------------------------------------------------------------------- #

_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_duration(value: str | None) -> int | None:
    """ISO 8601 duration from contentDetails.duration -> seconds (None if unparseable)."""
    if not value or value in ("P", "PT"):
        return None
    m = _DURATION.match(value)
    if not m:
        return None
    d, h, mi, s = (int(g or 0) for g in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


_PATTERNS = {tid: [re.compile(k) for k in t["keywords"]] for tid, t in TOPICS.items()}


def is_on_topic(topic_id: str, *texts: str) -> bool:
    blob = normalize(" ".join(t for t in texts if t))
    return any(p.search(blob) for p in _PATTERNS[topic_id])


def language_of(snippet: dict) -> str | None:
    """Language declared by the uploader (audio first, then metadata). None if not declared."""
    for key in ("defaultAudioLanguage", "defaultLanguage"):
        code = (snippet.get(key) or "").split("-")[0].lower()
        if code and code not in ("zxx", "und", "mul"):
            return code
    return None


def evaluate(item: dict, topic_id: str | None, region: str | None, check_topic: bool = True):
    """Return (video, None) if the videos.list item may be shown, else (None, reason)."""
    snippet = item.get("snippet") or {}
    details = item.get("contentDetails") or {}
    status = item.get("status") or {}

    if status.get("privacyStatus") != "public":
        return None, "not_public"
    if status.get("uploadStatus") != "processed":
        return None, "not_processed"
    if status.get("embeddable") is not True:
        return None, "not_embeddable"
    if snippet.get("liveBroadcastContent", "none") != "none":
        return None, "live_or_upcoming"
    if (details.get("contentRating") or {}).get("ytRating") == "ytAgeRestricted":
        return None, "age_restricted"
    if status.get("madeForKids") is True:
        return None, "made_for_kids"

    restriction = details.get("regionRestriction") or {}
    if "allowed" in restriction and (not restriction["allowed"] or (region and region not in restriction["allowed"])):
        return None, "region_blocked"
    if region and region in restriction.get("blocked", []):
        return None, "region_blocked"

    seconds = parse_duration(details.get("duration"))
    if seconds is None:
        return None, "no_duration"
    if seconds < MIN_SECONDS:
        return None, "too_short"
    if seconds > MAX_SECONDS:
        return None, "too_long"

    lang = language_of(snippet)
    if lang and lang not in ALLOWED_LANGS:
        return None, "other_language"

    if check_topic and topic_id and not is_on_topic(
        topic_id, snippet.get("title", ""), snippet.get("description", ""), " ".join(snippet.get("tags") or [])
    ):
        return None, "off_topic"

    player = item.get("player") or {}
    try:
        aspect = round(int(player["embedWidth"]) / int(player["embedHeight"]), 4)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        aspect = None
    orientation = None
    if aspect:
        orientation = "vertical" if aspect < 0.9 else "square" if aspect <= 1.1 else "horizontal"

    thumbs = snippet.get("thumbnails") or {}
    thumb = next((thumbs[k]["url"] for k in ("high", "medium", "default") if k in thumbs), None)

    return {
        "id": item["id"],
        "title": snippet.get("title", ""),
        "channel": snippet.get("channelTitle", ""),
        "channelId": snippet.get("channelId", ""),
        "publishedAt": snippet.get("publishedAt"),
        "durationSec": seconds,
        "lang": lang,
        "aspect": aspect,
        "orientation": orientation,
        "thumbnail": thumb,
        "topic": topic_id,
    }, None


def interleave(groups: list[list]) -> list:
    """Round-robin merge: [[a1,a2],[b1]] -> [a1,b1,a2]."""
    out, i = [], 0
    while any(i < len(g) for g in groups):
        out.extend(g[i] for g in groups if i < len(g))
        i += 1
    return out


def initial_queue(topic_id: str) -> list:
    q = TOPICS[topic_id]["queries"]
    return interleave([[[text, lang, None] for text in q.get(lang, [])] for lang in ("en", "fr")])


# --------------------------------------------------------------------------- #
# Discovery service
# --------------------------------------------------------------------------- #

def _http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "curio-local/0.1"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


class Discovery:
    def __init__(self, api_key: str, region: str | None, cache_dir: Path, ttl_hours: float = 24,
                 daily_search_limit: int = 90, fetch=_http_get_json):
        self.api_key = (api_key or "").strip()
        self.region = (region or "").strip().upper() or None
        self.ttl = ttl_hours * 3600
        self.daily_search_limit = daily_search_limit
        self.fetch = fetch
        self.lock = threading.RLock()
        self.path = Path(cache_dir) / "store.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lookup_cache: dict[str, tuple[float, dict | None]] = {}
        self.state = self._load()

    # ---- persistence -------------------------------------------------------

    def _load(self) -> dict:
        state = {"topics": {}, "searchCache": {}, "dead": {}, "ledger": {}}
        if self.path.exists():
            try:
                state.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                pass
        now = time.time()
        state["searchCache"] = {k: v for k, v in state["searchCache"].items() if now - v["at"] < self.ttl}
        state["dead"] = {k: v for k, v in state["dead"].items() if now - v < POLICY_MAX_AGE}
        for t in state["topics"].values():
            for vid in [v for v, item in t["videos"].items() if now - item["checkedAt"] > POLICY_MAX_AGE]:
                t["videos"].pop(vid)
            t["order"] = [v for v in t["order"] if v in t["videos"]]
            t["rejected"] = {k: v for k, v in t["rejected"].items() if now - v[1] < 7 * DAY}
        return state

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    # ---- quota ledger (YouTube resets at midnight Pacific; approximated as UTC-8) ----

    def _ledger(self) -> dict:
        today = (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()
        if self.state["ledger"].get("date") != today:
            self.state["ledger"] = {"date": today, "units": 0, "searchCalls": 0, "videosCalls": 0}
        return self.state["ledger"]

    def quota(self) -> dict:
        with self.lock:
            led = dict(self._ledger())
        led["searchLimit"] = self.daily_search_limit
        return led

    # ---- raw API calls -----------------------------------------------------

    def _call(self, endpoint: str, params: dict) -> dict:
        if not self.api_key:
            raise MissingKey("YOUTUBE_API_KEY is not set")
        url = f"{API_BASE}/{endpoint}?{urllib.parse.urlencode({**params, 'key': self.api_key})}"
        try:
            return self.fetch(url)
        except urllib.error.HTTPError as e:
            reason, message = "http_error", f"HTTP {e.code}"
            try:
                err = json.loads(e.read().decode("utf-8"))["error"]
                message = err.get("message", message)
                reason = (err.get("errors") or [{}])[0].get("reason") or err.get("status") or reason
            except Exception:
                pass
            if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
                raise QuotaExceeded(message) from None
            raise ApiError(e.code, reason, message) from None
        except urllib.error.URLError as e:
            raise ApiError(0, "network", f"Cannot reach the YouTube API: {e.reason}") from None

    def search(self, query: str, lang: str, page_token: str | None = None) -> tuple[list[str], str | None]:
        key = json.dumps([query, lang, page_token, self.region])
        hit = self.state["searchCache"].get(key)
        if hit and time.time() - hit["at"] < self.ttl:
            return hit["ids"], hit["next"]
        if not self.api_key:  # check before counting quota: no request is sent without a key
            raise MissingKey("YOUTUBE_API_KEY is not set")
        led = self._ledger()
        if led["searchCalls"] >= self.daily_search_limit:
            raise QuotaExceeded(f"Local daily search budget reached ({self.daily_search_limit} searches).")
        params = {
            "part": "snippet", "q": query, "type": "video", "maxResults": 50,
            "videoDuration": "short", "videoEmbeddable": "true", "videoSyndicated": "true",
            "relevanceLanguage": lang, "safeSearch": "moderate",
            "fields": "nextPageToken,items/id/videoId",
        }
        if self.region:
            params["regionCode"] = self.region
        if page_token:
            params["pageToken"] = page_token
        led["searchCalls"] += 1
        led["units"] += SEARCH_UNITS
        data = self._call("search", params)
        ids = [it["id"]["videoId"] for it in data.get("items", []) if (it.get("id") or {}).get("videoId")]
        nxt = data.get("nextPageToken")
        self.state["searchCache"][key] = {"at": time.time(), "ids": ids, "next": nxt}
        return ids, nxt

    def videos(self, ids: list[str]) -> list[dict]:
        if not self.api_key:
            raise MissingKey("YOUTUBE_API_KEY is not set")
        out = []
        for i in range(0, len(ids), 50):
            chunk = ids[i:i + 50]
            led = self._ledger()
            led["videosCalls"] += 1
            led["units"] += VIDEOS_UNITS
            data = self._call("videos", {
                "part": "snippet,contentDetails,status,player",
                "id": ",".join(chunk),
                "maxHeight": 720,  # makes player.embedWidth/embedHeight report the real aspect ratio
            })
            out.extend(data.get("items", []))
        return out

    # ---- topic pools -------------------------------------------------------

    def _topic(self, tid: str) -> dict:
        if tid not in TOPICS:
            raise KeyError(tid)
        t = self.state["topics"].get(tid)
        if t is None:
            t = {"videos": {}, "order": [], "queue": initial_queue(tid), "rejected": {},
                 "seeded": False, "searches": 0, "stats": {}}
            self.state["topics"][tid] = t
        return t

    def discover(self, tid: str, n_searches: int) -> tuple[list[dict], dict]:
        """Run up to n_searches new search.list calls for a topic; return (added videos, stats)."""
        with self.lock:
            t = self._topic(tid)
            stats: Counter = Counter()
            origin: dict[str, str] = {}
            fresh: list[str] = []
            popped: list = []
            appended = 0
            done = 0
            while done < n_searches and t["queue"]:
                entry = t["queue"].pop(0)
                query, lang, token = entry
                try:
                    ids, nxt = self.search(query, lang, token)
                except (QuotaExceeded, ApiError, MissingKey):
                    t["queue"].insert(0, entry)
                    if done == 0:
                        self._save()
                        raise
                    break
                popped.append(entry)
                done += 1
                t["searches"] += 1
                if nxt:
                    t["queue"].append([query, lang, nxt])
                    appended += 1
                stats["searches"] += 1
                stats["search_results"] += len(ids)
                for vid in ids:
                    if vid in origin:
                        stats["duplicate"] += 1
                    elif vid in t["videos"] or vid in t["rejected"] or vid in self.state["dead"]:
                        stats["already_known"] += 1
                    else:
                        origin[vid] = f"{lang}:{query}"
                        fresh.append(vid)

            try:
                items = {it["id"]: it for it in self.videos(fresh)} if fresh else {}
            except (QuotaExceeded, ApiError):
                # Undo the queue moves; the search results stay cached, so a retry costs no search quota.
                if appended:
                    del t["queue"][-appended:]
                t["queue"][:0] = popped
                t["searches"] -= len(popped)
                self._save()
                raise
            now = time.time()
            by_query: dict[str, list[dict]] = {}
            for vid in fresh:
                item = items.get(vid)
                video, reason = evaluate(item, tid, self.region) if item else (None, "unavailable")
                if reason:
                    stats[reason] += 1
                    t["rejected"][vid] = [reason, now]
                    continue
                video["checkedAt"] = now
                video["query"] = origin[vid]
                t["videos"][vid] = video
                by_query.setdefault(origin[vid], []).append(video)
                stats["accepted"] += 1

            added = interleave(list(by_query.values()))
            t["order"] = [v["id"] for v in added] + t["order"]
            cumulative = Counter(t["stats"])
            cumulative.update(stats)
            t["stats"] = dict(cumulative)
            self._save()
            return added, dict(stats)

    def _revalidate(self, tid: str) -> None:
        """Re-check pool entries older than the TTL with videos.list (1 unit / 50 videos)."""
        t = self._topic(tid)
        now = time.time()
        stale = [vid for vid, v in t["videos"].items() if now - v["checkedAt"] > self.ttl]
        if not stale:
            return
        try:
            items = {it["id"]: it for it in self.videos(stale)}
        except (QuotaExceeded, ApiError):
            return  # keep serving; _load() drops anything older than the 30-day policy limit
        for vid in stale:
            item = items.get(vid)
            video, reason = evaluate(item, tid, self.region, check_topic=False) if item else (None, "unavailable")
            if reason:
                t["videos"].pop(vid, None)
                t["rejected"][vid] = [reason, now]
            else:
                old = t["videos"][vid]
                video.update(checkedAt=now, query=old.get("query"))
                t["videos"][vid] = video
        t["order"] = [v for v in t["order"] if v in t["videos"]]
        self._save()

    def feed(self, tid: str) -> dict:
        with self.lock:
            t = self._topic(tid)
            stats: dict = {}
            if not t["seeded"]:
                _, stats = self.discover(tid, SEED_SEARCHES)
                while len(t["order"]) < MIN_POOL and t["searches"] < SEED_MAX_SEARCHES and t["queue"]:
                    try:
                        _, more = self.discover(tid, REFRESH_SEARCHES)
                    except (QuotaExceeded, ApiError):
                        break
                    stats = dict(Counter(stats) + Counter(more))
                t["seeded"] = True
                self._save()
            else:
                self._revalidate(tid)
            dead = self.state["dead"]
            return {
                "topic": tid,
                "videos": [t["videos"][v] for v in t["order"] if v not in dead],
                "stats": stats,
                "queueLeft": len(t["queue"]),
            }

    def refresh(self, tid: str) -> dict:
        added, stats = self.discover(tid, REFRESH_SEARCHES)
        with self.lock:
            self._topic(tid)["seeded"] = True
            data = self.feed(tid)
        data["added"] = [v["id"] for v in added]
        data["stats"] = stats
        return data

    # ---- bookmarks & unavailable videos -------------------------------------

    def lookup(self, ids: list[str]) -> dict:
        """Fresh metadata for bookmarked IDs; reports the ones no longer playable."""
        with self.lock:
            now = time.time()
            missing = [i for i in ids if i not in self._lookup_cache or now - self._lookup_cache[i][0] > 3600]
            if missing:
                items = {it["id"]: it for it in self.videos(missing)}
                for vid in missing:
                    item = items.get(vid)
                    video, _ = evaluate(item, None, self.region, check_topic=False) if item else (None, "unavailable")
                    self._lookup_cache[vid] = (now, video)
                self._save()  # persist the quota ledger
            videos, unavailable = [], []
            for vid in ids:
                video = self._lookup_cache[vid][1]
                if video and vid not in self.state["dead"]:
                    videos.append(video)
                else:
                    unavailable.append(vid)
            return {"videos": videos, "unavailable": unavailable}

    def mark_dead(self, vid: str) -> None:
        with self.lock:
            self.state["dead"][vid] = time.time()
            for t in self.state["topics"].values():
                if t["videos"].pop(vid, None):
                    t["order"] = [v for v in t["order"] if v != vid]
            self._save()

    def status(self) -> dict:
        with self.lock:
            return {
                "apiKey": bool(self.api_key),
                "region": self.region,
                "quota": self.quota(),
                "topics": {
                    tid: {"videos": len(t["order"]), "searches": t["searches"], "queueLeft": len(t["queue"]),
                          "stats": t["stats"]}
                    for tid, t in self.state["topics"].items()
                },
            }
