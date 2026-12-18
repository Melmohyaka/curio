# Curio

A small web app for your phone: pick a topic, watch a short educational YouTube video, scroll to the next one. Videos are found automatically with the YouTube Data API v3 and played with the official YouTube IFrame player. Nothing is downloaded or re-hosted.

Topics: ITSM, AgriTech, Software, AI, Startups, E-commerce. Queries are in English and French.

## Setup

1. **Get an API key.** Go to [console.cloud.google.com](https://console.cloud.google.com), create or choose a project, then open **APIs & Services → Library**. Enable **YouTube Data API v3**. Then go to **Credentials → Create credentials → API key**, and restrict the key to YouTube Data API v3.
2. **Save the key.** In this folder, copy `.env.example` to `.env` and fill in `YOUTUBE_API_KEY=...`. Git ignores `.env`, so never commit the key.
3. **Start the server.**

   | Machine | Command |
   |---|---|
   | Mac / Linux | `./start.sh` (creates `.venv` on first run, then starts the server) |
   | Windows | `py -m pip install -r requirements.txt` once, then `py app.py` |

4. **Open it on the iPhone.** At startup the server prints addresses like this:

   ```
   On this computer:  http://localhost:8000
   On your phone:     http://192.168.1.23:8000   (same Wi-Fi)
   ```

   In iPhone Safari, open the `192.168.x.x` address while the phone is on the same Wi-Fi as the computer. Ignore `172.x` addresses: they usually belong to virtual adapters (WSL, Docker).
   - **macOS:** if the system asks *"Do you want python to accept incoming connections?"*, click **Allow**.
   - **Windows:** allow Python on **Private networks** when the firewall asks.

   The app uses port 8000, not 5000, because macOS's AirPlay Receiver already uses port 5000.

## How it works

- **Search.** The app calls `search.list` with `type=video`, `videoDuration=short`, `videoEmbeddable=true`, `videoSyndicated=true`, `relevanceLanguage` set to en or fr, and `regionCode`. The queries for each topic are in `topics.py`.
- **Verify.** Every result is batched through `videos.list` with `snippet`, `contentDetails`, `status` and `player`, 50 IDs per call. A video is kept only if all of these are true:
  - public and processed
  - `embeddable`
  - not live or upcoming
  - not age-restricted
  - not made for kids (such embeds would require turning tracking off)
  - playable in `REGION_CODE`
  - **15 to 180 seconds** long
  - declared language is en or fr (videos with no declared language are kept)
  - title, description or tags match the topic's keywords

  Duplicate video IDs are removed.
- **No invented metadata.**
  - A language badge appears only if the uploader declared the language.
  - "Vertical" is known only from `player.embedWidth`/`embedHeight`, the real aspect ratio YouTube returns. The player is sized to match it.
  - Nothing is labelled a "Short": the API has no field for that.
- **Quota.**
  - The first time a topic opens, the app runs 4 searches (2 English, 2 French). It keeps searching, up to 8 in total, until it has at least 12 videos. Each **Refresh** runs 2 more searches, using the next query or the next result page.
  - Searches are the expensive call: about 100 per day on the default quota. The app counts them and stops at `DAILY_SEARCH_LIMIT` (90). `videos.list` costs 1 unit per 50 videos.
- **Cache.** Results are stored in `cache/store.json`.
  - Search results expire after `CACHE_TTL_HOURS` (default 24 h).
  - After that, pooled videos are checked again with `videos.list`.
  - Nothing is kept longer than 30 days, the limit in YouTube Developer Policies III.E.4.
- **Player.**
  - It uses the official IFrame API with `playsinline=1`.
  - Only the visible card plays (at least 60% on screen). Cards that scroll away are paused.
  - At most 3 players exist at any time.
  - If autoplay is blocked (normal on iPhone Safari), "Tap the video to play" appears under the player, and you tap YouTube's own play button.
  - Nothing ever covers the player. The buttons sit below it.
  - If the player reports an error (100, 101, 150 and similar), the video is removed from the feed and from the server's pool.
- **On the phone.**
  - **Skip** hides a video for good.
  - **Save** stores only the video ID in `localStorage`. The ★ Saved tab fetches fresh metadata, and drops videos that are no longer available.

## Test results (2026-12-18)

| Check | Result |
|---|---|
| **Real discovery** (`py check.py`, ITSM + AgriTech, 8 searches) | **230 playable videos** (target 20). ITSM: 99 (69 EN, 30 FR; 53 horizontal, 45 vertical, 1 square). AgriTech: 131 (69 EN, 62 FR; 37 horizontal, 93 vertical, 1 square). Rejected: too long 67, too short 39, duplicates 41, other language 13, made for kids 9, off topic 1. Quota used: 8 searches + 8 `videos.list` calls ≈ 808 units. |
| **Playback and UI** (headless Chrome at iPhone size 390×844, touch, real API data) | **20/20 checks pass.** 5 real videos played, with the position advancing: 3 ITSM, 2 AgriTech. The first needed a tap (autoplay blocked before any user gesture); the rest autoplayed after it. Scrolling pauses a playing video. Skip removes a card, and it stays gone after reload. Save persists after reload and appears in ★ Saved with fresh metadata. Player 366×206 (≥ 200×200), fully on screen, nothing overlapping it. Never more than 3 players alive. No JavaScript errors or 404s. |
| Offline unit tests (`py -m unittest discover -s tests -v`) | **14/14 pass.** They cover duration parsing; all filters; aspect ratio never guessed; deduplication; cache reuse without new API calls; quota errors; the local search budget; no quota counted when the key is missing. |
| Bugs found and fixed while testing | (1) Without a key, the quota counter counted searches that were never sent. (2) A missing favicon caused 404s. |
| **Not tested** | A real iPhone in Safari: the headless run emulates its size and touch, not Safari itself. `start.sh` on a Mac (this machine runs Windows). The Refresh button against the live API (its logic is covered by the offline tests). |

Note: headless Chrome with emulated 2× pixel density draws YouTube iframes at a quarter of their size. That is an emulation artifact; at 1× the player fills its box.

### Re-running the checks

1. Run `py check.py` (`python3 check.py` on Mac). It prints the number of playable videos, why the others were rejected, sample titles and the quota used.
2. On the iPhone, check that:
   - videos play (tap the first one)
   - scrolling pauses the previous video
   - Skip removes a video, and Save keeps it in ★ Saved after reload
   - Refresh adds new videos

## Files

```
app.py          Flask server and JSON API (/api/topics, /api/feed, /api/refresh, /api/videos, /api/unavailable, /api/status)
discovery.py    search.list → videos.list → filters → cache, quota counting
topics.py       topics, search queries, topic keywords
check.py        real discovery report for the command line
static/         index.html, style.css, app.js (no build step)
tests/          offline unit tests
```
