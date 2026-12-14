import hashlib
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from grabby import images
from grabby.app import App
from grabby.history import History
from grabby.media import MediaTools


class ImageToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / 'imagem original.png'
        pic = Image.new('RGBA', (1200, 800), (90, 100, 110, 0))
        draw = ImageDraw.Draw(pic)
        for x in range(0, 1200, 7):
            draw.rectangle((x, 100, x+3, 700), fill=(100+x%80, 110+x%40, 120, 180))
        pic.save(self.source)
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.history = History(self.root)
        # No bin/ directory: images must work entirely without FFmpeg.
        self.media = MediaTools(self.root, self.history)
        self.info = self.media.load(self.source)

    def tearDown(self):
        self.media.shutdown()
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.digest)
        self.assertFalse(list(self.root.rglob('*.partial.*')))
        self.temp.cleanup()

    def run_job(self, **options):
        self.media.start(self.info['id'], options)
        self.media.thread.join(20)
        self.assertFalse(self.media.thread.is_alive())
        state = self.media.snapshot()
        self.assertEqual(state['status'], 'success', state['log'])
        return state

    def test_detect_content_and_reject_same_format_alias(self):
        renamed = self.root / 'disfarce.mp4'
        renamed.write_bytes(self.source.read_bytes())
        info = self.media.probe(renamed)
        self.assertEqual((info['kind'], info['source_format']), ('image', 'png'))
        with self.assertRaisesRegex(ValueError, 'diferente'):
            self.media.start(self.info['id'], {'mode':'image_convert', 'format':'png'})
        with self.assertRaisesRegex(ValueError, 'diferente'):
            images.validate({'source_format':'jpeg'}, {'mode':'image_convert', 'format':'jpg'})

    def test_real_formats_dimensions_transparency_and_history(self):
        for ext in ('jpg', 'webp', 'tiff', 'bmp', 'png'):
            with self.subTest(format=ext):
                mode = 'image_compress' if ext == 'png' else 'image_convert'
                state = self.run_job(mode=mode, format=ext, image_max=640, image_quality=100)
                with Image.open(state['output']) as out:
                    self.assertEqual(out.format, images.FORMATS[ext])
                    self.assertEqual(out.size, (640, 427))
                    if ext in ('jpg', 'bmp'):
                        self.assertGreater(min(out.convert('RGB').getpixel((0, 0))), 250)
                    else:
                        self.assertEqual(out.convert('RGBA').getpixel((0, 0))[3], 0)
                row = History(self.root).get(state['history_id'])
                self.assertEqual((row['kind'], row['operation'], row['source_format'], row['target_format']),
                                 ('tool', mode, 'png', ext))
                self.assertEqual(row['input_path'], self.source.name)
                self.assertNotIn(row['input_path'], row['files'])
                # Accept another file immediately after finishing.
                self.info = self.media.load(self.source)
                self.assertEqual(self.media.snapshot()['status'], 'idle')

    def test_reduction_and_enhancement_preserve_original_and_alpha(self):
        uncompressed = self.root / 'uncompressed.png'
        with Image.open(self.source) as pic:
            pic.save(uncompressed, compress_level=0)
        self.info = self.media.load(uncompressed)
        compressed = self.run_job(mode='image_compress', format='png', image_max=640)
        self.assertLess(compressed['size'], compressed['original_size'])
        self.info = self.media.load(self.source)
        enhanced = self.run_job(mode='image_enhance', format='png', strength='strong')
        with Image.open(self.source) as before, Image.open(enhanced['output']) as after:
            self.assertEqual(after.getchannel('A').tobytes(), before.getchannel('A').tobytes())
            self.assertNotEqual(after.convert('RGB').tobytes(), before.convert('RGB').tobytes())
        self.assertNotEqual(compressed['output'], enhanced['output'])

    def test_orientation_and_animated_rejection(self):
        oriented = self.root / 'rotated.jpg'
        im = Image.new('RGB', (80, 40), 'blue')
        exif = Image.Exif()
        exif[274] = 6
        im.save(oriented, exif=exif)
        self.info = self.media.load(oriented)
        self.assertEqual((self.info['image']['width'], self.info['image']['height']), (40, 80))
        out = self.run_job(mode='image_convert', format='png')
        with Image.open(out['output']) as image:
            self.assertEqual(image.size, (40, 80))
            self.assertNotIn(274, image.getexif())
        animated = self.root / 'animation.gif'
        im.save(animated, save_all=True, append_images=[Image.new('RGB', (80, 40), 'red')])
        with self.assertRaisesRegex(ValueError, 'animadas'):
            self.media.load(animated)

    def test_cancel_cleanup_then_load_another(self):
        entered = threading.Event()
        proceed = threading.Event()
        def controlled(info, options, target, progress, cancelled):
            target.write_bytes(b'partial')
            entered.set()
            proceed.wait(5)
            cancelled()
        with patch('grabby.images.process', side_effect=controlled):
            self.media.start(self.info['id'], {'mode':'image_convert', 'format':'jpg'})
            self.assertTrue(entered.wait(5))
            with self.assertRaises(ValueError):
                self.media.load(self.source)
            self.media.cancel()
            proceed.set()
            self.media.thread.join(5)
        self.assertEqual(self.media.snapshot()['status'], 'cancelled')
        self.assertEqual(self.history.list()[0]['files'], [])
        self.info = self.media.load(self.source)
        self.run_job(mode='image_convert', format='jpg')

    def test_history_retry_loads_original_and_delete_only_targets_result(self):
        state = self.run_job(mode='image_convert', format='jpg')
        app = App(self.root)
        info = app.history_action(state['history_id'], 'retry')
        self.assertEqual(info['path'], str(self.source))
        with patch('grabby.app.recycle_files') as recycle:
            app.history_action(state['history_id'], 'delete')
        self.assertEqual(recycle.call_args.args[0], [Path(state['output'])])
        Path(state['output']).unlink()
        self.assertTrue(app.list_history()[0]['missing'])
        app.history_action(state['history_id'], 'remove')
        self.assertTrue(self.source.is_file())


if __name__ == '__main__':
    unittest.main()
