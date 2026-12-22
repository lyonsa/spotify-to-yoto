"""Reads a YouTube or YouTube Music playlist through yt-dlp: its name, cover, and songs in order. Each song is its
own upload, so nothing is matched: the sync downloads that upload, as it does a song the user fixed.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import yt_dlp
from spotdl.types.song import Song

from spotify_to_yoto import download
from spotify_to_yoto.matcher import Match, plain
from spotify_to_yoto.spotify import Playlist, SongInfo, SpotifyFailure

SOURCE = "YouTube"
LOOKUPS_AT_ONCE = 8
TOPIC = re.compile(r"\s+-\s+Topic$")
# A music video's title says what it is: "(Official Video)", "[Official Lyric Video]", "[MV] ".
VIDEO_WORDS = r"official|lyrics?|video|audio|mv|m/v|hd|4k|visuali[sz]er"
VIDEO_TAG = re.compile(r"\s*[\(\[][^\)\]]*\b(?:" + VIDEO_WORDS + r")\b[^\)\]]*[\)\]]", re.IGNORECASE)
MV_FRONT = re.compile(r"^\s*\[(?:mv|m/v)\]\s*", re.IGNORECASE)


class _Silent:
    """yt-dlp prints its errors even when quiet; a video it won't give is reported in the report instead."""

    def debug(self, msg):
        pass

    info = warning = error = debug


def _options(signed_in=True, **more):
    # The sign-in, when Premium is on, also opens songs YouTube keeps for signed-in or Premium listeners.
    sign_in = download.sign_in_options() if signed_in else {}
    return {"quiet": True, "no_warnings": True, "skip_download": True, "logger": _Silent(), **sign_in, **more}


def _listing(url):
    """Read signed out first: signed in, YouTube leaves private videos out of the listing, and with them their
    places and links, which a fix needs. A private playlist of the user's own needs the sign-in."""
    error = None
    for signed_in in (False, True):
        try:
            with yt_dlp.YoutubeDL(_options(signed_in, extract_flat="in_playlist")) as ydl:
                return ydl.extract_info(url, download=False)
        except Exception as exc:  # yt-dlp raises many kinds
            error = exc
    raise SpotifyFailure(f"Couldn't read {url} from YouTube: {error or type(error).__name__}. "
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


def _squashed(name):
    """A name to compare without spaces or punctuation: "carseatheadrest" is "Car Seat Headrest"."""
    return plain(name).replace(" ", "")


def _name_and_artists(info):
    """YouTube Music's own track and artists; for a music video, its title without what says it's a video
    ("(Official Video)") or the artist in front ("Artist - "), and its channel."""
    channel = TOPIC.sub("", info.get("channel") or info.get("uploader") or "").strip()
    artists = _unique(info.get("artists") or ([info["artist"]] if info.get("artist") else []))
    if info.get("track"):
        return info["track"], artists or [channel]
    title = " ".join(VIDEO_TAG.sub("", MV_FRONT.sub("", info.get("title") or "")).split()) or info.get("title") or ""
    front, dash, rest = title.partition(" - ")
    known = [_squashed(n) for n in artists + [channel] if _squashed(n)]
    if dash and rest and any(k in _squashed(front) or _squashed(front) in k for k in known if _squashed(front)):
        # The front is one artist when it's the channel's whole name ("Earth, Wind & Fire"), else several
        # ("Post Malone, Swae Lee" on Post Malone's channel).
        whole = _squashed(front) in known
        return rest.strip('"“”'), artists or ([front] if whole else _unique(re.split(r",\s*|\s+&\s+", front)))
    return title, artists or [channel]


def _cover(thumbnails):
    """The biggest picture, e.g. the playlist's cover."""
    sized = [t for t in thumbnails or [] if t.get("url")]
    return max(sized, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0))["url"] if sized else None


def _song(info, position, length, playlist, url=None):
    """The song, and its upload as a Match. url: the link the song is kept under, if not its upload's own (a fix
    standing in for a gone video)."""
    upload = f"https://music.youtube.com/watch?v={info['id']}"
    url = url or upload
    name, artists = _name_and_artists(info)
    year = info.get("release_year") or int((info.get("upload_date") or "0")[:4]) or None
    duration = int(info.get("duration") or 0)
    # Every field spotDL checks filled in: one left None makes it look the song up on Spotify again.
    song = Song.from_missing_data(
        name=name, artists=artists, artist=artists[0], genres=[], disc_number=1, disc_count=1,
        album_name=info.get("album") or "", album_artist=artists[0], duration=duration, year=year,
        date=str(year or ""), track_number=position, tracks_count=length, song_id=info["id"], explicit=False,
        publisher="", url=url, isrc=None, cover_url=info.get("thumbnail") or _cover(info.get("thumbnails")),
        copyright_text=None, download_url=upload, album_id="", list_name=playlist.get("title"),
        list_url=playlist.get("webpage_url"), list_position=position, list_length=length)
    match = Match(upload, name, artists, info.get("channel"), info.get("album"), float(duration) if duration else None,
                  None)
    return SongInfo(url, name, artists, duration, False, position, song), match


def fetch(url):
    listing = _listing(url)
    entries = [e for e in listing.get("entries") or [] if e and e.get("id")]
    if not entries:
        return Playlist(url, listing.get("title") or "YouTube playlist", None, 0, [], SOURCE, {})
    with ThreadPoolExecutor(max_workers=LOOKUPS_AT_ONCE) as pool:
        details = list(pool.map(lambda e: _details(e["id"]), entries))
    songs, own, gone = [], {}, {}
    for position, (entry, info) in enumerate(zip(entries, details), start=1):
        if info:
            song, match = _song(info, position, len(entries), listing)
            songs.append(song)
            own[song.url] = match
        else:  # reported at its position, as Spotify's unreadable songs are, with its link to fix
            gone[position] = f"https://music.youtube.com/watch?v={entry['id']}"
    name = listing.get("title") or "YouTube playlist"
    return Playlist(url, name, _cover(listing.get("thumbnails")), len(entries), songs, SOURCE, own, gone)


def with_fixes(playlist, fixes):
    """The playlist with each song the user fixed named and tagged from its fix (its title, artists and album,
    not the video's it replaces), and each gone video they fixed back in its place. Either is kept under its
    playlist link and downloaded from the fix."""
    found = {p: link for p, link in (playlist.gone or {}).items() if fixes.get(link)}
    found.update({s.position: s.url for s in playlist.songs if fixes.get(s.url)})
    if not found:
        return playlist
    with ThreadPoolExecutor(max_workers=LOOKUPS_AT_ONCE) as pool:
        details = dict(zip(found, pool.map(lambda p: _details(fixes[found[p]].rsplit("v=", 1)[-1]), found)))
    by_position = {s.position: s for s in playlist.songs}
    gone = dict(playlist.gone or {})
    for position, info in details.items():
        if info:  # a fix YouTube won't describe leaves the song as it was; the download then reports it
            by_position[position], _ = _song(info, position, playlist.length,
                                             {"title": playlist.name, "webpage_url": playlist.url},
                                             url=found[position])
            gone.pop(position, None)
    return playlist._replace(songs=sorted(by_position.values(), key=lambda s: s.position), gone=gone)
