"""Run real discovery and print an honest report.

    python check.py                 # ITSM + AgriTech (uses the same cache as the app)
    python check.py itsm ai         # any topics
"""
import sys

from app import disc  # loads .env and builds the same Discovery instance as the server
from discovery import ApiError, MissingKey, QuotaExceeded
from topics import TOPICS

TARGET = 20


def main(topic_ids):
    if not disc.api_key:
        print("BLOCKED: YOUTUBE_API_KEY is not set (.env).")
        return 2
    total = 0
    for tid in topic_ids:
        print(f"\n=== {TOPICS[tid]['label']} ({tid}) ===")
        try:
            data = disc.feed(tid)
        except (MissingKey, QuotaExceeded, ApiError) as e:
            print(f"BLOCKED: {type(e).__name__}: {getattr(e, 'reason', '')} {e}")
            continue
        videos = data["videos"]
        total += len(videos)
        stats = disc.status()["topics"][tid]["stats"]
        print(f"playable candidates: {len(videos)}")
        print("pipeline (cumulative):", ", ".join(f"{k}={v}" for k, v in sorted(stats.items())))
        orient = {}
        langs = {}
        for v in videos:
            orient[v["orientation"] or "unknown"] = orient.get(v["orientation"] or "unknown", 0) + 1
            langs[v["lang"] or "undeclared"] = langs.get(v["lang"] or "undeclared", 0) + 1
        print("orientation:", orient, "| declared language:", langs)
        for v in videos[:8]:
            print(f"  {v['id']}  {v['durationSec']:>3}s  {v['orientation'] or '?':<10} {v['lang'] or '--'}  "
                  f"{v['title'][:70]}  [{v['channel'][:24]}]")
    q = disc.quota()
    print(f"\nTOTAL playable candidates across {', '.join(topic_ids)}: {total} (target {TARGET}) -> "
          f"{'OK' if total >= TARGET else f'SHORTFALL of {TARGET - total}'}")
    print(f"Quota today (local ledger): {q['searchCalls']} search calls, {q['videosCalls']} videos.list calls, "
          f"~{q['units']} units")
    return 0 if total >= TARGET else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["itsm", "agritech"]))
