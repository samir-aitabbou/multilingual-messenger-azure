// Multilingual Messenger — browser client.
// Text goes over the WebSocket; voice messages are recorded as 16 kHz PCM16 WAV and uploaded;
// translations are read aloud on demand (or automatically in "Text + voice" mode).

const $ = (id) => document.getElementById(id);
const S = {
  cfg: null, langs: {}, ws: null, me: null, room: "", members: [], player: new Audio(),
  queue: [], playing: null, pending: 0, rec: null,
};

// ── Small helpers ─────────────────────────────────────────────────────
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch {} },
};
const COLORS = ["#2563eb", "#7c3aed", "#db2777", "#ea580c", "#0d9488", "#16a34a", "#0891b2", "#9333ea"];
function colorFor(id) { let h = 0; for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0; return COLORS[h % COLORS.length]; }
function initials(n) { return n.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase(); }
function langName(code) { const l = S.langs[code]; return l ? l.native : code; }
function langEn(code) { const l = S.langs[code]; return l ? l.name : code; }
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function time(ts) { return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); }
const ICON = {
  speaker: '<svg viewBox="0 0 24 24"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>',
  text: '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h10M4 18h13"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
  stop: '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>',
  mic: '<svg viewBox="0 0 24 24"><path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"/><path d="M19 11a7 7 0 0 1-14 0"/></svg>',
};

function showError(msg) {
  const b = $("error-bar");
  b.textContent = msg;
  b.hidden = !msg;
  if (msg) setTimeout(() => { if (b.textContent === msg) b.hidden = true; }, 7000);
}

// ── Configuration & join screen ───────────────────────────────────────
async function init() {
  try {
    const res = await fetch("/api/config");
    S.cfg = await res.json();
    if (!res.ok) throw new Error(S.cfg.error || res.statusText);
  } catch (err) {
    const e = $("join-error");
    e.textContent = `Server not configured: ${err.message}`;
    e.hidden = false;
    return;
  }
  for (const l of S.cfg.languages) S.langs[l.code] = l;
  for (const sel of [$("j-lang"), $("me-lang")]) {
    sel.innerHTML = S.cfg.languages.map((l) => `<option value="${l.code}">${l.native} — ${l.name}</option>`).join("");
  }
  const params = new URLSearchParams(location.search);
  $("j-room").value = params.get("room") || store.get("room") || "team-demo";
  $("j-name").value = store.get("name") || "";
  const guess = (navigator.language || "en").split("-")[0];
  $("j-lang").value = store.get("lang") || (S.langs[guess] ? guess : "en");
  $("infra").innerHTML = S.cfg.backend === "fake"
    ? "<b>Offline demo</b> — no Azure calls"
    : `<b>Resource</b> ${S.cfg.resource}<br><b>Auth</b> ${S.cfg.auth}<br>Azure Translator · Azure Speech`;
}

$("join-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const name = $("j-name").value.trim(), room = $("j-room").value.trim().toLowerCase();
  const lang = $("j-lang").value, mode = document.querySelector('input[name="j-mode"]:checked').value;
  store.set("name", name); store.set("room", room); store.set("lang", lang);
  connect(room, name, lang, mode);
});

// ── WebSocket ─────────────────────────────────────────────────────────
function connect(room, name, lang, mode) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const q = new URLSearchParams({ room, name, lang, mode });
  const ws = new WebSocket(`${proto}://${location.host}/ws?${q}`);
  S.ws = ws;
  setStatus("connecting");
  ws.onmessage = (m) => onEvent(JSON.parse(m.data));
  ws.onclose = () => {
    if (S.ws !== ws) return;
    setStatus("off");
    if (S.me) showError("Connection lost — reload the page to rejoin.");
    else { $("join-error").textContent = "Could not connect to the server."; $("join-error").hidden = false; }
  };
}

function setStatus(state) {
  const s = $("status");
  s.className = "status " + ({ on: "on", off: "off" }[state] || "");
  s.querySelector("span").textContent = { on: "connected", off: "disconnected", connecting: "connecting" }[state];
}

function send(obj) { if (S.ws?.readyState === WebSocket.OPEN) S.ws.send(JSON.stringify(obj)); }

function onEvent(ev) {
  switch (ev.type) {
    case "welcome":
      S.me = ev.member; S.room = ev.room;
      $("join").hidden = true; $("app").hidden = false;
      $("room-name").textContent = `#${ev.room}`; $("top-title").textContent = `#${ev.room}`;
      $("me-lang").value = S.me.language;
      document.querySelector(`input[name="me-mode"][value="${S.me.mode}"]`).checked = true;
      history.replaceState(null, "", `/?room=${encodeURIComponent(ev.room)}`);
      setStatus("on");
      renderHistory(ev.history);
      break;
    case "history":
      renderHistory(ev.history);
      break;
    case "roster":
      S.members = ev.members;
      if (S.me) S.me = ev.members.find((m) => m.id === S.me.id) || S.me;
      renderRoster(ev);
      if (ev.joined && ev.joined !== S.me?.name) notice(`${ev.joined} joined`);
      if (ev.left) notice(`${ev.left} left`);
      break;
    case "message":
      if (ev.message.sender_id === S.me.id) setPending(-1);
      addMessage(ev.message);
      if (ev.autoplay) enqueue(ev.message);
      break;
    case "error":
      if (ev.fatal) { $("join-error").textContent = ev.message; $("join-error").hidden = false; S.ws = null; }
      else { setPending(-S.pending); showError(ev.message); }
      break;
  }
}

// ── Roster ────────────────────────────────────────────────────────────
function renderRoster(ev) {
  const ul = $("members");
  ul.innerHTML = "";
  for (const m of ev.members) {
    const li = el("li", "member");
    const av = el("span", "avatar", initials(m.name)); av.style.background = colorFor(m.id);
    const who = el("div", "who");
    const nm = el("div", "nm", m.name);
    if (m.id === S.me?.id) nm.appendChild(el("span", "you", "you"));
    who.append(nm, el("div", "lg", langName(m.language)));
    const mode = el("span", "mode-ico"); mode.innerHTML = m.mode === "voice" ? ICON.speaker : ICON.text;
    mode.title = m.mode === "voice" ? "Receives text + voice" : "Receives text";
    li.append(av, who, mode);
    ul.appendChild(li);
  }
  $("member-count").textContent = ev.members.length;
  const top = $("top-langs");
  top.innerHTML = "";
  top.append(`${ev.members.length} participant${ev.members.length > 1 ? "s" : ""} · ${ev.languages.length} language${ev.languages.length > 1 ? "s" : ""}`);
  for (const l of ev.languages) top.appendChild(el("span", "lang-chip", l.toUpperCase()));
}

// ── Messages ──────────────────────────────────────────────────────────
function renderHistory(list) {
  const box = $("messages");
  box.innerHTML = "";
  if (!list.length) {
    const e = el("div", "empty-state");
    e.innerHTML = "<b>No messages yet</b>Write or record a message in your language. Invite others with the link in the sidebar — each person reads and hears it in theirs.";
    box.appendChild(e);
  }
  list.forEach((m) => addMessage(m, false));
  box.scrollTop = box.scrollHeight;
}

function notice(text) {
  const box = $("messages");
  box.querySelector(".empty-state")?.remove();
  box.appendChild(el("div", "notice", text));
  box.scrollTop = box.scrollHeight;
}

function addMessage(m, scroll = true) {
  const box = $("messages");
  box.querySelector(".empty-state")?.remove();
  const mine = m.sender_id === S.me.id;
  const row = el("div", `msg${mine ? " mine" : ""}`);
  row.dataset.id = m.id;
  const av = el("span", "avatar", initials(m.sender_name)); av.style.background = colorFor(m.sender_id);
  const wrap = el("div", "bubble-wrap");
  if (!mine) wrap.appendChild(el("div", "sender", m.sender_name));
  const bubble = el("div", "bubble");

  if (m.kind === "voice") {
    const head = el("div", "voice-head");
    head.innerHTML = `${ICON.mic}<span>Voice message · ${m.duration_s ?? ""} s</span>`;
    bubble.appendChild(head);
  }
  bubble.appendChild(el("div", "txt", m.text));

  let original = null;
  if (m.translated) {
    original = el("div", "original");
    original.hidden = true;
    original.append(el("div", "ol", `Original · ${langEn(m.source_language)}`), el("div", "", m.original));
    bubble.appendChild(original);
  }

  const actions = el("div", "actions");
  actions.appendChild(playButton(`Listen in ${langName(m.language)}`, () => speechUrl(m)));
  if (m.has_audio) actions.appendChild(playButton(m.translated ? "Original recording" : "Recording", () => originalUrl(m)));
  bubble.appendChild(actions);
  wrap.appendChild(bubble);

  const meta = el("div", "meta");
  meta.appendChild(el("span", "", time(m.created_at)));
  if (m.translated) {
    meta.appendChild(el("span", "tag", `${m.source_language.toUpperCase()} → ${m.language.toUpperCase()}`));
    const t = el("button", "", "Show original");
    t.type = "button";
    t.onclick = () => { original.hidden = !original.hidden; t.textContent = original.hidden ? "Show original" : "Hide original"; };
    meta.appendChild(t);
  }
  meta.appendChild(el("span", "", `${m.service} · ${m.latency_ms} ms`));
  wrap.appendChild(meta);

  row.append(av, wrap);
  box.appendChild(row);
  if (scroll) box.scrollTop = box.scrollHeight;
}

function speechUrl(m) {
  const q = new URLSearchParams({ member: S.me.id, lang: m.language });
  return `/api/rooms/${S.room}/messages/${m.id}/speech?${q}`;
}
function originalUrl(m) { return `/api/rooms/${S.room}/messages/${m.id}/original?member=${encodeURIComponent(S.me.id)}`; }

// ── Playback (single player, autoplay queue) ──────────────────────────
function playButton(label, urlFn) {
  const b = el("button", "play");
  b.type = "button";
  b.innerHTML = `${ICON.play}<span></span>`;
  b.querySelector("span").textContent = label;
  b.onclick = () => (S.playing?.btn === b ? stopPlayback() : play(urlFn(), b));
  return b;
}

function stopPlayback() {
  S.player.pause();
  if (S.playing?.btn) { S.playing.btn.classList.remove("playing", "loading"); S.playing.btn.firstElementChild.outerHTML = ICON.play; }
  S.playing = null;
}

async function play(url, btn) {
  stopPlayback();
  S.playing = { btn };
  btn?.classList.add("loading");
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    const blob = await res.blob();
    if (S.playing?.btn !== btn) return;
    S.player.src = URL.createObjectURL(blob);
    btn?.classList.remove("loading");
    btn?.classList.add("playing");
    if (btn) btn.firstElementChild.outerHTML = ICON.stop;
    await S.player.play();
    await new Promise((r) => (S.player.onended = r));
  } catch (err) {
    showError(`Audio unavailable: ${err.message}`);
  } finally {
    if (S.playing?.btn === btn) stopPlayback();
    nextInQueue();
  }
}

function enqueue(m) { S.queue.push(m); if (!S.playing) nextInQueue(); }
function nextInQueue() {
  if (S.playing || !S.queue.length) return;
  const m = S.queue.shift();
  const btn = document.querySelector(`.msg[data-id="${m.id}"] .play`);
  play(speechUrl(m), btn);
}

// ── Text composer ─────────────────────────────────────────────────────
const ta = $("text");
ta.addEventListener("input", () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 140) + "px"; });
ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("compose").requestSubmit(); } });
$("compose").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = ta.value.trim();
  if (!text) return;
  send({ type: "text", text });
  ta.value = ""; ta.style.height = "auto";
  setPending(1, "Translating…");
});

function setPending(delta, label = "Translating…") {
  S.pending = Math.max(0, S.pending + delta);
  let ind = document.querySelector(".sending");
  if (S.pending && !ind) {
    ind = el("div", "sending");
    ind.append(el("span", "spinner"), el("span", "", label));
    $("messages").appendChild(ind);
    $("messages").scrollTop = $("messages").scrollHeight;
  } else if (!S.pending && ind) ind.remove();
  else if (ind) ind.lastChild.textContent = label;
}

// ── Voice messages ────────────────────────────────────────────────────
$("mic").addEventListener("click", () => (S.rec ? null : startRecording()));
$("rec-cancel").addEventListener("click", () => stopRecording(false));
$("rec-send").addEventListener("click", () => stopRecording(true));

async function startRecording() {
  stopPlayback();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    const ctx = new AudioContext();
    await ctx.audioWorklet.addModule("/static/recorder-worklet.js");
    const node = new AudioWorkletNode(ctx, "recorder-processor");
    const chunks = [];
    const wave = $("rec-wave");
    wave.innerHTML = "";
    node.port.onmessage = ({ data }) => {
      chunks.push(new Int16Array(data.pcm));
      const bar = el("i"); bar.style.height = `${Math.max(3, Math.min(28, data.level * 160))}px`;
      wave.appendChild(bar);
      if (wave.children.length > 160) wave.firstChild.remove();
    };
    ctx.createMediaStreamSource(stream).connect(node);
    const t0 = Date.now();
    const timer = setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      $("rec-time").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      if (s >= S.cfg.max_voice_seconds) stopRecording(true);
    }, 250);
    S.rec = { stream, ctx, chunks, timer, t0 };
    $("recbar").hidden = false; $("compose").hidden = true; $("rec-time").textContent = "0:00";
  } catch (err) {
    showError(`Microphone unavailable: ${err.message}. Open the app via http://localhost (or https) and allow the microphone.`);
  }
}

async function stopRecording(sendIt) {
  const rec = S.rec;
  if (!rec) return;
  S.rec = null;
  clearInterval(rec.timer);
  rec.stream.getTracks().forEach((t) => t.stop());
  await rec.ctx.close();
  $("recbar").hidden = true; $("compose").hidden = false;
  if (!sendIt) return;
  const samples = rec.chunks.reduce((n, c) => n + c.length, 0);
  if (samples < 16000 * 0.6) { showError("Recording too short."); return; }
  setPending(1, "Transcribing and translating…");
  try {
    const res = await fetch(`/api/rooms/${S.room}/voice?member=${encodeURIComponent(S.me.id)}`, {
      method: "POST", headers: { "Content-Type": "audio/wav" }, body: toWav(rec.chunks, samples),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
  } catch (err) {
    setPending(-1);
    showError(err.message);
  }
}

function toWav(chunks, samples) {
  const buf = new ArrayBuffer(44 + samples * 2);
  const v = new DataView(buf);
  const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + samples * 2, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true);
  v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, "data");
  v.setUint32(40, samples * 2, true);
  let o = 44;
  for (const c of chunks) { new Int16Array(buf, o, c.length).set(c); o += c.length * 2; }
  return buf;
}

// ── Settings & invite ─────────────────────────────────────────────────
$("me-lang").addEventListener("change", (e) => { store.set("lang", e.target.value); send({ type: "settings", language: e.target.value }); });
document.querySelectorAll('input[name="me-mode"]').forEach((r) => r.addEventListener("change", (e) => send({ type: "settings", mode: e.target.value })));
$("copy-link").addEventListener("click", async () => {
  const link = `${location.origin}/?room=${encodeURIComponent(S.room)}`;
  try { await navigator.clipboard.writeText(link); $("copy-link").textContent = "Link copied"; }
  catch { $("copy-link").textContent = link; }
  setTimeout(() => ($("copy-link").textContent = "Copy invite"), 2500);
});

init();
