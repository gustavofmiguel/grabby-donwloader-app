import copy
import json
from pathlib import Path
import tempfile
import unittest

from datetime import date
from grabby.core import Config, DEFAULTS, DEFAULT_OPTIONS, Engine, audio_tracks, engine_age, platform, progress, validate_options, validate_url


class CoreTests(unittest.TestCase):
    def test_platform_matches_host_not_substring(self):
        self.assertEqual(platform('https://vm.tiktok.com/123'), 'TikTok')
        self.assertEqual(platform('https://instagram.com.evil.test/video'), 'Outras')
        self.assertEqual(platform('https://fb.watch/123'), 'Facebook')
        self.assertEqual(platform('https://youtu.be/test'), 'YouTube')

    def test_invalid_urls(self):
        for value in ('file:///secret', '--exec=bad', 'https://', 'https://user:password@example.com'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_url(value)

    def test_audio_formats_reject_video(self):
        with self.assertRaises(ValueError):
            validate_options({'mode': 'audio', 'format': 'mp4'})

    def test_config_persistence_and_relative_path(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Config(directory)
            data = copy.deepcopy(config.data)
            data.update(subfolders=True, destination='downloads')
            config.save(data)
            reloaded = Config(directory)
            self.assertTrue(reloaded.data['subfolders'])
            self.assertEqual(reloaded.destination(data, 'https://youtube.com/watch?v=x'), Path(directory).resolve() / 'downloads' / 'YouTube')
            self.assertFalse(Path(directory, 'config.json.tmp').exists())

    def test_legacy_presets_are_removed_without_losing_user_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Config(directory)
            config.save({**DEFAULTS, 'destination':'meus videos', 'browser':'firefox',
                         'presets':{'antigo':DEFAULT_OPTIONS}, 'preset':'antigo'})
            data = Config(directory).data
            self.assertNotIn('presets', data)
            self.assertNotIn('preset', data)
            self.assertEqual(data['destination'], 'meus videos')
            self.assertNotIn('browser', data)

    def test_invalid_config_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, 'config.json')
            path.write_text('{broken')
            self.assertTrue(Config(directory).warning)
            self.assertEqual(path.read_text(), '{broken')

    def test_settings_of_removed_features_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'config.json').write_text(json.dumps(
                {'sources': [{'url': 'x'}], 'fallback': True, 'browser': 'firefox', 'destination': 'meus videos'}))
            config = Config(directory)
            self.assertFalse(config.warning)
            self.assertEqual(config.data['destination'], 'meus videos')
            self.assertFalse({'sources', 'fallback', 'browser'} & set(config.data))

    def test_reject_path_template(self):
        for value in ('../%(ext)s', r'foo\%(ext)s', 'video.mp4'):
            with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
                Config(directory).save({**DEFAULTS, 'filename': value})

    def test_command_preserves_url_as_one_argument(self):
        url = 'https://youtube.com/watch?v=x&list=abc'
        args = Engine().command(url, {**DEFAULT_OPTIONS, 'resolution':'1080', 'format':'mp4'}, DEFAULTS, Path('output'))
        self.assertEqual(args[-2:], ['--', url])
        self.assertIn('--ignore-config', args)
        self.assertIn('--no-playlist', args)
        self.assertIn('--no-simulate', args)
        self.assertIn('bv[height<=?1080][ext=mp4]+ba[ext=m4a]/bv[height<=?1080][ext=mp4]+ba/b[height<=?1080][ext=mp4]'
                      '/bv[height<=?1080]+ba/b[height<=?1080]', args)

    def test_audio_command_never_reads_browser_cookies(self):
        args = Engine().command('https://instagram.com/reel/test', {**DEFAULT_OPTIONS, 'mode': 'audio', 'format': 'm4a'},
                                     {**DEFAULTS, 'browser': 'firefox'}, Path('output'))
        self.assertEqual(args[args.index('--audio-format') + 1], 'm4a')
        self.assertFalse([a for a in args if 'cookies' in a])

    def test_watermark_has_filtered_preference_and_fallback(self):
        args = Engine().command('https://tiktok.com/@test/video/123', {**DEFAULT_OPTIONS, 'watermark': True, 'resolution':'1080', 'format':'mp4'}, DEFAULTS, Path('output'))
        selection = args[args.index('-f') + 1]
        self.assertIn('format_note', selection)
        self.assertTrue(selection.endswith('/bv[height<=?1080]+ba/b[height<=?1080]'))

    def test_default_downloads_do_not_limit_quality(self):
        args = Engine().command('https://example.com/video', {**DEFAULT_OPTIONS, 'format': 'mkv'}, DEFAULTS, Path('output'))
        self.assertEqual(args[args.index('-f')+1], 'bv+ba/b')
        self.assertEqual(DEFAULT_OPTIONS['resolution'], 'best')
        self.assertEqual(DEFAULT_OPTIONS['quality'], 'high')
        args = Engine().command('https://example.com/audio', {**DEFAULT_OPTIONS, 'mode':'audio', 'format':'best'}, DEFAULTS, Path('output'))
        self.assertEqual(args[args.index('--audio-format')+1], 'best')
        self.assertEqual(args[args.index('--audio-quality')+1], '0')

    def test_extra_options_are_opt_in(self):
        args = Engine().command('https://example.com/v', DEFAULT_OPTIONS, DEFAULTS, Path('output'))
        for flag in ('--embed-metadata', '--embed-thumbnail', '--embed-subs', '--yes-playlist', '--ignore-errors'):
            self.assertNotIn(flag, args)
        self.assertEqual(args[args.index('-o') + 1], DEFAULTS['filename'])

    def test_metadata_subtitles_and_playlist_arguments(self):
        options = {**DEFAULT_OPTIONS, 'metadata': True, 'subtitles': True, 'playlist': True, 'format': 'mp4'}
        args = Engine().command('https://example.com/list', options, DEFAULTS, Path('output'))
        for flag in ('--embed-metadata', '--embed-thumbnail', '--embed-subs', '--yes-playlist', '--ignore-errors'):
            self.assertIn(flag, args)
        self.assertNotIn('--no-playlist', args)
        self.assertNotIn('--write-subs', args)  # would leave .vtt files next to the video
        self.assertTrue(args[args.index('-o') + 1].startswith('%(playlist_index&{} - |)s'))

    def test_webm_skips_unsupported_thumbnail(self):
        options = {**DEFAULT_OPTIONS, 'metadata': True, 'format': 'webm'}
        args = Engine().command('https://example.com/v', options, DEFAULTS, Path('output'))
        self.assertIn('--embed-metadata', args)
        self.assertNotIn('--embed-thumbnail', args)

    def test_audio_never_embeds_subtitles(self):
        options = validate_options({**DEFAULT_OPTIONS, 'mode': 'audio', 'format': 'mp3', 'subtitles': True})
        self.assertFalse(options['subtitles'])

    def test_video_sort_prefers_original_language_over_bitrate(self):
        # Auto-dubbed tracks can have a higher bitrate than the original one.
        for quality in ('high', 'balanced', 'small'):
            args = Engine().command('https://youtube.com/watch?v=x', {**DEFAULT_OPTIONS, 'quality': quality},
                                         DEFAULTS, Path('output'))
            self.assertTrue(args[args.index('-S') + 1].startswith('lang,'))

    def test_chosen_audio_language_with_fallback(self):
        args = Engine().command('https://youtube.com/watch?v=x', {**DEFAULT_OPTIONS, 'audio_lang': 'pt', 'format': 'mp4'},
                                     DEFAULTS, Path('output'))
        self.assertEqual(args[args.index('-f') + 1],
                         'bv[ext=mp4]+ba[ext=m4a][language=pt]/b[ext=mp4][language=pt]/bv[ext=mp4]+ba[ext=m4a]'
                         '/bv[ext=mp4]+ba/b[ext=mp4]/bv+ba/b')
        args = Engine().command('https://youtube.com/watch?v=x',
                                     {**DEFAULT_OPTIONS, 'mode': 'audio', 'format': 'mp3', 'audio_lang': 'zh-Hans'},
                                     DEFAULTS, Path('output'))
        self.assertEqual(args[args.index('-f') + 1], 'ba[language=zh-Hans]/ba/b')

    def test_audio_language_is_validated(self):
        self.assertEqual(validate_options({**DEFAULT_OPTIONS, 'audio_lang': 'en-US'})['audio_lang'], 'en-US')
        for value in ('pt]+b', 'pt/b', 'x', 3, '../pt'):
            with self.assertRaises(ValueError):
                validate_options({**DEFAULT_OPTIONS, 'audio_lang': value})

    def test_audio_tracks_lists_languages_original_first(self):
        info = {'formats': [
            {'language': 'pt', 'acodec': 'opus', 'vcodec': 'none', 'language_preference': -1, 'format_note': 'Portuguese, medium'},
            {'language': 'en-US', 'acodec': 'opus', 'vcodec': 'none', 'language_preference': 10, 'format_note': 'English (US) original (default)'},
            {'language': 'es', 'acodec': 'mp4a', 'vcodec': 'none', 'format_note': 'Español - dubbed'},
            {'language': 'pt', 'acodec': 'mp4a', 'vcodec': 'none', 'format_note': 'Português - dubbed'},
            {'language': None, 'acodec': 'none', 'vcodec': 'vp9'},
            {'language': 'bad]', 'acodec': 'opus'},
        ]}
        self.assertEqual(audio_tracks(info), [
            dict(lang='en-US', original=True, dubbed=False),
            dict(lang='es', original=False, dubbed=True),
            dict(lang='pt', original=False, dubbed=True),
        ])
        self.assertEqual(audio_tracks({}), [])

    def test_probe_command_only_reads_metadata(self):
        args = Engine().probe_command('https://youtube.com/watch?v=x&list=y')
        for flag in ('-J', '--skip-download', '--no-playlist', '--ignore-config'):
            self.assertIn(flag, args)
        self.assertEqual(args[-2:], ['--', 'https://youtube.com/watch?v=x&list=y'])
        self.assertFalse([a for a in args if 'cookies' in a])

    def test_engine_age(self):
        today = date(2026, 11, 21)
        self.assertEqual(engine_age('2026.08.19', today), 94)
        self.assertEqual(engine_age('2026.11.20.123456', today), 1)
        self.assertIsNone(engine_age('Não instalado', today))
        self.assertIsNone(engine_age('2026.13.40', today))

    def test_progress_known_unknown_and_invalid(self):
        p = progress('GRABBY_PROGRESS:' + json.dumps(dict(downloaded_bytes=50, total_bytes=100, speed=20, eta=2)))
        self.assertEqual(p['percent'], 50)
        self.assertIsNone(progress('GRABBY_PROGRESS:{"downloaded_bytes":50}')['percent'])
        self.assertIsNone(progress('GRABBY_PROGRESS:bad'))
        self.assertIsNone(progress('[download] not protocol'))


if __name__ == '__main__':
    unittest.main()
