from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

from grabby import images, image_worker
from grabby.network import secure_url, HTTPSRedirect
from grabby.web_security import local_document, external_link


class SecurityTests(unittest.TestCase):
    def test_requests_require_https_including_redirects(self):
        for url in ('http://example.com/a', 'file:///C:/a', 'https://user:pass@example.com/'):
            with self.assertRaises(ValueError):
                secure_url(url)
        with self.assertRaises(ValueError):
            HTTPSRedirect().redirect_request(None, None, 302, '', {}, 'http://example.com/')
        self.assertEqual(secure_url('https://example.com/'), 'https://example.com/')

    def test_image_decoders_are_allowlisted_even_when_renamed(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'image.png'
            Image.new('RGB', (10, 10)).save(file, format='PPM')
            self.assertIsNone(images.inspect_image(file))

    def test_pixel_limit_before_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'image.png'
            Image.new('RGB', (20, 20)).save(file)
            with patch('grabby.images.MAX_PIXELS', 100):
                with self.assertRaisesRegex(ValueError, 'limite'):
                    images._inspect_image(file)

    def test_worker_timeout_and_cancel(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'image.png'
            Image.new('RGB', (20, 20)).save(file)
            with patch('grabby.image_worker.TIMEOUT', -1):
                with self.assertRaisesRegex(ValueError, '120 segundos'):
                    images.inspect_image(file)
            def cancel():
                raise InterruptedError('cancelled')
            with self.assertRaises(InterruptedError):
                image_worker.execute('inspect', [str(file)], cancelled=cancel)
            self.assertEqual(images.inspect_image(file)['width'], 20)

    def test_native_origin_and_external_links(self):
        self.assertTrue(local_document('about:blank'))
        self.assertFalse(local_document('https://example.com/'))
        self.assertFalse(local_document('about:blank.evil'))
        for url in ('file:///C:/a.exe', 'javascript:alert(1)', 'https://user:pass@example.com'):
            self.assertFalse(external_link(url))
        self.assertTrue(external_link('https://example.com/'))


if __name__ == '__main__':
    unittest.main()
