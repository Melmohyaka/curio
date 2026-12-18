'use strict';

/* Curio front end: topic chips, a scroll-snap feed of official YouTube embeds,
   bookmarks and skips kept in localStorage. No build step. */

const feedEl = document.getElementById('feed');
const topicsEl = document.getElementById('topics');
const refreshBtn = document.getElementById('refresh');
const toastEl = document.getElementById('toast');

// ---------- local storage ----------

const store = {
  get(key, fallback) {
    try { return JSON.parse(localStorage.getItem('curio:' + key)) ?? fallback; } catch { return fallback; }
  },
  set(key, value) { localStorage.setItem('curio:' + key, JSON.stringify(value)); },
};

const skipped = new Set(store.get('skipped', []));
const unplayable = new Set(store.get('unplayable', []));
let bookmarks = store.get('bookmarks', {}); // id -> { topic, savedAt }
let topics = [];
let current = store.get('topic', 'itsm');
let renderToken = 0;
let activeId = null;
let hintTimer = null;
const players = new Map(); // id -> { player, ready }

// ---------- helpers ----------

function toast(text, ms = 2600) {
  toastEl.textContent = text;
  toastEl.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { toastEl.hidden = true; }, ms);
}

function safe(fn) { try { return fn(); } catch { return undefined; } }

function fmtDuration(sec) {
  const m = Math.floor(sec / 60), s = String(sec % 60).padStart(2, '0');
  return `${m}:${s}`;
}

function topicLabel(id) { return topics.find(t => t.id === id)?.label ?? ''; }

function cardEl(id) { return feedEl.querySelector(`.card[data-id="${id}"]`); }

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, ...options });
  let body = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const err = new Error(body?.message || `Server error ${res.status}`);
    err.code = body?.error;
    throw err;
  }
  return body;
}

// ---------- YouTube IFrame Player API ----------

const ytReady = new Promise((resolve) => {
  window.onYouTubeIframeAPIReady = () => resolve(window.YT);
  const s = document.createElement('script');
  s.src = 'https://www.youtube.com/iframe_api';
  s.onerror = () => toast('Could not load the YouTube player. Check the internet connection.', 6000);
  document.head.appendChild(s);
});

async function ensurePlayer(card) {
  const id = card.dataset.id;
  if (players.has(id)) return;
  const entry = { player: null, ready: false };
  players.set(id, entry);
  const YT = await ytReady;
  if (players.get(id) !== entry) return; // destroyed while the API was loading
  const mount = document.createElement('div');
  card.querySelector('.slot').appendChild(mount);
  entry.player = new YT.Player(mount, {
    videoId: id,
    width: '100%',
    height: '100%',
    playerVars: { playsinline: 1, rel: 0, origin: location.origin },
    events: {
      onReady: () => {
        entry.ready = true;
        card.classList.add('has-player');
        if (activeId === id) play(id);
      },
      onStateChange: (ev) => {
        const S = YT.PlayerState;
        if (ev.data === S.PLAYING || ev.data === S.BUFFERING) {
          card.querySelector('.hint').hidden = true;
          if (activeId !== id) safe(() => ev.target.pauseVideo()); // only one player plays at a time
        }
      },
      onError: (ev) => onPlayerError(id, ev.data),
    },
  });
  window.__curioPlayers = players; // handy for debugging from the console
}

function destroyPlayer(id) {
  const entry = players.get(id);
  players.delete(id);
  if (entry?.player) safe(() => entry.player.destroy());
  const card = cardEl(id);
  if (card) {
    card.classList.remove('has-player');
    card.querySelector('.slot').replaceChildren();
  }
}

function destroyAllPlayers() {
  for (const id of [...players.keys()]) destroyPlayer(id);
}

function play(id) {
  const entry = players.get(id);
  if (!entry?.ready) return;
  safe(() => entry.player.playVideo());
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => {
    if (activeId !== id) return;
    const state = safe(() => entry.player.getPlayerState());
    // Autoplay blocked (typical on iPhone Safari): ask for a tap on YouTube's own play button.
    if (state !== 1 && state !== 3) cardEl(id)?.querySelector('.hint')?.removeAttribute('hidden');
  }, 1500);
}

function onPlayerError(id, code) {
  if (code === 153) {
    toast('YouTube rejected the embed (error 153: missing Referer header).', 6000);
    return;
  }
  // 2 invalid id, 5 HTML5 error, 100 removed/private, 101/150 embedding disabled by owner.
  unplayable.add(id);
  store.set('unplayable', [...unplayable]);
  if (code !== 5) {
    api('/api/unavailable', { method: 'POST', body: JSON.stringify({ id, code }) }).catch(() => {});
  }
  toast(`Video unavailable (error ${code}). Removed from your feed.`);
  removeCard(id);
}

// ---------- active card / visibility ----------

const observer = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (e.isIntersecting && e.intersectionRatio >= 0.6) {
      activate(e.target);
    } else if (e.target.dataset.id) {
      // Off-screen (or mostly off-screen): pause.
      const p = players.get(e.target.dataset.id);
      if (p?.ready) safe(() => p.player.pauseVideo());
    }
  }
}, { root: feedEl, threshold: [0, 0.6] });

function activate(card) {
  const id = card.dataset.id || null;
  if (id === activeId) return;
  activeId = id;
  clearTimeout(hintTimer);
  for (const [pid, p] of players) if (pid !== id && p.ready) safe(() => p.player.pauseVideo());

  const cards = [...feedEl.querySelectorAll('.card[data-id]')];
  let idx = cards.indexOf(card);
  if (idx < 0) idx = cards.length - 1; // end card: keep the last video warm
  const keep = new Set(cards.slice(Math.max(0, idx - 1), idx + 2).map(c => c.dataset.id));
  for (const pid of [...players.keys()]) if (!keep.has(pid)) destroyPlayer(pid);
  for (const c of cards) if (keep.has(c.dataset.id)) ensurePlayer(c);
  if (id) play(id);
}

function removeCard(id) {
  const card = cardEl(id);
  if (!card) return;
  const wasActive = activeId === id;
  observer.unobserve(card);
  destroyPlayer(id);
  const next = card.nextElementSibling;
  card.remove();
  if (wasActive) {
    activeId = null;
    if (next) {
      next.scrollIntoView({ block: 'start' });
      activate(next);
    }
  }
}

// ---------- rendering ----------

function cardFor(v) {
  const card = document.createElement('section');
  card.className = 'card';
  card.dataset.id = v.id;
  card.dataset.topic = v.topic || '';
  const lang = v.lang ? ` · ${v.lang.toUpperCase()}` : '';
  card.innerHTML = `
    <div class="stage">
      <div class="player-box" style="--ar:${v.aspect || 16 / 9}">
        <img class="thumb" alt="" loading="lazy" decoding="async">
        <div class="slot"></div>
      </div>
    </div>
    <div class="meta">
      <h2 class="title"></h2>
      <p class="sub"><span class="channel"></span> · ${fmtDuration(v.durationSec)}${lang} · <span class="tag"></span></p>
      <p class="hint" hidden>Tap the video to play.</p>
      <div class="actions">
        <button class="btn save" type="button" aria-pressed="false">Save</button>
        <button class="btn skip" type="button">Skip</button>
        <a class="btn yt" target="_blank" rel="noopener">YouTube ↗</a>
      </div>
    </div>`;
  card.querySelector('.thumb').src = v.thumbnail || '';
  card.querySelector('.title').textContent = v.title;
  card.querySelector('.channel').textContent = v.channel;
  card.querySelector('.tag').textContent = topicLabel(v.topic);
  card.querySelector('.yt').href = `https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`;
  setSaveButton(card, Boolean(bookmarks[v.id]));
  return card;
}

function setSaveButton(card, saved) {
  const btn = card.querySelector('.save');
  btn.setAttribute('aria-pressed', String(saved));
  btn.textContent = saved ? '★ Saved' : '☆ Save';
}

function message(html) {
  destroyAllPlayers();
  activeId = null;
  feedEl.innerHTML = `<div class="message">${html}</div>`;
}

function endCard(count) {
  const el = document.createElement('div');
  el.className = 'card message';
  el.innerHTML = current === 'saved'
    ? `<h2>${count ? 'End of your saved videos' : 'No saved videos yet'}</h2><p>Tap ☆ Save on any video to keep it here.</p>`
    : `<h2>You're all caught up</h2>
       <p>${count} video${count === 1 ? '' : 's'} in ${topicLabel(current)}.</p>
       <button class="btn" type="button" data-action="refresh">Find new videos</button>
       <p class="quota"></p>`;
  return el;
}

function render(videos, quota) {
  destroyAllPlayers();
  observer.disconnect();
  activeId = null;
  feedEl.replaceChildren();
  feedEl.scrollTop = 0;
  for (const v of videos) feedEl.appendChild(cardFor(v));
  const end = endCard(videos.length);
  if (quota) {
    const q = end.querySelector('.quota');
    if (q) q.textContent = `YouTube searches today: ${quota.searchCalls} / ${quota.searchLimit}`;
  }
  feedEl.appendChild(end);
  for (const c of feedEl.children) observer.observe(c);
}

function renderTopics() {
  const savedCount = Object.keys(bookmarks).length;
  topicsEl.replaceChildren(...[...topics, { id: 'saved', label: `★ Saved${savedCount ? ` (${savedCount})` : ''}` }].map(t => {
    const b = document.createElement('button');
    b.className = 'chip';
    b.type = 'button';
    b.dataset.topic = t.id;
    b.textContent = t.label;
    b.setAttribute('aria-pressed', String(t.id === current));
    return b;
  }));
  refreshBtn.hidden = current === 'saved';
}

function showError(err) {
  if (err.code === 'missing_api_key') {
    message(`<h2>YouTube API key needed</h2>
      <p>Create a <code>.env</code> file next to <code>app.py</code> containing</p>
      <p><code>YOUTUBE_API_KEY=your-key</code></p>
      <p>then restart the server. See the README for how to get a key.</p>`);
  } else if (err.code === 'quota_exceeded') {
    message(`<h2>Daily YouTube quota used up</h2><p>${escapeHtml(err.message)}</p><p>Already-found videos stay available; try again after midnight Pacific time.</p>`);
  } else {
    message(`<h2>Something went wrong</h2><p>${escapeHtml(err.message)}</p>
      <button class="btn" type="button" data-action="retry">Try again</button>`);
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// ---------- data loading ----------

const visible = v => !skipped.has(v.id) && !unplayable.has(v.id);

async function loadTopic(id) {
  current = id;
  store.set('topic', id);
  renderTopics();
  const token = ++renderToken;
  message(`<div class="spinner"></div><p>${id === 'saved' ? 'Loading saved videos…' : `Finding ${escapeHtml(topicLabel(id))} videos…`}</p>`);
  try {
    if (id === 'saved') {
      const videos = await loadSaved();
      if (token === renderToken) render(videos);
    } else {
      const data = await api(`/api/feed?topic=${encodeURIComponent(id)}`);
      if (token === renderToken) render(data.videos.filter(visible), data.quota);
    }
  } catch (err) {
    if (token === renderToken) showError(err);
  }
}

async function loadSaved() {
  const ids = Object.entries(bookmarks).sort((a, b) => b[1].savedAt - a[1].savedAt).map(([id]) => id);
  if (!ids.length) return [];
  // Metadata is fetched fresh from YouTube (only IDs are stored locally).
  const data = await api(`/api/videos?ids=${ids.join(',')}`);
  const byId = Object.fromEntries(data.videos.map(v => [v.id, v]));
  if (data.unavailable.length) toast(`${data.unavailable.length} saved video(s) are no longer available on YouTube.`);
  return ids.filter(id => byId[id] && !unplayable.has(id)).map(id => ({ ...byId[id], topic: bookmarks[id].topic }));
}

async function refresh() {
  if (current === 'saved') return;
  const token = ++renderToken;
  refreshBtn.setAttribute('aria-busy', 'true');
  refreshBtn.textContent = 'Searching…';
  try {
    const data = await api(`/api/refresh?topic=${encodeURIComponent(current)}`, { method: 'POST' });
    if (token !== renderToken) return;
    const added = new Set(data.added);
    const videos = data.videos.filter(visible);
    // New videos first, then the rest of the pool.
    render([...videos.filter(v => added.has(v.id)), ...videos.filter(v => !added.has(v.id))], data.quota);
    toast(added.size ? `${added.size} new video${added.size === 1 ? '' : 's'}` : 'No new videos this time. Try again later.');
  } catch (err) {
    if (err.code === 'missing_api_key') showError(err);
    else toast(err.message, 6000);
  } finally {
    refreshBtn.removeAttribute('aria-busy');
    refreshBtn.textContent = 'Refresh';
  }
}

// ---------- events ----------

topicsEl.addEventListener('click', (e) => {
  const chip = e.target.closest('.chip');
  if (chip) loadTopic(chip.dataset.topic);
});

refreshBtn.addEventListener('click', refresh);

feedEl.addEventListener('click', (e) => {
  const action = e.target.closest('[data-action]')?.dataset.action;
  if (action === 'refresh') return refresh();
  if (action === 'retry') return loadTopic(current);

  const card = e.target.closest('.card[data-id]');
  if (!card) return;
  const id = card.dataset.id;
  if (e.target.closest('.save')) {
    if (bookmarks[id]) delete bookmarks[id];
    else bookmarks[id] = { topic: card.dataset.topic, savedAt: Date.now() };
    store.set('bookmarks', bookmarks);
    setSaveButton(card, Boolean(bookmarks[id]));
    renderTopics();
  } else if (e.target.closest('.skip')) {
    skipped.add(id);
    store.set('skipped', [...skipped]);
    removeCard(id);
    toast('Skipped. It won’t show again.');
  }
});

// ---------- start ----------

(async function init() {
  try {
    const data = await api('/api/topics');
    topics = data.topics;
  } catch (err) {
    message(`<h2>Server unreachable</h2><p>${escapeHtml(err.message)}</p>`);
    return;
  }
  if (current !== 'saved' && !topics.some(t => t.id === current)) current = topics[0].id;
  loadTopic(current);
})();
