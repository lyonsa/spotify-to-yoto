import tempfile
import unittest
from pathlib import Path

from spotify_to_yoto import links

PLAYLIST = "https://open.spotify.com/playlist/1A2b3C4d5E6f7G8h9I0jKl"


class PlaylistUrlTest(unittest.TestCase):
    def test_playlist_url_strips_query(self):
        self.assertEqual(links.playlist_url(PLAYLIST + "?si=abc123"), PLAYLIST)

    def test_playlist_url_takes_uri_and_intl_path(self):
        self.assertEqual(links.playlist_url("spotify:playlist:1A2b3C4d5E6f7G8h9I0jKl"), PLAYLIST)
        self.assertEqual(links.playlist_url("https://open.spotify.com/intl-de/playlist/1A2b3C4d5E6f7G8h9I0jKl/"),
                         PLAYLIST)

    def test_album_link_is_refused(self):
        with self.assertRaises(links.LinkError) as err:
            links.playlist_url("https://open.spotify.com/album/1A2B")
        self.assertIn("isn't a playlist", str(err.exception))

    def test_junk_is_refused(self):
        with self.assertRaises(links.LinkError) as err:
            links.playlist_url("hello")
        self.assertIn("hello", str(err.exception))

    def test_track_url(self):
        self.assertEqual(links.track_url("https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC?si=x"),
                         "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC")
        with self.assertRaises(links.LinkError):
            links.track_url(PLAYLIST)


class ExpandTest(unittest.TestCase):
    def test_expand_reads_a_file_of_links(self):
        other = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
        with tempfile.TemporaryDirectory() as tmp:
            listing = Path(tmp) / "playlists.txt"
            listing.write_text(f"# Our lists\n\n{PLAYLIST}?si=1\n{other}\n{PLAYLIST}\n", encoding="utf-8")
            self.assertEqual(links.expand([str(listing)]), [PLAYLIST, other])

    def test_expand_mixes_links_and_files(self):
        other = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
        with tempfile.TemporaryDirectory() as tmp:
            listing = Path(tmp) / "more.txt"
            listing.write_text(other + "\n", encoding="utf-8")
            self.assertEqual(links.expand([PLAYLIST, str(listing)]), [PLAYLIST, other])


if __name__ == "__main__":
    unittest.main()


class YouTubeLinkTest(unittest.TestCase):
    def test_youtube_music_playlist(self):
        self.assertEqual(links.playlist_url("https://music.youtube.com/playlist?list=PLc4tn-WbaHQ4&drli=1"),
                         "https://music.youtube.com/playlist?list=PLc4tn-WbaHQ4")

    def test_youtube_playlist_and_song_played_from_one(self):
        want = "https://music.youtube.com/playlist?list=PLabc_1"
        self.assertEqual(links.playlist_url("https://www.youtube.com/playlist?list=PLabc_1"), want)
        self.assertEqual(links.playlist_url("https://www.youtube.com/watch?v=x1&list=PLabc_1&index=3"), want)

    def test_youtube_song_is_not_a_playlist(self):
        with self.assertRaises(links.LinkError) as err:
            links.playlist_url("https://youtu.be/abc")
        self.assertIn("isn't a playlist", str(err.exception))

    def test_is_youtube(self):
        self.assertTrue(links.is_youtube("https://music.youtube.com/playlist?list=PL1"))
        self.assertTrue(links.is_youtube("https://music.youtube.com/watch?v=x"))
        self.assertFalse(links.is_youtube(PLAYLIST))

    def test_track_url_takes_a_youtube_song(self):
        self.assertEqual(links.track_url("https://youtu.be/Lr0UOKd1dd0?si=q"),
                         "https://music.youtube.com/watch?v=Lr0UOKd1dd0")
        self.assertEqual(links.track_url("https://www.youtube.com/watch?v=Lr0UOKd1dd0&list=PL1"),
                         "https://music.youtube.com/watch?v=Lr0UOKd1dd0")

    def test_expand_takes_youtube_links(self):
        self.assertEqual(links.expand(["https://music.youtube.com/playlist?list=PL1&si=z"]),
                         ["https://music.youtube.com/playlist?list=PL1"])
