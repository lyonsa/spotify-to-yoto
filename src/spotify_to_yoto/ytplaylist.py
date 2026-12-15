"""Reads a YouTube or YouTube Music playlist through yt-dlp: its name, cover, and songs in order. Each song is its
own upload, so nothing is matched: the sync downloads that upload, as it does a song the user fixed.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import yt_dlp
from spotdl.types.song import Song

from spotify_to_yoto import download
from spotify_to_yoto.matcher import Match
from spotify_to_yoto.spotify import Playlist, SongInfo, SpotifyFailure

SOURCE = "YouTube"
LOOKUPS_AT_ONCE = 8
TOPIC = re.compile(r"\s+-\s+Topic$")


def _options(**more):
    # The sign-in, when Premium is on, also opens songs YouTube keeps for signed-in or Premium listeners.
    return {"quiet": True, "no_warnings": True, "skip_download": True, **download.sign_in_options(), **more}


def _listing(url):
    try:
        with yt_dlp.YoutubeDL(_options(extract_flat="in_playlist")) as ydl:
            return ydl.extract_info(url, download=False)
    except Exception as exc:  # yt-dlp raises many kinds
        raise SpotifyFailure(f"Couldn't read {url} from YouTube: {exc or type(exc).__name__}. "
                             "The playlist must be public or unlisted, or yours with YouTube Premium on.") from None


def _details(video):
    """What YouTube says about one song, or None for a private, deleted or blocked video. process=False: the
    song's details without its streams, which only the download needs."""
    try:
        with yt_dlp.YoutubeDL(_options()) as ydl:
            return ydl.extract_info(f"https://music.youtube.com/watch?v={video}", download=False, process=False)
    except Exception:
        return None


def _unique(names):
    return list(dict.fromkeys(n for n in names if n))


def _name_and_artists(info):
    """YouTube Music's own track and artists; for a music video, its title with any "Artist - " in front taken
    off, and its channel."""
    channel = TOPIC.sub("", info.get("channel") or info.get("uploader") or "")
    artists = _unique(info.get("artists") or ([info["artist"]] if info.get("artist") else []))
    if info.get("track"):
        return info["track"], artists or [channel]
    title = info.get("title") or ""
    front, dash, rest = title.partition(" - ")
    if dash and channel and channel.casefold() in front.casefold():
        return rest, artists or _unique(re.split(r",\s*|\s+&\s+", front))
    return title, artists or [channel]


def _cover(thumbnails):
    """The biggest picture, e.g. the playlist's cover."""
    sized = [t for t in thumbnails or [] if t.get("url")]
    return max(sized, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0))["url"] if sized else None


def _song(info, position, length, playlist):
    url = f"https://music.youtube.com/watch?v={info['id']}"
    name, artists = _name_and_artists(info)
    year = info.get("release_year") or int((info.get("upload_date") or "0")[:4]) or None
    duration = int(info.get("duration") or 0)
    # Every field spotDL checks filled in: one left None makes it look the song up on Spotify again.
    song = Song.from_missing_data(
        name=name, artists=artists, artist=artists[0], genres=[], disc_number=1, disc_count=1,
        album_name=info.get("album") or "", album_artist=artists[0], duration=duration, year=year,
        date=str(year or ""), track_number=position, tracks_count=length, song_id=info["id"], explicit=False,
        publisher="", url=url, isrc=None, cover_url=info.get("thumbnail") or _cover(info.get("thumbnails")),
        copyright_text=None, download_url=url, album_id="", list_name=playlist.get("title"),
        list_url=playlist.get("webpage_url"), list_position=position, list_length=length)
    match = Match(url, name, artists, info.get("channel"), info.get("album"), float(duration) if duration else None,
                  None)
    return SongInfo(url, name, artists, duration, False, position, song), match


def fetch(url):
    listing = _listing(url)
    entries = [e for e in listing.get("entries") or [] if e and e.get("id")]
    if not entries:
        return Playlist(url, listing.get("title") or "YouTube playlist", None, 0, [], SOURCE, {})
    with ThreadPoolExecutor(max_workers=LOOKUPS_AT_ONCE) as pool:
        details = list(pool.map(lambda e: _details(e["id"]), entries))
    songs, own = [], {}
    for position, info in enumerate(details, start=1):
        if info:  # a video YouTube won't give is reported at its position, as Spotify's unreadable songs are
            song, match = _song(info, position, len(entries), listing)
            songs.append(song)
            own[song.url] = match
    name = listing.get("title") or "YouTube playlist"
    return Playlist(url, name, _cover(listing.get("thumbnails")), len(entries), songs, SOURCE, own)
