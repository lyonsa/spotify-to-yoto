import unittest
from unittest import mock

from spotify_to_yoto import ytplaylist
from spotify_to_yoto.spotify import SpotifyFailure

URL = "https://music.youtube.com/playlist?list=PL1"
LISTING = {"title": "Daddy -> Ari", "webpage_url": URL,
           "thumbnails": [{"url": "https://small", "width": 10, "height": 10},
                          {"url": "https://big", "width": 300, "height": 200}],
           "entries": [{"id": "a"}, {"id": "gone"}, {"id": "b"}, None]}
DETAILS = {
    "a": {"id": "a", "track": "Everything Stays", "artists": ["Adventure Time", "Olivia Olson", "Olivia Olson"],
          "album": "Adventure Time, Vol.3", "release_year": 2019, "duration": 95, "channel": "Adventure Time - Topic",
          "thumbnail": "https://art/a"},
    "b": {"id": "b", "title": "Post Malone, Swae Lee - Sunflower (Spider-Man)", "channel": "Post Malone",
          "upload_date": "20181018", "duration": 162},
}


class FakeYDL:
    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False, process=True):
        if self.options.get("extract_flat"):
            return LISTING
        video = url.rsplit("v=", 1)[-1]
        if video not in DETAILS:
            raise Exception("Private video")
        return DETAILS[video]


class FetchTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(ytplaylist.yt_dlp, "YoutubeDL", FakeYDL)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_fetch_keeps_positions_and_skips_videos_youtube_wont_give(self):
        got = ytplaylist.fetch(URL)
        self.assertEqual((got.name, got.cover, got.length, got.source), ("Daddy -> Ari", "https://big", 3, "YouTube"))
        self.assertEqual([s.position for s in got.songs], [1, 3])
        first = got.songs[0]
        self.assertEqual((first.url, first.name, first.artists, first.duration),
                         ("https://music.youtube.com/watch?v=a", "Everything Stays", ["Adventure Time", "Olivia Olson"],
                          95))
        self.assertEqual(first.song.download_url, first.url)
        self.assertEqual((first.song.album_name, first.song.year, first.song.cover_url),
                         ("Adventure Time, Vol.3", 2019, "https://art/a"))

    def test_spotdl_needs_no_spotify_lookup(self):
        song = ytplaylist.fetch(URL).songs[0].song
        for field in ("genres", "disc_count", "tracks_count", "track_number", "album_id", "album_artist"):
            self.assertIsNotNone(getattr(song, field), field)

    def test_music_video_title_loses_the_artist_in_front(self):
        second = ytplaylist.fetch(URL).songs[1]
        self.assertEqual((second.name, second.artists, second.song.year),
                         ("Sunflower (Spider-Man)", ["Post Malone", "Swae Lee"], 2018))

    def test_each_song_is_its_own_match(self):
        got = ytplaylist.fetch(URL)
        self.assertEqual(set(got.own), {s.url for s in got.songs})
        self.assertEqual(got.own["https://music.youtube.com/watch?v=a"].album, "Adventure Time, Vol.3")

    def test_unreadable_playlist(self):
        with mock.patch.object(FakeYDL, "extract_info", side_effect=Exception("This playlist does not exist")):
            with self.assertRaises(SpotifyFailure) as err:
                ytplaylist.fetch(URL)
        self.assertIn("from YouTube", str(err.exception))

    def test_sign_in_is_used_when_premium_is_on(self):
        with mock.patch.object(ytplaylist.download, "_browser", {"browser": "dia"}):
            self.assertEqual(ytplaylist._options()["cookiesfrombrowser"], ("dia", None, None, None))
        with mock.patch.object(ytplaylist.download, "_browser", None):
            self.assertNotIn("cookiesfrombrowser", ytplaylist._options())


    def test_gone_videos_keep_their_place_and_link(self):
        got = ytplaylist.fetch(URL)
        self.assertEqual(got.gone, {2: "https://music.youtube.com/watch?v=gone"})

    def test_listing_is_read_signed_out_then_signed_in(self):
        tries = []

        def listing(ydl, url, download=False, process=True):
            if ydl.options.get("extract_flat"):
                tries.append("cookiesfrombrowser" in ydl.options)
                if len(tries) == 1:
                    raise Exception("This playlist is private")
                return LISTING
            return FakeYDL.extract_info(ydl, url, download, process)

        with mock.patch.object(ytplaylist.download, "_browser", {"browser": "dia"}), \
                mock.patch.object(FakeYDL, "extract_info", listing):
            self.assertEqual(ytplaylist.fetch(URL).length, 3)
        self.assertEqual(tries, [False, True])

    def test_a_fix_puts_a_gone_video_back_in_its_place(self):
        playlist = ytplaylist.fetch(URL)
        fixed = ytplaylist.with_fixes(playlist, {"https://music.youtube.com/watch?v=gone":
                                                 "https://music.youtube.com/watch?v=b"})
        self.assertEqual(fixed.gone, {})
        self.assertEqual([s.position for s in fixed.songs], [1, 2, 3])
        back = fixed.songs[1]
        self.assertEqual((back.url, back.song.url, back.song.download_url, back.name),
                         ("https://music.youtube.com/watch?v=gone", "https://music.youtube.com/watch?v=gone",
                          "https://music.youtube.com/watch?v=b", "Sunflower (Spider-Man)"))
        self.assertNotIn(back.url, fixed.own)  # downloaded as a fix

    def test_no_fixes_changes_nothing(self):
        playlist = ytplaylist.fetch(URL)
        self.assertIs(ytplaylist.with_fixes(playlist, {}), playlist)


if __name__ == "__main__":
    unittest.main()
