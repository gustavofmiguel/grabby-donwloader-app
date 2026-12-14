import hashlib
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from grabby.core import ROOT
from grabby.media import MediaTools, plan, timestamp, HIDDEN
from grabby.history import History


class MediaValidationTests(unittest.TestCase):
    def test_timestamp(self):
        self.assertEqual(timestamp('01:02:03.5'), 3723.5)
        self.assertEqual(timestamp('90'), 90)
        for value in ('1:90', '-1', 'NaN', 'inf', 'a', '1:2:3:4'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                timestamp(value)

    def test_invalid_options_and_missing_streams(self):
        info = dict(path='input.mp4', duration=30, video={}, audio=[])
        for value in ({'mode':'audio'}, {'mode':'unknown'}, {'format':'exe'}, {'start':'40'}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                plan(info, value, 'ffmpeg.exe', 'output')
        info.update(video={'width':320}, audio=[{'index':1}])
        for value in ({'end':'31'}, {'start':'4','end':'3'}, {'track':2}, {'crf':99},
                      {'codec':'copy'}, {'format':'mp4','codec':'vp9'}, {'fps':'300'}, {'rotation':'45'}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                plan(info, value, 'ffmpeg.exe', 'output')


@unittest.skipUnless((ROOT/'bin/ffmpeg.exe').exists(), 'Requires FFmpeg and FFprobe')
class MediaIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.source = cls.root/'original com espaço.mp4'
        result = subprocess.run([str(ROOT/'bin/ffmpeg.exe'), '-v','error','-nostdin','-n',
            '-f','lavfi','-i','testsrc2=size=320x240:rate=24', '-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
            '-t','4','-c:v','libx264','-crf','16','-c:a','aac',str(cls.source)],
            capture_output=True, creationflags=HIDDEN)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors='replace'))
        cls.original_hash = hashlib.sha256(cls.source.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def setUp(self):
        self.media = MediaTools(ROOT)
        self.info = self.media.load(self.source)

    def tearDown(self):
        self.media.shutdown()
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.original_hash)
        self.assertFalse(list(self.root.rglob('*.partial.*')))

    def run_job(self, options):
        self.media.start(self.info['id'], options, str(self.root/'exports'))
        self.media.thread.join(45)
        self.assertFalse(self.media.thread.is_alive(), 'Encoder did not complete')
        state = self.media.snapshot()
        self.assertEqual(state['status'], 'success', state['log'])
        self.assertEqual(state['percent'], 100)
        return self.media.probe(state['output'])

    def test_audio_formats(self):
        for ext in ('mp3','m4a','wav','flac','opus'):
            with self.subTest(format=ext):
                out = self.run_job(dict(mode='audio',format=ext,start='1',end='3',normalize=True))
                self.assertIsNone(out['video'])
                self.assertTrue(out['audio'])
                self.assertAlmostEqual(out['duration'],2,delta=.15)

    def test_video_formats_rotation_and_mute(self):
        alternate = self.root / 'original.mov'
        if not alternate.exists():
            subprocess.run([str(ROOT/'bin/ffmpeg.exe'), '-v','error','-i',str(self.source),'-c','copy',str(alternate)],
                           check=True, capture_output=True, creationflags=HIDDEN)
        for ext,codec in [('mp4','h264'),('mkv','h265'),('webm','vp9'),('mov','h264')]:
            with self.subTest(format=ext):
                self.info = self.media.load(alternate if ext == 'mp4' else self.source)
                out = self.run_job(dict(mode='convert',format=ext,codec=codec,rotation='90',mute=True,
                                        fps='30',start='1',end='2',resolution='480',preset='veryfast'))
                self.assertEqual((out['video']['width'],out['video']['height']),(240,320))
                self.assertFalse(out['audio'])
                self.assertAlmostEqual(out['duration'],1,delta=.15)

    def test_compression_and_unique_outputs(self):
        out = self.run_job(dict(mode='compress',format='mp4',crf=32,resolution='480'))
        self.assertLess(out['size'], self.info['size'])
        again = self.run_job(dict(mode='compress',format='mp4',crf=32,resolution='480'))
        self.assertNotEqual(out['path'], again['path'])
        self.assertTrue(Path(out['path']).is_file())

    def test_same_format_rejected_and_history_records_conversion(self):
        with self.assertRaisesRegex(ValueError, 'diferente'):
            self.media.start(self.info['id'], {'mode':'convert','format':'mp4'})
        self.media.history = History(self.root)
        audio = self.run_job(dict(mode='audio', format='mp3'))
        row = self.media.history.list()[0]
        self.assertEqual((row['operation'],row['source_format'],row['target_format']), ('audio','mp4','mp3'))
        self.info = self.media.load(audio['path'])
        with self.assertRaisesRegex(ValueError, 'diferente'):
            self.media.start(self.info['id'], {'mode':'audio','format':'mp3'})

    def test_progress_cancellation_and_busy_guard(self):
        def realtime(*args):
            command,duration,ext = plan(*args)
            command.insert(command.index('-i'),'-re')
            return command,duration,ext
        with patch('grabby.media.plan',side_effect=realtime):
            self.media.start(self.info['id'],dict(mode='convert',format='mkv'),str(self.root/'cancel'))
        deadline = time.monotonic()+10
        while self.media.snapshot()['percent']<=0 and self.media.thread.is_alive() and time.monotonic()<deadline:
            time.sleep(.05)
        self.assertGreater(self.media.snapshot()['percent'],0)
        self.assertLess(self.media.snapshot()['percent'],100)
        with self.assertRaises(ValueError):
            self.media.start(self.info['id'],{},'')
        with self.assertRaises(ValueError):
            self.media.load(self.source)
        self.media.cancel()
        self.media.thread.join(5)
        self.assertEqual(self.media.snapshot()['status'],'cancelled')
        self.assertFalse(list((self.root/'cancel').iterdir()))

    def test_invalid_file_and_stale_selection(self):
        bad = self.root/'invalid.txt'
        bad.write_text('not media')
        with self.assertRaises(ValueError):
            self.media.load(bad)
        self.assertEqual(self.media.snapshot()['input']['id'],self.info['id'])
        with self.assertRaises(ValueError):
            self.media.start('stale',{},'')


if __name__ == '__main__':
    unittest.main()
