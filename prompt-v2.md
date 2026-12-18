# Curio — one-evening MVP

Build me a mobile web app that replaces doomscrolling with short educational videos. The experience: open it on my iPhone, choose a topic, watch a real video, scroll to the next one. Build the simplest working version today.

## Scope

- YouTube only for now. Reels and TikTok can wait.
- Automatically discover videos for ITSM, AgriTech, software engineering, AI, entrepreneurship and e-commerce. Start with ITSM and AgriTech if time is limited.
- Prefer 15–180-second videos. English and French first.
- A vertical scroll-snap feed with an embedded player, title, creator, topic, bookmark and skip. Keep the original YouTube player and branding unobstructed; place app controls outside it.
- A Refresh button retrieves new videos. Skip hides the video; bookmarks persist locally. No recommendation algorithm yet.
- Make the app usable in iPhone Safari on the same trusted Wi-Fi network as my Mac.

## Concrete implementation

Use one small server and a simple responsive frontend. Reuse the existing stack if there is one; otherwise use Python Flask and vanilla HTML/CSS/JS. No separate frontend build, database, accounts, AI, PWA service worker, or deployment pipeline. Local storage is sufficient for personal preferences and bookmarks.

Use the YouTube Data API v3 with a server-side API key. Ask me for a key if missing; never commit it.

1. Call search.list with topic-specific queries (e.g. "ITIL incident management explained", "drip irrigation DIY", "vertical farming experiment"), type=video, videoDuration=short, videoEmbeddable=true and videoSyndicated=true.
2. Batch video IDs through videos.list with snippet, contentDetails and status. Filter to 15–180 seconds, embeddable, and deduplicate by video ID. The duration filter alone does not guarantee vertical format or Shorts. Use verified metadata, not fabricated tags.
3. Cache results temporarily to limit API calls. Respect provider quota and data refresh/storage policies. Use the official IFrame Player API with playsinline=1; pause off-screen players. Use tap-to-play if Safari blocks autoplay. Keep unavailable videos out of the feed.

Official references:
- https://developers.google.com/youtube/data/reference/rest/v3/search/list
- https://developers.google.com/youtube/data/reference/rest/v3/videos
- https://developers.google.com/youtube/iframe_api_reference
- https://developers.google.com/youtube/terms/required-minimum-functionality

Use only permitted access and official embeds. Do not download or rehost videos.

## Definition of done

With an API key, automatically retrieve at least 20 relevant, playable candidates across the first two topics (or report the actual shortfall). No manually pasted URLs should be necessary to populate the feed. Verify playback of several results, filtering, skipping, bookmarks, and mobile layout. Give me one startup command and the local-network URL instructions. If real discovery or playback is blocked, show me the precise blocker; do not substitute a bookmark manager and call it finished.

**Timebox: one evening (3 hours).** Prove that discovery and playback work before polishing the interface. Build now, not a roadmap. Include a short README with the setup and actual test results; postpone everything else.
