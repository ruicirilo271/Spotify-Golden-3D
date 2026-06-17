const $ = (id) => document.getElementById(id);

const state = {
  results: { tracks: [], albums: [], artists: [], playlists: [], shows: [], episodes: [] },
  queue: [],
  favorites: JSON.parse(localStorage.getItem("goldFavoritesV11") || "[]"),
  history: JSON.parse(localStorage.getItem("goldHistoryV11") || "[]"),
  current: null,
  currentIndex: -1,
  tab: "results",
  lastEntity: null,
};

const els = {
  statusCard: $("statusCard"),
  searchInput: $("searchInput"),
  typeSelect: $("typeSelect"),
  searchBtn: $("searchBtn"),
  noticeBox: $("noticeBox"),
  listView: $("listView"),
  coverImg: $("coverImg"),
  coverFallback: $("coverFallback"),
  trackTitle: $("trackTitle"),
  trackArtist: $("trackArtist"),
  trackAlbum: $("trackAlbum"),
  sourceLabel: $("sourceLabel"),
  audioPlayer: $("audioPlayer"),
  playPreviewBtn: $("playPreviewBtn"),
  youtubeBtn: $("youtubeBtn"),
  youtubeBox: $("youtubeBox"),
  youtubeFrameWrap: $("youtubeFrameWrap"),
  youtubeAlts: $("youtubeAlts"),
  youtubeDirect: $("youtubeDirect"),
  youtubeCards: $("youtubeCards"),
  youtubeCloseBtn: $("youtubeCloseBtn"),
  lyricsBtn: $("lyricsBtn"),
  lyricsPanel: $("lyricsPanel"),
  lyricsText: $("lyricsText"),
  lyricsMeta: $("lyricsMeta"),
  lyricsCloseBtn: $("lyricsCloseBtn"),
  previewProgress: $("previewProgress"),
  previewTime: $("previewTime"),
  previewDuration: $("previewDuration"),
  prevBtn: $("prevBtn"),
  nextBtn: $("nextBtn"),
  favBtn: $("favBtn"),
  miniCover: $("miniCover"),
  miniTitle: $("miniTitle"),
  miniArtist: $("miniArtist"),
  jsonBtn: $("jsonBtn"),
  csvBtn: $("csvBtn"),
  clearBtn: $("clearBtn"),
};

let ytPlayer = null;
let ytItems = [];
let ytIndex = 0;
let ytApiReady = false;
window.onYouTubeIframeAPIReady = function () { ytApiReady = true; };

function waitForYoutubeApi(timeoutMs = 4500) {
  if (!(window.YT && window.YT.Player) && !document.getElementById("youtube-iframe-api")) {
    const tag = document.createElement("script");
    tag.id = "youtube-iframe-api";
    tag.src = "https://www.youtube.com/iframe_api";
    document.head.appendChild(tag);
  }
  return new Promise((resolve) => {
    const start = Date.now();
    const timer = setInterval(() => {
      if (window.YT && window.YT.Player) {
        clearInterval(timer);
        resolve(true);
      } else if (Date.now() - start > timeoutMs) {
        clearInterval(timer);
        resolve(false);
      }
    }, 80);
  });
}


function fmtTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function updatePreviewUi() {
  if (!els.audioPlayer) return;
  const cur = els.audioPlayer.currentTime || 0;
  const dur = els.audioPlayer.duration || 0;
  if (els.previewTime) els.previewTime.textContent = fmtTime(cur);
  if (els.previewDuration) els.previewDuration.textContent = fmtTime(dur);
  if (els.previewProgress && Number.isFinite(dur) && dur > 0 && document.activeElement !== els.previewProgress) {
    els.previewProgress.value = String((cur / dur) * 100);
  }
  if (els.playPreviewBtn && state.current && state.current.preview_url) {
    els.playPreviewBtn.textContent = els.audioPlayer.paused ? "▶ Preview" : "⏸ Pausa";
  }
}

function resetPreviewUi() {
  if (els.previewProgress) els.previewProgress.value = "0";
  if (els.previewTime) els.previewTime.textContent = "0:00";
  if (els.previewDuration) els.previewDuration.textContent = "0:00";
}

function destroyYoutubePlayer() {
  try {
    if (ytPlayer && typeof ytPlayer.destroy === "function") ytPlayer.destroy();
  } catch (_) {}
  ytPlayer = null;
}

function youtubeErrorText(code) {
  const map = {
    2: "ID do vídeo inválido.",
    5: "O browser não conseguiu reproduzir este vídeo.",
    100: "O vídeo foi removido, está privado ou não existe.",
    101: "O dono do vídeo bloqueou incorporação em sites.",
    150: "O dono do vídeo bloqueou incorporação em sites."
  };
  return map[code] || "O YouTube bloqueou este embed.";
}


function saveStore() {
  localStorage.setItem("goldFavoritesV11", JSON.stringify(state.favorites.slice(0, 100)));
  localStorage.setItem("goldHistoryV11", JSON.stringify(state.history.slice(0, 100)));
}

function toast(msg, type = "info") {
  els.noticeBox.innerHTML = msg;
  els.noticeBox.style.borderColor = type === "bad" ? "rgba(255,103,103,.55)" : type === "ok" ? "rgba(85,255,154,.45)" : "rgba(255,211,106,.22)";
}

async function api(path) {
  const r = await fetch(path, { cache: "no-store" });
  const data = await r.json().catch(() => ({ ok: false, error: "Resposta inválida do servidor" }));
  if (!r.ok && !data.error) data.error = `Erro HTTP ${r.status}`;
  return data;
}

function entityKey(item) {
  return `${item.type || "track"}:${item.id || item.spotify_url || item.title || item.name}`;
}

function imgOrFallback(url) {
  return url || "";
}

function itemTitle(item) {
  return item.title || item.name || "Sem título";
}

function itemSubtitle(item) {
  const loadedTracks = Array.isArray(item.tracks) ? item.tracks.length : 0;
  const total = Number(item.total_tracks || item.track_count || item.tracks_count || 0);

  if (item.type === "playlist") {
    const owner = item.owner || item.artist || "Spotify";
    if (loadedTracks) return `${owner} · ${loadedTracks} músicas carregadas`;
    if (total > 0) return `${owner} · ${total} faixas`;
    return `${owner} · clica para carregar as faixas`;
  }

  if (item.type === "album") {
    const artist = item.artist || "Artista";
    if (loadedTracks) return `${artist} · ${loadedTracks} músicas carregadas`;
    if (total > 0) return `${artist} · ${total} faixas`;
    return `${artist} · clica para carregar as faixas`;
  }

  if (item.type === "artist") return `${(item.genres || []).slice(0,2).join(", ") || "Artista"}`;
  if (item.type === "show") return item.artist || "Podcast";
  if (item.type === "episode") return item.artist || "Episódio";
  return `${item.artist || "Artista desconhecido"}${item.album ? " · " + item.album : ""}`;
}

function typeLabel(type) {
  return ({ track: "Música", album: "Álbum", artist: "Artista", playlist: "Playlist", show: "Podcast", episode: "Episódio" })[type] || type || "Item";
}

function allResultItems() {
  const r = state.results || {};
  return [
    ...(r.tracks || []),
    ...(r.albums || []),
    ...(r.playlists || []),
    ...(r.artists || []),
    ...(r.shows || []),
    ...(r.episodes || []),
  ];
}

function activeList() {
  if (state.tab === "queue") return state.queue;
  if (state.tab === "favorites") return state.favorites;
  if (state.tab === "history") return state.history;
  return allResultItems();
}

function renderList() {
  const list = activeList();
  if (!list.length) {
    const labels = { results: "Faz uma pesquisa para aparecerem resultados.", queue: "A fila ainda está vazia.", favorites: "Ainda não guardaste favoritos.", history: "Ainda não há histórico." };
    els.listView.innerHTML = `<div class="empty-state">${labels[state.tab] || "Sem itens."}</div>`;
    return;
  }
  els.listView.innerHTML = list.map((item, idx) => {
    const img = imgOrFallback(item.cover);
    return `
      <article class="item-card" data-index="${idx}" data-key="${escapeHtml(entityKey(item))}">
        ${img ? `<img src="${escapeAttr(img)}" alt="">` : `<img alt="" style="display:none"><div class="mini-cover"><span>♫</span></div>`}
        <div>
          <h4>${escapeHtml(itemTitle(item))}</h4>
          <p>${escapeHtml(itemSubtitle(item))}</p>
        </div>
        <span class="badge">${escapeHtml(typeLabel(item.type))}</span>
      </article>`;
  }).join("");

  els.listView.querySelectorAll(".item-card").forEach(card => {
    card.addEventListener("click", () => {
      const idx = Number(card.dataset.index);
      const item = activeList()[idx];
      handleItem(item, idx);
    });
  });
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>'"]/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#039;", '"':"&quot;" }[c]));
}
function escapeAttr(text) { return escapeHtml(text).replace(/`/g, "&#096;"); }

async function health() {
  const data = await api("/api/health");
  if (!data.ok) return;
  const card = els.statusCard;
  card.classList.remove("bad", "warn");
  if (!data.spotify_scraper_ready) {
    card.classList.add("bad");
    card.innerHTML = `<span class="pulse"></span><strong>SpotifyScraper em falta</strong><small>python -m pip install --upgrade spotifyscraper</small>`;
  } else if (!data.youtube_api_ready) {
    card.classList.add("warn");
    card.innerHTML = `<span class="pulse"></span><strong>Spotify OK · YouTube sem key</strong><small>Previews funcionam; YouTube abre direto</small>`;
  } else {
    card.innerHTML = `<span class="pulse"></span><strong>Motor Super Deus ativo</strong><small>SpotifyScraper + YouTube API prontos</small>`;
  }
}

async function search() {
  const q = els.searchInput.value.trim();
  if (!q) return toast("Escreve alguma coisa para pesquisar.", "bad");
  toast("A procurar no SpotifyScraper...", "info");
  els.searchBtn.disabled = true;
  try {
    const types = encodeURIComponent(els.typeSelect.value);
    const data = await api(`/api/search?q=${encodeURIComponent(q)}&types=${types}&limit=10`);
    if (!data.ok) {
      toast(`<b>Erro:</b> ${escapeHtml(data.error || "não encontrei nada")}`, "bad");
      state.results = { tracks: [], albums: [], artists: [], playlists: [], shows: [], episodes: [] };
      state.tab = "results";
      activateTab("results");
      return;
    }
    if (data.mode === "resolve" && data.entity) {
      state.lastEntity = data.entity;
      await handleResolvedEntity(data.entity);
      toast(`Resolvido com SpotifyScraper: <b>${escapeHtml(data.entity.title || data.entity.name)}</b>`, "ok");
      return;
    }
    state.results = data.results || {};
    state.tab = "results";
    activateTab("results");
    const total = allResultItems().length;
    toast(`Encontrei <b>${total}</b> resultados com SpotifyScraper. Clica numa playlist/álbum para carregar as faixas completas; resultados leves já não mostram 0 faixas.`, "ok");
  } catch (e) {
    toast(`<b>Erro:</b> ${escapeHtml(e.message)}`, "bad");
  } finally {
    els.searchBtn.disabled = false;
  }
}

function valueForResolve(item) {
  return item.spotify_url || item.uri || item.id || "";
}

async function handleItem(item, idx = -1) {
  if (!item) return;
  if (item.type === "track" || item.type === "episode") {
    const full = item.type === "track" ? await hydrateTrack(item) : item;
    playItem(full, idx, state.tab === "queue" ? idx : -1);
    return;
  }
  if (item.type === "album" || item.type === "playlist" || item.type === "show") {
    toast(`A carregar ${typeLabel(item.type).toLowerCase()} completa com SpotifyScraper...`, "info");
    const value = valueForResolve(item);
    if (!value) return toast("Este item não tem ID/link para resolver.", "bad");
    const data = await api(`/api/resolve?value=${encodeURIComponent(value)}&type=${encodeURIComponent(item.type)}&max_tracks=150`);
    if (!data.ok) return toast(`<b>Erro:</b> ${escapeHtml(data.error || "não consegui resolver")}`, "bad");
    await handleResolvedEntity(data.entity);
    return;
  }
  if (item.type === "artist") {
    const name = item.name || item.title;
    els.searchInput.value = name;
    els.typeSelect.value = "track,album,playlist";
    search();
  }
}

async function handleResolvedEntity(entity) {
  state.lastEntity = entity;
  if (entity.type === "playlist" || entity.type === "album") {
    const tracks = (entity.tracks || []).filter(t => t && (t.title || t.name || t.id || t.spotify_url));
    setEntityHero(entity);

    if (!tracks.length) {
      state.queue = [];
      state.currentIndex = -1;
      state.tab = "results";
      activateTab("results");
      const total = entity.total_tracks || entity.track_count || 0;
      toast(`<b>${escapeHtml(typeLabel(entity.type))} sem músicas carregadas:</b> ${escapeHtml(entity.title || entity.name || "Spotify")}. ${total ? `O Spotify indica ${total} faixas, mas esta chamada não devolveu a lista.` : "A chamada não devolveu faixas."} Cola o link direto ou vê o terminal para diagnóstico.`, "bad");
      return;
    }

    state.queue = tracks;
    state.currentIndex = -1;
    state.tab = "queue";
    activateTab("queue");
    toast(`${typeLabel(entity.type)} carregada: <b>${escapeHtml(entity.title || entity.name)}</b> · ${state.queue.length} faixas na fila.`, "ok");
    const first = await hydrateTrack(state.queue[0]);
    state.queue[0] = first;
    playItem(first, 0, 0, false);
  } else if (entity.type === "show") {
    state.queue = entity.episodes || [];
    state.tab = "queue";
    activateTab("queue");
    setEntityHero(entity);
  } else {
    handleItem(entity, 0);
  }
}

function setEntityHero(entity) {
  updateCover(entity.cover);
  els.trackTitle.textContent = entity.title || entity.name || "Spotify";
  els.trackArtist.textContent = entity.artist || entity.owner || "Spotify";
  els.trackAlbum.textContent = `${typeLabel(entity.type)} · ${entity.total_tracks || state.queue.length || 0} itens`;
  els.sourceLabel.textContent = "Entidade carregada";
  els.miniTitle.textContent = entity.title || entity.name || "Entidade carregada";
  els.miniArtist.textContent = itemSubtitle(entity);
}

async function hydrateTrack(item) {
  if (!item || item.type !== "track") return item;
  if (item.preview_url && item.cover) return item;
  const value = item.spotify_url || item.uri || item.id;
  if (!value) return item;
  try {
    const data = await api(`/api/full-track?value=${encodeURIComponent(value)}`);
    if (data.ok && data.track) return { ...item, ...data.track };
  } catch (_) {}
  return item;
}

function playItem(item, listIndex = -1, queueIndex = -1, addHistory = true) {
  state.current = item;
  if (queueIndex >= 0) state.currentIndex = queueIndex;
  else if (state.queue.length) state.currentIndex = state.queue.findIndex(t => entityKey(t) === entityKey(item));

  els.trackTitle.textContent = item.title || item.name || "Música sem nome";
  els.trackArtist.textContent = item.artist || "Artista desconhecido";
  els.trackAlbum.textContent = item.album || item.duration || "";
  els.sourceLabel.textContent = item.preview_url ? "Preview oficial Spotify" : "Sem preview Spotify nesta faixa";
  if (els.playPreviewBtn) els.playPreviewBtn.classList.toggle("has-preview", !!item.preview_url);
  els.miniTitle.textContent = item.title || item.name || "Música";
  els.miniArtist.textContent = item.artist || "Spotify";
  updateCover(item.cover);

  if (item.preview_url) {
    els.audioPlayer.src = item.preview_url;
    els.audioPlayer.load();
    els.playPreviewBtn.disabled = false;
    els.playPreviewBtn.textContent = "▶ Preview";
    resetPreviewUi();
  } else {
    els.audioPlayer.removeAttribute("src");
    els.audioPlayer.load();
    els.playPreviewBtn.disabled = true;
    els.playPreviewBtn.textContent = "Sem preview";
    resetPreviewUi();
  }

  destroyYoutubePlayer();
  ytItems = [];
  ytIndex = 0;
  els.youtubeFrameWrap.className = "youtube-frame empty";
  els.youtubeFrameWrap.innerHTML = "Clica em YouTube para procurar alternativas.";
  els.youtubeAlts.innerHTML = "";
  if (els.youtubeCards) els.youtubeCards.innerHTML = "";
  els.youtubeDirect.href = `https://www.youtube.com/results?search_query=${encodeURIComponent(item.youtube_query || `${item.artist} ${item.title}`)}`;
  if (els.youtubeBox) els.youtubeBox.classList.remove("show");
  if (els.lyricsText) els.lyricsText.textContent = "Clica em Letra para procurar a letra desta música.";
  if (els.lyricsMeta) els.lyricsMeta.textContent = `${item.artist || "Artista"} — ${item.title || item.name || "Música"}`;

  if (addHistory) addToHistory(item);
  updateFavButton();
}

function updateCover(url) {
  if (url) {
    els.coverImg.src = url;
    els.coverImg.classList.add("show");
    els.coverFallback.style.display = "none";
    els.miniCover.src = url;
    els.miniCover.classList.add("show");
  } else {
    els.coverImg.removeAttribute("src");
    els.coverImg.classList.remove("show");
    els.coverFallback.style.display = "grid";
    els.miniCover.removeAttribute("src");
    els.miniCover.classList.remove("show");
  }
}

function addToHistory(item) {
  state.history = [item, ...state.history.filter(x => entityKey(x) !== entityKey(item))].slice(0, 60);
  saveStore();
  if (state.tab === "history") renderList();
}

function toggleFavorite() {
  if (!state.current) return;
  const key = entityKey(state.current);
  const exists = state.favorites.some(x => entityKey(x) === key);
  if (exists) state.favorites = state.favorites.filter(x => entityKey(x) !== key);
  else state.favorites = [state.current, ...state.favorites].slice(0, 100);
  saveStore();
  updateFavButton();
  if (state.tab === "favorites") renderList();
}

function updateFavButton() {
  if (!state.current) {
    els.favBtn.textContent = "☆";
    els.favBtn.classList.remove("active");
    return;
  }
  const exists = state.favorites.some(x => entityKey(x) === entityKey(state.current));
  els.favBtn.textContent = exists ? "★" : "☆";
  els.favBtn.classList.toggle("active", exists);
}

async function nextTrack() {
  if (!state.queue.length) return;
  const next = state.currentIndex < 0 ? 0 : (state.currentIndex + 1) % state.queue.length;
  const full = await hydrateTrack(state.queue[next]);
  state.queue[next] = full;
  playItem(full, next, next);
  renderList();
}

async function prevTrack() {
  if (!state.queue.length) return;
  const prev = state.currentIndex <= 0 ? state.queue.length - 1 : state.currentIndex - 1;
  const full = await hydrateTrack(state.queue[prev]);
  state.queue[prev] = full;
  playItem(full, prev, prev);
  renderList();
}

async function playPreview() {
  if (!state.current) return toast("Escolhe primeiro uma música.", "bad");
  if (!state.current.preview_url) return toast("Esta música não tem preview oficial publicado pelo Spotify.", "bad");
  try {
    if (!els.audioPlayer.paused) {
      els.audioPlayer.pause();
      updatePreviewUi();
      return;
    }
    await els.audioPlayer.play();
    updatePreviewUi();
  } catch (e) {
    toast("O browser bloqueou autoplay. Carrega outra vez no botão Preview.", "bad");
  }
}

async function loadYoutube() {
  if (!state.current) return toast("Escolhe primeiro uma música.", "bad");
  const q = state.current.youtube_query || `${state.current.artist} ${state.current.title} official audio`;
  if (els.youtubeBox) els.youtubeBox.classList.add("show");
  destroyYoutubePlayer();
  ytItems = [];
  ytIndex = 0;
  els.youtubeFrameWrap.className = "youtube-frame empty loading-yt";
  els.youtubeFrameWrap.innerHTML = "<b>A procurar vídeos oficiais no YouTube...</b><small>Vou testar alternativas automaticamente se o embed falhar.</small>";
  els.youtubeAlts.innerHTML = "";
  if (els.youtubeCards) els.youtubeCards.innerHTML = "";
  const data = await api(`/api/youtube?q=${encodeURIComponent(q)}&limit=8`);
  els.youtubeDirect.href = data.search_url || `https://www.youtube.com/results?search_query=${encodeURIComponent(q)}`;
  if (!data.ok) {
    els.youtubeFrameWrap.className = "youtube-frame empty yt-fallback";
    els.youtubeFrameWrap.innerHTML = `<b>Não consegui embutir automaticamente.</b><small>${escapeHtml(data.error || "Abre direto no YouTube.")}</small><a class="yt-open-big" href="${escapeAttr(els.youtubeDirect.href)}" target="_blank" rel="noopener">Abrir no YouTube</a>`;
    return toast(`YouTube: ${escapeHtml(data.error || "sem resultados embeddable")}`, "bad");
  }
  renderYoutube(data.items || [], data.best);
}

function renderYoutube(items, best) {
  ytItems = items || [];
  const chosen = best || ytItems[0];
  if (!chosen) return;
  ytIndex = Math.max(0, ytItems.findIndex(v => v.video_id === chosen.video_id));
  renderYoutubeCards(ytItems);
  setYoutubeFrame(ytItems[ytIndex], ytIndex);
  toast("YouTube carregado. Se o embed bloquear, a app tenta a próxima alternativa automaticamente.", "ok");
}

function renderYoutubeCards(items) {
  if (!els.youtubeCards) return;
  els.youtubeCards.innerHTML = items.map((v, i) => `
    <button class="yt-card" data-idx="${i}" title="${escapeAttr(v.title)}">
      ${v.thumbnail ? `<img src="${escapeAttr(v.thumbnail)}" alt="">` : `<span class="yt-thumb-fallback">▶</span>`}
      <span><b>${escapeHtml((v.title || "YouTube").slice(0, 74))}</b><small>${escapeHtml(v.channel || "YouTube")}</small></span>
    </button>
  `).join("");
  els.youtubeCards.querySelectorAll(".yt-card").forEach(btn => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      setYoutubeFrame(ytItems[idx], idx);
    });
  });
  els.youtubeAlts.innerHTML = items.map((v, i) => `
    <button class="alt-btn" data-idx="${i}" title="${escapeAttr(v.title)}">Alt ${i + 1}</button>
  `).join("");
  els.youtubeAlts.querySelectorAll(".alt-btn").forEach(btn => {
    btn.addEventListener("click", () => setYoutubeFrame(ytItems[Number(btn.dataset.idx)], Number(btn.dataset.idx)));
  });
}

async function setYoutubeFrame(video, index = 0) {
  if (!video) return;
  ytIndex = index;
  if (els.youtubeBox) els.youtubeBox.classList.add("show");
  els.youtubeDirect.href = video.url;
  destroyYoutubePlayer();
  els.youtubeFrameWrap.className = "youtube-frame loading-yt";
  els.youtubeFrameWrap.innerHTML = `<div id="youtubePlayerMount"></div><div class="yt-status">A abrir: ${escapeHtml(video.title || "YouTube")}</div>`;
  document.querySelectorAll(".yt-card").forEach((b, i) => b.classList.toggle("active", i === index));
  document.querySelectorAll(".alt-btn").forEach((b, i) => b.classList.toggle("active", i === index));

  const ready = await waitForYoutubeApi();
  if (!ready) {
    els.youtubeFrameWrap.className = "youtube-frame yt-fallback";
    els.youtubeFrameWrap.innerHTML = `<b>O player do YouTube não carregou no browser.</b><small>Usa o botão direto.</small><a class="yt-open-big" href="${escapeAttr(video.url)}" target="_blank" rel="noopener">Abrir este vídeo no YouTube</a>`;
    return;
  }

  ytPlayer = new YT.Player("youtubePlayerMount", {
    videoId: video.video_id,
    playerVars: {
      autoplay: 1,
      rel: 0,
      modestbranding: 1,
      playsinline: 1,
      origin: window.location.origin
    },
    events: {
      onReady: () => {
        els.youtubeFrameWrap.classList.remove("loading-yt");
      },
      onError: (event) => handleYoutubeEmbedError(event, video)
    }
  });
}

function handleYoutubeEmbedError(event, video) {
  const code = event && event.data;
  const msg = youtubeErrorText(code);
  const next = ytIndex + 1;
  if (next < ytItems.length) {
    toast(`${escapeHtml(msg)} A tentar alternativa ${next + 1}...`, "bad");
    setTimeout(() => setYoutubeFrame(ytItems[next], next), 450);
    return;
  }
  destroyYoutubePlayer();
  els.youtubeFrameWrap.className = "youtube-frame empty yt-fallback";
  const url = video && video.url ? video.url : els.youtubeDirect.href;
  els.youtubeFrameWrap.innerHTML = `<b>${escapeHtml(msg)}</b><small>Tentei todas as alternativas embutíveis. O YouTube permite abrir diretamente.</small><a class="yt-open-big" href="${escapeAttr(url)}" target="_blank" rel="noopener">Abrir no YouTube</a>`;
}


async function loadLyrics() {
  if (!state.current) return toast("Escolhe primeiro uma música.", "bad");
  const artist = state.current.artist || "";
  const title = state.current.title || state.current.name || "";
  if (els.lyricsPanel) els.lyricsPanel.classList.add("show");
  if (els.lyricsMeta) els.lyricsMeta.textContent = `${artist} — ${title}`;
  if (els.lyricsText) els.lyricsText.textContent = "A procurar letra...";

  try {
    const duration = state.current.duration_ms || 0;
    const data = await api(`/api/lyrics?artist=${encodeURIComponent(artist)}&title=${encodeURIComponent(title)}&duration_ms=${encodeURIComponent(duration)}`);
    if (!data.ok) {
      const google = data.search_url || `https://www.google.com/search?q=${encodeURIComponent(`${artist} ${title} lyrics`)}`;
      const genius = data.genius_url || `https://genius.com/search?q=${encodeURIComponent(`${artist} ${title}`)}`;
      const az = data.azlyrics_url || `https://search.azlyrics.com/search.php?q=${encodeURIComponent(`${artist} ${title} lyrics`)}`;
      if (els.lyricsMeta) els.lyricsMeta.textContent = `${artist} — ${title} · pesquisa alternativa`;
      if (els.lyricsText) {
        els.lyricsText.innerHTML = `
          <div class="lyrics-empty-card">
            <b>${escapeHtml(data.error || "Letra não encontrada automaticamente.")}</b>
            <span>${escapeHtml(data.friendly_message || "Os fornecedores gratuitos estão indisponíveis agora, mas o player continua normal.")}</span>
            <div class="lyrics-link-row">
              <a href="${escapeAttr(google)}" target="_blank" rel="noopener">Pesquisar no Google</a>
              <a href="${escapeAttr(genius)}" target="_blank" rel="noopener">Abrir Genius</a>
              <a href="${escapeAttr(az)}" target="_blank" rel="noopener">Abrir AZLyrics</a>
            </div>
            <small>Sem detalhes técnicos no ecrã. Ativa LYRICS_SHOW_DEBUG=1 no .env se quiseres ver tentativas.</small>
          </div>`;
      }
      return toast("Letra não encontrada agora. Abri alternativas de pesquisa.", "bad");
    }
    if (els.lyricsMeta) {
      const synced = data.synced_available ? " · LRC disponível" : "";
      els.lyricsMeta.textContent = `${data.artist} — ${data.title} · ${data.provider}${synced}`;
    }
    if (els.lyricsText) els.lyricsText.textContent = data.lyrics || "Letra vazia.";
    toast("Letra carregada.", "ok");
  } catch (e) {
    if (els.lyricsText) els.lyricsText.textContent = `Erro ao procurar letra: ${e.message || e}

O player não foi afetado.`;
    toast("Erro ao procurar letra. O player continua normal.", "bad");
  }
}

function activateTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  renderList();
}

function exportJson() {
  const data = state.tab === "queue" ? state.queue : activeList();
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "spotify_golden_export.json";
  a.click();
  URL.revokeObjectURL(a.href);
}

async function exportCsv() {
  const tracks = (state.tab === "queue" ? state.queue : activeList()).filter(x => x.type === "track");
  if (!tracks.length) return toast("Só posso exportar CSV de músicas.", "bad");
  const r = await fetch("/api/export/csv", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tracks }) });
  const blob = await r.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "spotify_golden_export.csv";
  a.click();
  URL.revokeObjectURL(a.href);
}

function clearActive() {
  if (state.tab === "queue") state.queue = [];
  else if (state.tab === "favorites") state.favorites = [];
  else if (state.tab === "history") state.history = [];
  else state.results = { tracks: [], albums: [], artists: [], playlists: [], shows: [], episodes: [] };
  saveStore();
  renderList();
}


async function loadFeaturedPlaylist(url, name = "Playlist") {
  toast(`A carregar <b>${escapeHtml(name)}</b> diretamente pelo link oficial Spotify...`, "info");
  try {
    const data = await api(`/api/resolve?value=${encodeURIComponent(url)}&type=playlist&max_tracks=150`);
    if (!data.ok) {
      toast(`<b>Erro ao carregar ${escapeHtml(name)}:</b> ${escapeHtml(data.error || "não consegui resolver a playlist")}`, "bad");
      return;
    }
    const count = (data.entity && data.entity.tracks || []).length;
    await handleResolvedEntity(data.entity);
    if (count) {
      activateTab("queue");
      toast(`<b>${escapeHtml(name)}</b> carregada na fila com <b>${count}</b> faixas.`, "ok");
    }
  } catch (e) {
    toast(`<b>Erro:</b> ${escapeHtml(e.message || e)}`, "bad");
  }
}

function bindEvents() {
  els.searchBtn.addEventListener("click", search);
  els.searchInput.addEventListener("keydown", e => { if (e.key === "Enter") search(); });
  document.querySelectorAll(".chip").forEach(btn => btn.addEventListener("click", () => {
    els.searchInput.value = btn.dataset.demo;
    if (btn.dataset.types) els.typeSelect.value = btn.dataset.types;
    search();
  }));
  document.querySelectorAll(".playlist-chip").forEach(btn => btn.addEventListener("click", () => {
    loadFeaturedPlaylist(btn.dataset.url, btn.dataset.name || btn.textContent.trim());
  }));
  document.querySelectorAll(".tab").forEach(btn => btn.addEventListener("click", () => activateTab(btn.dataset.tab)));
  els.playPreviewBtn.addEventListener("click", playPreview);
  els.youtubeBtn.addEventListener("click", loadYoutube);
  if (els.lyricsBtn) els.lyricsBtn.addEventListener("click", loadLyrics);
  if (els.lyricsCloseBtn) els.lyricsCloseBtn.addEventListener("click", () => els.lyricsPanel.classList.remove("show"));
  if (els.youtubeCloseBtn) els.youtubeCloseBtn.addEventListener("click", () => { destroyYoutubePlayer(); els.youtubeBox.classList.remove("show"); });
  if (els.previewProgress) {
    els.previewProgress.addEventListener("input", () => {
      const dur = els.audioPlayer.duration || 0;
      if (dur > 0) els.audioPlayer.currentTime = (Number(els.previewProgress.value) / 100) * dur;
      updatePreviewUi();
    });
  }
  els.nextBtn.addEventListener("click", nextTrack);
  els.prevBtn.addEventListener("click", prevTrack);
  els.favBtn.addEventListener("click", toggleFavorite);
  els.jsonBtn.addEventListener("click", exportJson);
  els.csvBtn.addEventListener("click", exportCsv);
  els.clearBtn.addEventListener("click", clearActive);
  if (els.audioPlayer) {
    els.audioPlayer.addEventListener("timeupdate", updatePreviewUi);
    els.audioPlayer.addEventListener("loadedmetadata", updatePreviewUi);
    els.audioPlayer.addEventListener("play", updatePreviewUi);
    els.audioPlayer.addEventListener("pause", updatePreviewUi);
    els.audioPlayer.addEventListener("ended", () => { updatePreviewUi(); nextTrack(); });
  }
}

bindEvents();
health();
renderList();
