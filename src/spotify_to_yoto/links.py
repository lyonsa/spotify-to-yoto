"""Spotify and YouTube links as people paste them, made into one plain form."""
import re
from pathlib import Path

LINK = re.compile(r"^https?://open\.spotify\.com/(?:intl-[\w-]+/)?(\w+)/([A-Za-z0-9]+)/?(?:\?.*)?$")
URI = re.compile(r"^spotify:(\w+):([A-Za-z0-9]+)$")
YOUTUBE_HOST = r"^https?://(?:(?:www|m|music)\.)?youtube\.com/"
# A playlist page, or a song played from a playlist (its link carries the playlist too).
YOUTUBE_PLAYLIST = re.compile(YOUTUBE_HOST + r"(?:playlist|watch)\?(?:.*&)?list=([\w-]+)")
YOUTUBE_SONG = re.compile(r"^https?://(?:(?:(?:www|m|music)\.)?youtube\.com/watch\?(?:.*&)?v=|youtu\.be/)([\w-]+)")


class LinkError(Exception):
    pass


def _parse(link):
    link = link.strip()
    m = LINK.match(link) or URI.match(link)
    if not m:
        raise LinkError(f"{link} isn't a Spotify or YouTube link.")
    return m.group(1), m.group(2)


def is_youtube(url):
    """Whether a playlist or song link (in its plain form) is YouTube's, not Spotify's."""
    return bool(YOUTUBE_PLAYLIST.match(url) or YOUTUBE_SONG.match(url))


def youtube_song(link):
    """A YouTube or YouTube Music song link in YouTube Music's form, or None if it isn't one."""
    m = YOUTUBE_SONG.match(link.strip())
    return f"https://music.youtube.com/watch?v={m.group(1)}" if m else None


def playlist_url(link):
    m = YOUTUBE_PLAYLIST.match(link.strip())
    if m:
        return f"https://music.youtube.com/playlist?list={m.group(1)}"
    if YOUTUBE_SONG.match(link.strip()):
        raise LinkError(f"{link.strip()} isn't a playlist: it's a YouTube song.")
    kind, item = _parse(link)
    if kind != "playlist":
        raise LinkError(f"{link.strip()} isn't a playlist: it's a Spotify {kind}.")
    return f"https://open.spotify.com/playlist/{item}"


def track_url(link):
    """A song as a playlist folder keys it: its Spotify link, or for a YouTube playlist its YouTube Music link."""
    youtube = youtube_song(link)
    if youtube:
        return youtube
    kind, item = _parse(link)
    if kind != "track":
        raise LinkError(f"{link.strip()} isn't a song: it's a Spotify {kind}.")
    return f"https://open.spotify.com/track/{item}"


def expand(args):
    """Playlist links from the command line: each one a link, or a text file with one link a line."""
    found = []
    for arg in args:
        path = Path(arg).expanduser()
        if not arg.strip().lower().startswith(("http", "spotify:")) and path.is_file():
            lines = path.read_text(encoding="utf-8").splitlines()
            items = [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]
        else:
            items = [arg]
        for item in items:
            url = playlist_url(item)
            if url not in found:
                found.append(url)
    return found
