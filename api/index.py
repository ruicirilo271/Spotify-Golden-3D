# -*- coding: utf-8 -*-
"""
Spotify Golden 3D Super Deus v12 Letras Sem Erro
Lógica inspirada na demo oficial do SpotifyScraper:
- pesquisa anónima com SpotifyScraper
- resolve track/album/artist/playlist com os métodos certos
- playlists e álbuns são hidratados com get_playlist_info/get_album_info quando existem
- previews são obtidos ao abrir a música com get_track, não só pela pesquisa
- YouTube usa vídeos embeddable + alternativas + botão direto
"""

from __future__ import annotations

import csv
import io
import os
import re
import traceback
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import quote, quote_plus

import requests
from flask import Flask, Response, jsonify, render_template, request

try:
    from dotenv import load_dotenv
except Exception:  # pragma: no cover
    load_dotenv = None  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[1]
if load_dotenv:
    load_dotenv(ROOT_DIR / ".env")

SPOTIFY_IMPORT_ERROR = ""
SpotifyClient = None  # type: ignore
MediaError = Exception  # type: ignore

try:
    from spotify_scraper import SpotifyClient as _SpotifyClient  # type: ignore
    try:
        from spotify_scraper import MediaError as _MediaError  # type: ignore
        MediaError = _MediaError  # type: ignore
    except Exception:
        pass
    SpotifyClient = _SpotifyClient  # type: ignore
except Exception as err1:
    try:
        from spotifyscraper import SpotifyClient as _SpotifyClient  # type: ignore
        try:
            from spotifyscraper import MediaError as _MediaError  # type: ignore
            MediaError = _MediaError  # type: ignore
        except Exception:
            pass
        SpotifyClient = _SpotifyClient  # type: ignore
    except Exception as err2:
        SPOTIFY_IMPORT_ERROR = (
            "Não consegui importar SpotifyScraper. "
            f"spotify_scraper: {err1}; spotifyscraper: {err2}. "
            "Instala com: python -m pip install --upgrade spotifyscraper"
        )

app = Flask(
    __name__,
    template_folder=str(ROOT_DIR),
    static_folder=str(ROOT_DIR),
    static_url_path="",
)


def env_clean(name: str, default: str = "") -> str:
    value = os.getenv(name, default).strip()
    bad = {
        "COLOCA_AQUI_A_TUA_YOUTUBE_API_KEY",
        "COLOCA_AQUI_O_TEU_SP_DC",
        "YOUR_API_KEY",
        "PASTE_HERE",
        "NONE",
        "NULL",
    }
    if not value or value.upper() in bad or value.startswith("COLOCA_AQUI"):
        return ""
    return value


YOUTUBE_API_KEY = env_clean("YOUTUBE_API_KEY")
SPOTIFY_SP_DC = env_clean("SPOTIFY_SP_DC")
SPOTIFY_LOCALE = env_clean("SPOTIFY_LOCALE", "pt-PT") or "pt-PT"
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "12") or 12)
DEFAULT_MAX_TRACKS = int(os.getenv("SPOTIFY_MAX_TRACKS", "100") or 100)
YOUTUBE_REGION = env_clean("YOUTUBE_REGION", "PT") or "PT"
LYRICS_TIMEOUT = float(os.getenv("LYRICS_TIMEOUT", "8") or 8)
LYRICS_SHOW_DEBUG = env_clean("LYRICS_SHOW_DEBUG", "0") in {"1", "true", "TRUE", "yes", "YES"}

FEATURED_PLAYLISTS = [
    {
        "key": "today_top_hits",
        "name": "Today's Top Hits",
        "url": "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M",
        "emoji": "🔥",
        "description": "Spotify editorial · hottest 50",
    },
    {
        "key": "top_50_global",
        "name": "Top 50 — Global",
        "url": "https://open.spotify.com/playlist/37i9dQZEVXbMDoHDwVN2tF",
        "emoji": "🌍",
        "description": "Atualização diária global",
    },
    {
        "key": "top_50_usa",
        "name": "Top 50 — USA",
        "url": "https://open.spotify.com/playlist/37i9dQZEVXbLRQDuF5jeBp",
        "emoji": "🇺🇸",
        "description": "Atualização diária EUA",
    },
    {
        "key": "top_songs_global",
        "name": "Top Songs — Global",
        "url": "https://open.spotify.com/playlist/37i9dQZEVXbNG2KDcFcKOF",
        "emoji": "🏆",
        "description": "Atualização semanal global",
    },
]

SPOTIFY_TYPES = {"track", "album", "artist", "playlist", "show", "episode"}


# -----------------------------------------------------------------------------
# Respostas e helpers genéricos
# -----------------------------------------------------------------------------

def ok_response(**payload: Any):
    return jsonify({"ok": True, **payload})


def error_response(message: str, status: int = 200, **payload: Any):
    return jsonify({"ok": False, "error": message, **payload}), status


def clean_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def safe_to_dict(obj: Any) -> Dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if is_dataclass(obj):
        try:
            return asdict(obj)
        except Exception:
            pass
    for method in ("to_dict", "model_dump", "dict"):
        fn = getattr(obj, method, None)
        if callable(fn):
            try:
                data = fn()
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    try:
        return {k: v for k, v in vars(obj).items() if not k.startswith("_")}
    except Exception:
        return {}


def get_attr(obj: Any, name: str, default: Any = None) -> Any:
    try:
        return getattr(obj, name)
    except Exception:
        return default


def dig(data: Any, *paths: str, default: Any = None) -> Any:
    for path in paths:
        cur = data
        valid = True
        for part in path.split("."):
            if isinstance(cur, dict):
                cur = cur.get(part)
            else:
                cur = get_attr(cur, part, None)
            if cur in (None, "", [], {}):
                valid = False
                break
        if valid:
            return cur
    return default


def as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, dict):
        items = value.get("items")
        if isinstance(items, list):
            return items
        return [value]
    return [value]


def image_url_from_images(images: Any) -> str:
    if not images:
        return ""
    if isinstance(images, str):
        return images
    if isinstance(images, dict):
        return clean_text(images.get("url") or images.get("src"))
    candidates = []
    for img in as_list(images):
        if isinstance(img, str):
            candidates.append((9999, img))
        else:
            d = safe_to_dict(img)
            url = clean_text(d.get("url") or d.get("src"))
            size = int(d.get("width") or d.get("height") or 0)
            if url:
                candidates.append((size, url))
    candidates.sort(reverse=True)
    return candidates[0][1] if candidates else ""


def cover_from(data: Dict[str, Any]) -> str:
    candidates = [
        dig(data, "cover_url", "image_url", "artwork_url", "thumbnail_url", "cover", default=""),
        image_url_from_images(data.get("images")),
        image_url_from_images(dig(data, "album.images", default=[])),
        dig(data, "album.cover_url", "album.image_url", default=""),
        image_url_from_images(dig(data, "owner.images", default=[])),
    ]
    for url in candidates:
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            return url
    return ""


def artists_text(value: Any) -> str:
    names: List[str] = []
    for artist in as_list(value):
        if isinstance(artist, str):
            name = artist
        else:
            d = safe_to_dict(artist)
            name = clean_text(d.get("name") or get_attr(artist, "name", ""))
        if name:
            names.append(name)
    return ", ".join(dict.fromkeys(names)) if names else "Artista desconhecido"


def first_url_value(*values: Any) -> str:
    """Extrai o primeiro URL válido de vários formatos possíveis."""
    for value in values:
        if not value:
            continue
        if isinstance(value, str):
            text = value.strip()
            if text.startswith(("http://", "https://")):
                return text
            continue
        if isinstance(value, dict):
            nested = first_url_value(
                value.get("url"),
                value.get("href"),
                value.get("preview_url"),
                value.get("previewUrl"),
                value.get("audioPreviewUrl"),
                value.get("audio_preview_url"),
            )
            if nested:
                return nested
            continue
        if isinstance(value, (list, tuple)):
            nested = first_url_value(*value)
            if nested:
                return nested
    return ""


def preview_from(track_obj: Any, data: Dict[str, Any]) -> str:
    """SpotifyScraper mudou nomes de campos entre versões; tenta todos os formatos conhecidos."""
    return first_url_value(
        data.get("preview_url"),
        data.get("previewUrl"),
        data.get("audio_preview_url"),
        data.get("audioPreviewUrl"),
        data.get("preview"),
        data.get("previewUrls"),
        data.get("audio"),
        data.get("audioPreview"),
        dig(data, "preview.url", "audio.preview_url", "audio.previewUrl", "audioPreview.url", "external_urls.preview_url", "track.preview_url", default=""),
        get_attr(track_obj, "preview_url", ""),
        get_attr(track_obj, "previewUrl", ""),
        get_attr(track_obj, "audio_preview_url", ""),
        get_attr(track_obj, "audioPreviewUrl", ""),
        get_attr(track_obj, "preview", ""),
    )


def duration_text(ms: Any) -> str:
    try:
        total = int(ms) // 1000
        return f"{total // 60}:{total % 60:02d}"
    except Exception:
        return "--:--"


def spotify_url_from(data: Dict[str, Any], entity_type: str) -> str:
    external = data.get("external_urls")
    if isinstance(external, dict) and external.get("spotify"):
        return str(external["spotify"])
    for key in ("spotify_url", "share_url", "url", "href"):
        val = clean_text(data.get(key))
        if "spotify" in val:
            return val
    uri = clean_text(data.get("uri"))
    if uri.startswith("spotify:"):
        parts = uri.split(":")
        if len(parts) >= 3:
            return f"https://open.spotify.com/{parts[1]}/{parts[2]}"
    sid = clean_text(data.get("id"))
    if sid:
        return f"https://open.spotify.com/{entity_type}/{sid}"
    return ""


def detect_spotify_type(value: str) -> str:
    value = value.strip()
    patterns = [
        r"open\.spotify\.com/(track|album|artist|playlist|show|episode)/",
        r"spotify:(track|album|artist|playlist|show|episode):",
        r"^(track|album|artist|playlist|show|episode):",
    ]
    for pattern in patterns:
        m = re.search(pattern, value, re.I)
        if m:
            return m.group(1).lower()
    return ""


def extract_entity_id(value: str) -> str:
    value = value.strip()
    m = re.search(r"open\.spotify\.com/(?:track|album|artist|playlist|show|episode)/([A-Za-z0-9]+)", value)
    if m:
        return m.group(1)
    m = re.search(r"spotify:(?:track|album|artist|playlist|show|episode):([A-Za-z0-9]+)", value)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{16,32}", value):
        return value
    return value


def install_help() -> Dict[str, Any]:
    return {
        "message": "SpotifyScraper não está disponível neste Python.",
        "commands": [
            "python -m pip install --upgrade pip",
            "python -m pip install --upgrade spotifyscraper",
            "python -m pip show spotifyscraper",
        ],
        "note": "Usa sempre python -m pip para instalar no mesmo Python que corre a app.",
        "import_error": SPOTIFY_IMPORT_ERROR,
    }


# -----------------------------------------------------------------------------
# Cliente SpotifyScraper
# -----------------------------------------------------------------------------

def build_client() -> Any:
    if SpotifyClient is None:
        raise RuntimeError("SpotifyScraper não está importado. Instala com: python -m pip install --upgrade spotifyscraper")

    attempts: List[Dict[str, Any]] = []
    if SPOTIFY_SP_DC:
        # Várias formas para compatibilidade entre versões.
        attempts.extend([
            {"cookies": SPOTIFY_SP_DC, "locale": SPOTIFY_LOCALE},
            {"cookies": {"sp_dc": SPOTIFY_SP_DC}, "locale": SPOTIFY_LOCALE},
            {"sp_dc": SPOTIFY_SP_DC, "locale": SPOTIFY_LOCALE},
        ])
    attempts.extend([
        {"locale": SPOTIFY_LOCALE},
        {},
    ])

    last_error: Optional[Exception] = None
    for kwargs in attempts:
        try:
            return SpotifyClient(**kwargs)  # type: ignore[misc]
        except TypeError as exc:
            last_error = exc
            continue
    raise RuntimeError(f"Não consegui iniciar SpotifyClient: {last_error}")


@contextmanager
def spotify_client() -> Iterator[Any]:
    client = build_client()
    if hasattr(client, "__enter__") and hasattr(client, "__exit__"):
        with client as managed:
            yield managed
        return
    try:
        yield client
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass



# -----------------------------------------------------------------------------
# Compatibilidade entre versões do SpotifyScraper
# -----------------------------------------------------------------------------

def call_spotify(client: Any, method_names: Sequence[str], value: str, **kwargs: Any) -> Any:
    """Chama o primeiro método existente, com fallbacks de assinatura.

    As versões recentes dos docs usam get_playlist_info/get_album_info/get_track_info.
    Algumas versões antigas usam get_playlist/get_album/get_track. Esta função tenta ambos.
    """
    last_error: Optional[Exception] = None
    clean_kwargs = {k: v for k, v in kwargs.items() if v not in (None, "", [], {})}
    variants = []
    if clean_kwargs:
        variants.append(clean_kwargs)
    if "locale" in clean_kwargs:
        reduced = dict(clean_kwargs)
        reduced.pop("locale", None)
        variants.append(reduced)
    if "max_tracks" in clean_kwargs:
        reduced = dict(clean_kwargs)
        reduced.pop("max_tracks", None)
        variants.append(reduced)
    variants.append({})

    for name in method_names:
        fn = getattr(client, name, None)
        if not callable(fn):
            continue
        for kw in variants:
            try:
                return fn(value, **kw)
            except TypeError as exc:
                last_error = exc
                continue
            except Exception as exc:
                last_error = exc
                # Se o método existe mas falhou por rede/extração, tenta o próximo método também.
                break
    raise RuntimeError(f"Nenhum método SpotifyScraper funcionou para {method_names}: {last_error}")


def sequence_from_any(value: Any) -> List[Any]:
    """Extrai uma lista a partir de listas, dicts com items, objetos com items/tracks, etc."""
    if value in (None, "", [], {}):
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, dict):
        for key in ("items", "tracks", "contents", "entries"):
            got = value.get(key)
            if isinstance(got, list):
                return got
            if isinstance(got, dict):
                nested = sequence_from_any(got)
                if nested:
                    return nested
        return [value]
    for attr in ("items", "tracks", "contents", "entries"):
        got = get_attr(value, attr, None)
        nested = sequence_from_any(got)
        if nested:
            return nested
    return [value]


def unwrap_track_candidate(item: Any) -> Any:
    """Tira wrappers comuns: playlist item -> track; GraphQL item -> itemV2/data."""
    cur = item
    for _ in range(6):
        d = safe_to_dict(cur)
        changed = False
        for key in ("track", "item", "itemV2", "data", "trackObject"):
            val = d.get(key)
            if val not in (None, "", [], {}):
                cur = val
                changed = True
                break
        if not changed:
            return cur
    return cur


def extract_track_items(container_obj: Any, max_tracks: int) -> List[Any]:
    data = safe_to_dict(container_obj)
    candidates = [
        data.get("tracks"),
        data.get("items"),
        data.get("track_list"),
        data.get("tracklist"),
        data.get("trackList"),
        dig(data, "tracks.items", "content.items", "contents.items", "playlistV2.content.items", "albumUnion.tracks.items", default=None),
        get_attr(container_obj, "tracks", None),
        get_attr(container_obj, "items", None),
    ]
    raw_items: List[Any] = []
    for cand in candidates:
        raw_items = sequence_from_any(cand)
        if raw_items:
            break
    tracks = []
    for item in raw_items[:max_tracks]:
        candidate = unwrap_track_candidate(item)
        d = safe_to_dict(candidate)
        # Ignora episódios/local/nulls vazios.
        if not (d.get("name") or d.get("title") or d.get("id") or get_attr(candidate, "name", None)):
            continue
        tracks.append(candidate)
    return tracks

# -----------------------------------------------------------------------------
# Normalização Spotify
# -----------------------------------------------------------------------------

def normalize_track(track_obj: Any, inherited_album: Optional[Dict[str, Any]] = None, inherited_artist: str = "") -> Dict[str, Any]:
    data = safe_to_dict(track_obj)
    album_obj = get_attr(track_obj, "album", None) or data.get("album") or inherited_album or {}
    album = safe_to_dict(album_obj)
    if inherited_album and not album:
        album = inherited_album
    merged = {**data, "album": album}

    artists_raw = data.get("artists") or get_attr(track_obj, "artists", [])
    artist = artists_text(artists_raw)
    if artist == "Artista desconhecido" and inherited_artist:
        artist = inherited_artist

    title = clean_text(data.get("name") or data.get("title") or get_attr(track_obj, "name", ""), "Música sem nome")
    duration_ms = data.get("duration_ms") or get_attr(track_obj, "duration_ms", None)
    preview_url = preview_from(track_obj, data)
    track_id = clean_text(data.get("id") or get_attr(track_obj, "id", ""))
    album_name = clean_text(album.get("name") or data.get("album_name"), "Álbum desconhecido")

    return {
        "type": "track",
        "id": track_id,
        "uri": clean_text(data.get("uri") or get_attr(track_obj, "uri", "")),
        "name": title,
        "title": title,
        "artist": artist,
        "artists": artist,
        "album": album_name,
        "duration_ms": duration_ms,
        "duration": duration_text(duration_ms),
        "preview_url": preview_url,
        "has_preview": bool(preview_url),
        "cover": cover_from(merged),
        "spotify_url": spotify_url_from(data, "track"),
        "release_date": clean_text(album.get("release_date") or data.get("release_date")),
        "youtube_query": f"{artist} {title} official audio",
        "raw": data,
    }


def normalize_album(album_obj: Any, include_tracks: bool = True, max_tracks: int = DEFAULT_MAX_TRACKS) -> Dict[str, Any]:
    data = safe_to_dict(album_obj)
    name = clean_text(data.get("name") or get_attr(album_obj, "name", ""), "Álbum sem nome")
    artist = artists_text(data.get("artists") or get_attr(album_obj, "artists", []))
    cover = cover_from(data)
    album_info = {"name": name, "images": data.get("images"), "cover_url": cover, "release_date": data.get("release_date")}

    tracks: List[Dict[str, Any]] = []
    if include_tracks:
        for item in extract_track_items(album_obj, max_tracks):
            item_data = safe_to_dict(item)
            if isinstance(item_data.get("track"), dict):
                item = item_data["track"]
            normalized = normalize_track(item, inherited_album=album_info, inherited_artist=artist)
            if normalized.get("title") != "Música sem nome" or normalized.get("id"):
                tracks.append(normalized)

    return {
        "type": "album",
        "id": clean_text(data.get("id") or get_attr(album_obj, "id", "")),
        "uri": clean_text(data.get("uri") or get_attr(album_obj, "uri", "")),
        "name": name,
        "title": name,
        "artist": artist,
        "cover": cover,
        "release_date": clean_text(data.get("release_date")),
        "total_tracks": data.get("total_tracks") or data.get("track_count") or dig(data, "tracks.total", default=len(tracks)),
        "spotify_url": spotify_url_from(data, "album"),
        "tracks": tracks,
        "raw": data,
    }


def normalize_artist(artist_obj: Any) -> Dict[str, Any]:
    data = safe_to_dict(artist_obj)
    name = clean_text(data.get("name") or get_attr(artist_obj, "name", ""), "Artista sem nome")
    return {
        "type": "artist",
        "id": clean_text(data.get("id") or get_attr(artist_obj, "id", "")),
        "uri": clean_text(data.get("uri") or get_attr(artist_obj, "uri", "")),
        "name": name,
        "title": name,
        "artist": "Artista",
        "cover": cover_from(data),
        "genres": data.get("genres") or [],
        "followers": dig(data, "followers.total", "followers", default=None),
        "popularity": data.get("popularity"),
        "spotify_url": spotify_url_from(data, "artist"),
        "raw": data,
    }


def normalize_playlist(playlist_obj: Any, include_tracks: bool = True, max_tracks: int = DEFAULT_MAX_TRACKS) -> Dict[str, Any]:
    data = safe_to_dict(playlist_obj)
    name = clean_text(data.get("name") or get_attr(playlist_obj, "name", ""), "Playlist sem nome")
    owner_obj = data.get("owner") or get_attr(playlist_obj, "owner", None)
    owner = clean_text(
        dig(data, "owner.display_name", "owner.name", "owner.id", default="")
        or get_attr(owner_obj, "display_name", "")
        or get_attr(owner_obj, "name", "")
        or get_attr(owner_obj, "id", "")
    )
    tracks: List[Dict[str, Any]] = []
    if include_tracks:
        for item in extract_track_items(playlist_obj, max_tracks):
            track_candidate = unwrap_track_candidate(item)
            normalized = normalize_track(track_candidate)
            if normalized.get("title") != "Música sem nome" or normalized.get("id"):
                tracks.append(normalized)

    total = (
        data.get("total_tracks")
        or data.get("track_count")
        or data.get("tracks_count")
        or dig(data, "tracks.total", "tracks.total_count", "trackList.total", default=len(tracks))
    )
    return {
        "type": "playlist",
        "id": clean_text(data.get("id") or get_attr(playlist_obj, "id", "")),
        "uri": clean_text(data.get("uri") or get_attr(playlist_obj, "uri", "")),
        "name": name,
        "title": name,
        "artist": owner or "Playlist Spotify",
        "owner": owner or "Spotify",
        "description": clean_text(data.get("description")),
        "cover": cover_from(data),
        "total_tracks": total,
        "track_count": total,
        "spotify_url": spotify_url_from(data, "playlist"),
        "tracks": tracks,
        "raw": data,
    }


def normalize_episode(episode_obj: Any) -> Dict[str, Any]:
    data = safe_to_dict(episode_obj)
    name = clean_text(data.get("name") or get_attr(episode_obj, "name", ""), "Episódio sem nome")
    return {
        "type": "episode",
        "id": clean_text(data.get("id") or get_attr(episode_obj, "id", "")),
        "name": name,
        "title": name,
        "artist": clean_text(dig(data, "show.name", default="Podcast")),
        "cover": cover_from(data),
        "preview_url": clean_text(data.get("preview_url") or get_attr(episode_obj, "preview_url", "")),
        "spotify_url": spotify_url_from(data, "episode"),
        "raw": data,
    }


def normalize_show(show_obj: Any, max_episodes: int = 50) -> Dict[str, Any]:
    data = safe_to_dict(show_obj)
    name = clean_text(data.get("name") or get_attr(show_obj, "name", ""), "Podcast sem nome")
    episodes = []
    for item in as_list(data.get("episodes") or get_attr(show_obj, "episodes", []))[:max_episodes]:
        episodes.append(normalize_episode(item))
    return {
        "type": "show",
        "id": clean_text(data.get("id") or get_attr(show_obj, "id", "")),
        "name": name,
        "title": name,
        "artist": clean_text(data.get("publisher"), "Podcast"),
        "cover": cover_from(data),
        "spotify_url": spotify_url_from(data, "show"),
        "episodes": episodes,
        "raw": data,
    }


def normalize_search(results_obj: Any) -> Dict[str, Any]:
    data = safe_to_dict(results_obj)
    tracks = [normalize_track(t) for t in as_list(get_attr(results_obj, "tracks", None) or data.get("tracks"))]
    albums = [normalize_album(a, include_tracks=False) for a in as_list(get_attr(results_obj, "albums", None) or data.get("albums"))]
    artists = [normalize_artist(a) for a in as_list(get_attr(results_obj, "artists", None) or data.get("artists"))]
    playlists = [normalize_playlist(p, include_tracks=False) for p in as_list(get_attr(results_obj, "playlists", None) or data.get("playlists"))]
    shows = [normalize_show(s, max_episodes=0) for s in as_list(get_attr(results_obj, "shows", None) or data.get("shows"))]
    episodes = [normalize_episode(e) for e in as_list(get_attr(results_obj, "episodes", None) or data.get("episodes"))]
    return {
        "query": clean_text(data.get("query") or get_attr(results_obj, "query", "")),
        "total": data.get("total") or get_attr(results_obj, "total", None),
        "tracks": tracks,
        "albums": albums,
        "artists": artists,
        "playlists": playlists,
        "shows": shows,
        "episodes": episodes,
    }


def count_results(results: Dict[str, Any]) -> int:
    return sum(len(results.get(k, [])) for k in ("tracks", "albums", "artists", "playlists", "shows", "episodes"))


# -----------------------------------------------------------------------------
# YouTube robusto: embeddable + alternativas + direto
# -----------------------------------------------------------------------------

def yt_clean(text: str) -> str:
    text = re.sub(r"&amp;", "&", text or "")
    text = re.sub(r"[^\w\sÀ-ÿ'&-]+", " ", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def yt_score(video: Dict[str, Any], query: str) -> int:
    title = yt_clean(video.get("title", "")).lower()
    channel = yt_clean(video.get("channel", "")).lower()
    q = yt_clean(query).lower()
    score = 0
    for token in q.split():
        if len(token) > 2 and token in title:
            score += 5
    if "official audio" in title:
        score += 40
    if "official video" in title:
        score += 25
    if "topic" in channel or " - topic" in channel:
        score += 30
    if "vevo" in channel:
        score += 20
    bad_words = ["karaoke", "cover", "reaction", "tutorial", "letra", "lyrics", "sped up", "slowed", "nightcore", "remix", "live"]
    for bad in bad_words:
        if bad in title:
            score -= 18
    return score


def youtube_direct_url(query: str) -> str:
    return f"https://www.youtube.com/results?search_query={quote_plus(query)}"


def youtube_details(video_ids: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    if not video_ids:
        return {}
    params = {
        "key": YOUTUBE_API_KEY,
        "part": "snippet,status,contentDetails",
        "id": ",".join(video_ids[:50]),
        "maxResults": min(len(video_ids), 50),
    }
    r = requests.get("https://www.googleapis.com/youtube/v3/videos", params=params, timeout=min(6, REQUEST_TIMEOUT))
    r.raise_for_status()
    data = r.json()
    return {item["id"]: item for item in data.get("items", []) if item.get("id")}


def youtube_search_once(query: str, max_results: int = 8) -> List[Dict[str, Any]]:
    params = {
        "key": YOUTUBE_API_KEY,
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": min(max_results, 25),
        "videoEmbeddable": "true",
        "videoSyndicated": "true",
        "safeSearch": "none",
        "regionCode": YOUTUBE_REGION,
        "relevanceLanguage": "pt",
        "videoCategoryId": "10",  # Music
        "fields": "items(id/videoId,snippet/title,snippet/channelTitle,snippet/thumbnails)"
    }
    r = requests.get("https://www.googleapis.com/youtube/v3/search", params=params, timeout=min(6, REQUEST_TIMEOUT))
    r.raise_for_status()
    items = r.json().get("items", [])
    ids = []
    for item in items:
        vid = dig(item, "id.videoId", default="")
        if vid:
            ids.append(vid)
    details = youtube_details(ids)
    videos: List[Dict[str, Any]] = []
    for item in items:
        vid = dig(item, "id.videoId", default="")
        if not vid:
            continue
        detail = details.get(vid, {})
        status = detail.get("status", {}) if isinstance(detail, dict) else {}
        if status.get("privacyStatus") != "public":
            continue
        if status.get("embeddable") is False:
            continue
        region = dig(detail, "contentDetails.regionRestriction", default={}) or {}
        if isinstance(region, dict):
            blocked = region.get("blocked") or []
            allowed = region.get("allowed") or []
            if YOUTUBE_REGION in blocked:
                continue
            if allowed and YOUTUBE_REGION not in allowed:
                continue
        thumbs = dig(item, "snippet.thumbnails", default={}) or {}
        thumb = dig(thumbs, "maxres.url", "standard.url", "high.url", "medium.url", "default.url", default="")
        title = clean_text(dig(item, "snippet.title", default=query), query)
        channel = clean_text(dig(item, "snippet.channelTitle", default="YouTube"), "YouTube")
        videos.append({
            "video_id": vid,
            "title": title,
            "channel": channel,
            "thumbnail": thumb,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "embed_url": f"https://www.youtube-nocookie.com/embed/{vid}?rel=0&modestbranding=1&playsinline=1",
            "duration": clean_text(dig(detail, "contentDetails.duration", default="")),
            "score": yt_score({"title": title, "channel": channel}, query),
        })
    return sorted(videos, key=lambda x: x["score"], reverse=True)


def youtube_search(query: str, max_results: int = 5) -> Dict[str, Any]:
    query = clean_text(query)
    if not query:
        return {"ok": False, "error": "Pesquisa YouTube vazia."}
    direct = youtube_direct_url(query)
    if not YOUTUBE_API_KEY:
        return {
            "ok": False,
            "needs_api_key": True,
            "query": query,
            "search_url": direct,
            "error": "YOUTUBE_API_KEY não configurada. O botão direto abre o YouTube.",
        }

    base = re.sub(r"\bofficial\s+(audio|video)\b", "", query, flags=re.I).strip()
    queries = list(dict.fromkeys([
        f"{base} official audio",
        f"{base} official video",
        f"{base} topic",
        query,
        base,
    ]))
    found: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    for q in queries:
        try:
            for video in youtube_search_once(q, max_results=10):
                vid = video.get("video_id")
                if vid and (vid not in found or video.get("score", 0) > found[vid].get("score", 0)):
                    found[vid] = video
        except Exception as exc:
            errors.append(str(exc))
    items = sorted(found.values(), key=lambda x: x.get("score", 0), reverse=True)[:max_results]
    if not items:
        return {
            "ok": False,
            "query": query,
            "search_url": direct,
            "error": "Não encontrei vídeos públicos/embeddable para esta música." + (" | ".join(errors[:2]) if errors else ""),
        }
    return {"ok": True, "query": query, "search_url": direct, "best": items[0], "items": items}



# -----------------------------------------------------------------------------
# Letras robustas: LRCLIB primeiro, lyrics.ovh como fallback, sem travar player
# -----------------------------------------------------------------------------

def clean_title_for_lyrics(title: str) -> str:
    text = clean_text(title)
    # Limpa sufixos comuns que confundem APIs de letras.
    text = re.sub(r"\b(feat\.|featuring|ft\.)\b.*$", "", text, flags=re.I).strip()
    text = re.sub(r"\([^)]*(feat|ft|remaster|live|edit|version|sped|slowed|explicit|radio|mono|stereo|deluxe|acoustic)[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"\[[^\]]*(feat|ft|remaster|live|edit|version|sped|slowed|explicit|radio|mono|stereo|deluxe|acoustic)[^\]]*\]", "", text, flags=re.I)
    text = re.sub(r"\s+-\s+(remaster(ed)?|live|radio edit|edit|single version|explicit|clean|mono|stereo|acoustic).*", "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip() or clean_text(title)


def clean_artist_for_lyrics(artist: str) -> str:
    text = clean_text(artist)
    text = re.split(r"\s*(,|&| feat\.? | featuring | ft\.? )\s*", text, maxsplit=1, flags=re.I)[0]
    return re.sub(r"\s+", " ", text).strip() or clean_text(artist)


def strip_lrc_timestamps(text: str) -> str:
    text = text or ""
    text = re.sub(r"\[[0-9]{1,2}:[0-9]{2}(?:\.[0-9]{1,3})?\]", "", text)
    text = re.sub(r"\[(ar|ti|al|by|offset|length):[^\]]*\]", "", text, flags=re.I)
    lines = [line.strip() for line in text.replace("\r", "\n").split("\n")]
    cleaned = []
    previous = None
    for line in lines:
        if not line:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
            continue
        if line != previous:
            cleaned.append(line)
        previous = line
    return "\n".join(cleaned).strip()


def lyrics_candidates(artist: str, title: str) -> Tuple[List[str], List[str]]:
    artist = clean_text(artist)
    title = clean_text(title)
    artist_candidates = list(dict.fromkeys([
        artist,
        clean_artist_for_lyrics(artist),
    ]))
    title_candidates = list(dict.fromkeys([
        title,
        clean_title_for_lyrics(title),
        re.sub(r"\s*\([^)]*\)\s*", " ", title).strip(),
        re.sub(r"\s*\[[^\]]*\]\s*", " ", title).strip(),
    ]))
    return artist_candidates, title_candidates


LYRICS_CACHE: Dict[str, Dict[str, Any]] = {}


def lyrics_cache_key(artist: str, title: str) -> str:
    return f"{normalize_key(artist)}::{normalize_key(title)}"


def lyric_from_lrclib_record(rec: Dict[str, Any]) -> str:
    plain = clean_text(rec.get("plainLyrics") or "")
    synced = clean_text(rec.get("syncedLyrics") or "")
    return strip_lrc_timestamps(plain or synced)


def rank_lrclib_records(records: Any, artist: str, title: str) -> List[Tuple[int, Dict[str, Any], str]]:
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list):
        records = []
    t_norm = normalize_key(title)
    a_norm = normalize_key(artist)
    ranked: List[Tuple[int, Dict[str, Any], str]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        lyric = lyric_from_lrclib_record(rec)
        if not lyric:
            continue
        rec_title = clean_text(rec.get("trackName") or rec.get("name") or "")
        rec_artist = clean_text(rec.get("artistName") or "")
        score = 0
        rec_t_norm = normalize_key(rec_title)
        rec_a_norm = normalize_key(rec_artist)
        if rec_t_norm == t_norm:
            score += 80
        elif t_norm and (t_norm in rec_t_norm or rec_t_norm in t_norm):
            score += 35
        if rec_a_norm == a_norm:
            score += 80
        elif a_norm and (a_norm in rec_a_norm or rec_a_norm in a_norm):
            score += 35
        if rec.get("plainLyrics"):
            score += 10
        if rec.get("syncedLyrics"):
            score += 5
        ranked.append((score, rec, lyric))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked


def lrclib_request(endpoint: str, params: Dict[str, Any], timeout: float) -> requests.Response:
    headers = {
        "User-Agent": "SpotifyGoldenSuperDeus/12.0 (local educational app; contact: local)",
        "Accept": "application/json",
    }
    return requests.get(f"https://lrclib.net{endpoint}", params=params, headers=headers, timeout=timeout)


def lrclib_lookup(artist: str, title: str, duration_ms: Optional[int] = None) -> Dict[str, Any]:
    artist_candidates, title_candidates = lyrics_candidates(artist, title)
    tried: List[str] = []
    errors: List[str] = []
    # No PC deixamos mais tempo; no Vercel podes baixar para 4/5 no .env.
    timeout = max(3.0, min(float(LYRICS_TIMEOUT), 12.0))
    duration = None
    try:
        if duration_ms and int(duration_ms) > 0:
            duration = round(int(duration_ms) / 1000)
    except Exception:
        duration = None

    for a in artist_candidates:
        for t in title_candidates:
            a = clean_text(a)
            t = clean_text(t)
            if not a or not t:
                continue

            # 1) get-cached evita a pesquisa externa lenta do LRCLIB quando possível.
            for endpoint in ("/api/get-cached", "/api/search"):
                params: Dict[str, Any] = {"track_name": t, "artist_name": a}
                if duration:
                    params["duration"] = duration
                tried.append(f"LRCLIB {endpoint}: {a} - {t}")
                try:
                    r = lrclib_request(endpoint, params, timeout=timeout)
                    if r.status_code in (404, 400):
                        continue
                    r.raise_for_status()
                    data = r.json()
                    ranked = rank_lrclib_records(data, a, t)
                    if ranked:
                        _, rec, lyric = ranked[0]
                        return {
                            "ok": True,
                            "provider": "LRCLIB",
                            "artist": clean_text(rec.get("artistName") or a),
                            "title": clean_text(rec.get("trackName") or rec.get("name") or t),
                            "lyrics": lyric,
                            "synced_available": bool(rec.get("syncedLyrics")),
                            "tried": tried,
                        }
                except Exception as exc:
                    # Guardado para debug, mas não mostrado no frontend por defeito.
                    errors.append(f"LRCLIB {endpoint}: {type(exc).__name__}")
                    # Se get-cached der timeout, ainda vale a pena tentar próxima variação; não bloqueia o player.
                    continue

    return {"ok": False, "provider": "LRCLIB", "error": errors[-1] if errors else "Letra não encontrada no LRCLIB.", "tried": tried}


def lyrics_ovh_lookup_raw(artist: str, title: str) -> Dict[str, Any]:
    artist_candidates, title_candidates = lyrics_candidates(artist, title)
    tried: List[str] = []
    last_error = ""
    timeout = max(2.0, min(float(LYRICS_TIMEOUT), 8.0))
    for a in artist_candidates:
        for t in title_candidates:
            a = clean_text(a)
            t = clean_text(t)
            if not a or not t:
                continue
            tried.append(f"lyrics.ovh: {a} - {t}")
            url = f"https://api.lyrics.ovh/v1/{quote(a, safe='')}/{quote(t, safe='')}"
            try:
                r = requests.get(url, timeout=timeout)
                if r.status_code == 404:
                    last_error = "Letra não encontrada no lyrics.ovh."
                    continue
                if r.status_code >= 500:
                    last_error = f"lyrics.ovh HTTP {r.status_code}"
                    continue
                r.raise_for_status()
                data = r.json()
                lyric = clean_text(data.get("lyrics"))
                if lyric:
                    lyric = lyric.replace("\r\n", "\n").replace("\r", "\n").strip()
                    return {"ok": True, "provider": "lyrics.ovh", "artist": a, "title": t, "lyrics": lyric, "tried": tried}
                last_error = clean_text(data.get("error"), "Resposta sem letra no lyrics.ovh.")
            except Exception as exc:
                last_error = f"lyrics.ovh: {type(exc).__name__}"
    return {"ok": False, "provider": "lyrics.ovh", "error": last_error or "Letra não encontrada no lyrics.ovh.", "tried": tried}


def lyrics_lookup(artist: str, title: str, duration_ms: Optional[int] = None, debug: bool = False) -> Dict[str, Any]:
    artist = clean_text(artist)
    title = clean_text(title)
    if not artist or not title:
        return {"ok": False, "error": "Falta artista ou título para procurar a letra."}

    key = lyrics_cache_key(artist, title)
    if key in LYRICS_CACHE:
        cached = dict(LYRICS_CACHE[key])
        cached["cached"] = True
        return cached

    attempts: List[str] = []
    errors: List[str] = []

    first = lrclib_lookup(artist, title, duration_ms=duration_ms)
    attempts.extend(first.get("tried") or [])
    if first.get("ok"):
        first["tried"] = attempts[:10] if (debug or LYRICS_SHOW_DEBUG) else []
        LYRICS_CACHE[key] = dict(first)
        return first
    if first.get("error"):
        errors.append(str(first.get("error")))

    second = lyrics_ovh_lookup_raw(artist, title)
    attempts.extend(second.get("tried") or [])
    if second.get("ok"):
        second["tried"] = attempts[:10] if (debug or LYRICS_SHOW_DEBUG) else []
        LYRICS_CACHE[key] = dict(second)
        return second
    if second.get("error"):
        errors.append(str(second.get("error")))

    search_query = quote_plus(f"{artist} {title} lyrics")
    genius_query = quote_plus(f"{artist} {title}")
    # Resposta limpa: não manda stack trace/timeouts para a interface normal.
    out: Dict[str, Any] = {
        "ok": False,
        "provider": "LRCLIB + lyrics.ovh",
        "error": "Não encontrei a letra automaticamente agora.",
        "friendly_message": "Os fornecedores gratuitos de letras estão lentos ou não têm esta música neste momento.",
        "search_url": f"https://www.google.com/search?q={search_query}",
        "genius_url": f"https://genius.com/search?q={genius_query}",
        "azlyrics_url": f"https://search.azlyrics.com/search.php?q={search_query}",
        "tried": [],
    }
    if debug or LYRICS_SHOW_DEBUG:
        out["details"] = " | ".join(errors[-4:])
        out["tried"] = attempts[:12]
    return out


# Alias antigo para compatibilidade com qualquer chamada interna.
def lyrics_ovh_lookup(artist: str, title: str) -> Dict[str, Any]:
    return lyrics_lookup(artist, title)

# -----------------------------------------------------------------------------
# Rotas Flask
# -----------------------------------------------------------------------------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/health")
def api_health():
    return ok_response(
        app="Spotify Golden 3D Super Deus v12 Letras Sem Erro",
        spotify_scraper_ready=SpotifyClient is not None,
        spotify_import_error=SPOTIFY_IMPORT_ERROR,
        youtube_api_ready=bool(YOUTUBE_API_KEY),
        spotify_cookie_ready=bool(SPOTIFY_SP_DC),
        spotify_locale=SPOTIFY_LOCALE,
        youtube_region=YOUTUBE_REGION,
        lyrics_timeout=LYRICS_TIMEOUT,
        install_help=install_help() if SpotifyClient is None else None,
    )


@app.route("/api/featured-playlists")
def api_featured_playlists():
    return ok_response(playlists=FEATURED_PLAYLISTS)


@app.route("/api/featured-playlist/<key>")
def api_featured_playlist(key: str):
    max_tracks = max(1, min(int(request.args.get("max_tracks", str(DEFAULT_MAX_TRACKS)) or DEFAULT_MAX_TRACKS), 300))
    found = next((p for p in FEATURED_PLAYLISTS if p["key"] == key), None)
    if not found:
        return error_response("Playlist fixa não encontrada.", key=key)
    return api_resolve_internal(found["url"], "playlist", max_tracks)


@app.route("/api/search")
def api_search():
    query = clean_text(request.args.get("q"))
    types_raw = clean_text(request.args.get("types", "track,album,artist,playlist"))
    limit = max(1, min(int(request.args.get("limit", "8") or 8), 20))
    if not query:
        return error_response("Escreve uma música, álbum, artista, playlist ou cola um link Spotify.")

    if "open.spotify.com" in query or query.startswith("spotify:"):
        entity_type = detect_spotify_type(query)
        if entity_type:
            return api_resolve_internal(query, entity_type, DEFAULT_MAX_TRACKS)

    types = tuple(t.strip() for t in types_raw.split(",") if t.strip() in SPOTIFY_TYPES) or ("track", "album", "artist", "playlist")
    try:
        with spotify_client() as client:
            try:
                results_obj = client.search(query, types=types, limit=limit, locale=SPOTIFY_LOCALE)
            except TypeError:
                results_obj = client.search(query, types=types, limit=limit)
        results = normalize_search(results_obj)
        if count_results(results) == 0:
            return error_response("SpotifyScraper não devolveu resultados para essa pesquisa.", query=query, types=types)
        return ok_response(provider="spotify_scraper", mode="search", query=query, types=types, results=results)
    except Exception as exc:
        return error_response(
            f"Erro na pesquisa SpotifyScraper: {exc}",
            query=query,
            traceback=traceback.format_exc().splitlines()[-5:],
            install_help=install_help() if SpotifyClient is None else None,
        )


def api_resolve_internal(value: str, entity_type: str, max_tracks: int):
    try:
        with spotify_client() as client:
            if entity_type == "track":
                raw = call_spotify(client, ("get_track_info", "get_track"), value, locale=SPOTIFY_LOCALE)
                entity = normalize_track(raw)
            elif entity_type == "album":
                raw = call_spotify(client, ("get_album_info", "get_album"), value, locale=SPOTIFY_LOCALE, max_tracks=max_tracks)
                entity = normalize_album(raw, include_tracks=True, max_tracks=max_tracks)
                if not entity.get("tracks") and int(entity.get("total_tracks") or 0) > 0:
                    return error_response(
                        "O álbum foi encontrado, mas esta resposta do SpotifyScraper veio sem lista de faixas. Atualiza o spotifyscraper ou cola o link direto do álbum.",
                        entity=entity,
                        method_hint="Tentei get_album_info/get_album",
                    )
            elif entity_type == "artist":
                raw = call_spotify(client, ("get_artist_info", "get_artist"), value, locale=SPOTIFY_LOCALE)
                entity = normalize_artist(raw)
            elif entity_type == "playlist":
                raw = call_spotify(client, ("get_playlist_info", "get_playlist"), value, locale=SPOTIFY_LOCALE, max_tracks=max_tracks)
                entity = normalize_playlist(raw, include_tracks=True, max_tracks=max_tracks)
                if not entity.get("tracks") and int(entity.get("total_tracks") or 0) > 0:
                    return error_response(
                        "A playlist foi encontrada, mas esta resposta do SpotifyScraper veio sem músicas. Atualiza o spotifyscraper ou cola o link direto da playlist.",
                        entity=entity,
                        method_hint="Tentei get_playlist_info/get_playlist",
                    )
            elif entity_type == "episode":
                raw = call_spotify(client, ("get_episode_info", "get_episode"), value, locale=SPOTIFY_LOCALE)
                entity = normalize_episode(raw)
            elif entity_type == "show":
                raw = call_spotify(client, ("get_show_info", "get_show"), value, locale=SPOTIFY_LOCALE, max_episodes=max_tracks)
                entity = normalize_show(raw, max_episodes=max_tracks)
            else:
                return error_response("Tipo Spotify não suportado.")
        return ok_response(provider="spotify_scraper", mode="resolve", entity=entity)
    except Exception as exc:
        return error_response(
            f"Erro ao resolver {entity_type}: {exc}",
            value=value,
            type=entity_type,
            traceback=traceback.format_exc().splitlines()[-5:],
            install_help=install_help() if SpotifyClient is None else None,
        )


@app.route("/api/resolve")
def api_resolve():
    value = clean_text(request.args.get("value"))
    forced_type = clean_text(request.args.get("type"))
    max_tracks = max(1, min(int(request.args.get("max_tracks", str(DEFAULT_MAX_TRACKS)) or DEFAULT_MAX_TRACKS), 300))
    if not value:
        return error_response("Falta o link/URI/ID do Spotify.")
    entity_type = forced_type if forced_type in SPOTIFY_TYPES else detect_spotify_type(value)
    if not entity_type:
        return error_response("Não consegui detetar o tipo. Usa ?type=track, album, artist ou playlist.")
    return api_resolve_internal(value, entity_type, max_tracks)


@app.route("/api/full-track")
def api_full_track():
    value = clean_text(request.args.get("value") or request.args.get("id"))
    if not value:
        return error_response("Falta o ID/link da música.")
    try:
        with spotify_client() as client:
            track = normalize_track(call_spotify(client, ("get_track_info", "get_track"), value, locale=SPOTIFY_LOCALE))
        return ok_response(track=track)
    except Exception as exc:
        return error_response(f"Não consegui hidratar a música com get_track(): {exc}", value=value)


@app.route("/api/youtube")
def api_youtube():
    query = clean_text(request.args.get("q"))
    limit = max(1, min(int(request.args.get("limit", "5") or 5), 10))
    return jsonify(youtube_search(query, max_results=limit))



@app.route("/api/lyrics")
def api_lyrics():
    artist = clean_text(request.args.get("artist"))
    title = clean_text(request.args.get("title"))
    duration_ms = None
    try:
        duration_ms = int(request.args.get("duration_ms") or 0) or None
    except Exception:
        duration_ms = None
    debug = request.args.get("debug") in {"1", "true", "TRUE", "yes", "YES"}
    return jsonify(lyrics_lookup(artist, title, duration_ms=duration_ms, debug=debug))


@app.route("/api/export/csv", methods=["POST"])
def api_export_csv():
    payload = request.get_json(silent=True) or {}
    tracks = payload.get("tracks") or []
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["title", "artist", "album", "duration", "preview_url", "spotify_url"])
    for t in tracks:
        writer.writerow([
            t.get("title") or t.get("name") or "",
            t.get("artist") or "",
            t.get("album") or "",
            t.get("duration") or "",
            t.get("preview_url") or "",
            t.get("spotify_url") or "",
        ])
    return Response(output.getvalue(), mimetype="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=spotify_golden_export.csv"})


@app.errorhandler(404)
def not_found(_):
    return render_template("index.html")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000") or 5000)
    print("✨ Spotify Golden 3D Super Deus v12 Letras Sem Erro iniciado")
    print(f"🌐 Abre: http://127.0.0.1:{port}")
    if SpotifyClient is None:
        print("⚠️ SpotifyScraper não importado:", SPOTIFY_IMPORT_ERROR)
        print("   Corre: python -m pip install --upgrade spotifyscraper")
    if not YOUTUBE_API_KEY:
        print("ℹ️ Sem YOUTUBE_API_KEY: previews Spotify funcionam; YouTube fica em botão direto.")
    app.run(host="0.0.0.0", port=port, debug=os.getenv("FLASK_DEBUG", "1") == "1")
