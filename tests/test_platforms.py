import unittest
from grabby.core import platform


class PlatformTests(unittest.TestCase):
    def test_twitch_and_short_links(self):
        for url, expected in [
            ('https://www.twitch.tv/videos/123', 'Twitch'),
            ('https://clips.twitch.tv/Clip', 'Twitch'),
            ('https://twitch.tv/channel/clip/Clip', 'Twitch'),
            ('https://kick.com/channel/clips', 'Kick'),
            ('https://pin.it/abc', 'Pinterest'),
            ('https://dai.ly/abc', 'Dailymotion'),
            ('https://b23.tv/abc', 'Bilibili'),
            ('https://artist.bandcamp.com/track/song', 'Bandcamp'),
            ('https://bsky.app/profile/user/post/123', 'Bluesky'),
        ]:
            with self.subTest(url=url):
                self.assertEqual(platform(url), expected)

    def test_brand_names_inside_unrelated_hosts_are_not_matches(self):
        for url in ('https://twitch.tv.evil.example/video',
                    'https://nottwitch.tv/video',
                    'https://example.org/?url=https://twitch.tv/',
                    'https://www.twitch.tv@example.org/video'):
            with self.subTest(url=url):
                self.assertEqual(platform(url), 'Outras')
