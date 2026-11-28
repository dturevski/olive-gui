"""Shared OCR checks; runnable against an installed wheel outside the checkout."""
import hashlib
import importlib.util
import io
from pathlib import Path
import unittest

from yacpdb import chess_ocr as ocr


class ChessOcrTest(unittest.TestCase):
    def test_packaged_model_and_licenses(self):
        data = Path(ocr.__file__).parent / 'ocr_models'
        self.assertEqual('883f6a8e639e6d6b6399b3fda0508ad772e3c6f9cefa2e678a13f27b9fa6248d',
                         hashlib.sha256((data / 'chess-tiles-v2.onnx').read_bytes()).hexdigest())
        for name in ('LICENSE.Fenshot', 'LICENSE.FENgine', 'README.md'):
            self.assertTrue((data / name).read_text().strip())

    def test_size_failures_have_stable_codes_without_runtime(self):
        for contents in (b'', b'x' * (ocr.MAX_BYTES + 1)):
            with self.assertRaises(ocr.RecognitionError) as error:
                ocr.recognize(contents)
            self.assertEqual('size', error.exception.code)

    @unittest.skipUnless(all(importlib.util.find_spec(name) for name in ('cv2', 'numpy', 'PIL')),
                         'OCR extra is not installed')
    def test_real_recognition_of_illegal_empty_board_with_surrounding_text(self):
        from PIL import Image, ImageDraw
        image = Image.new('RGB', (360, 470), 'white')
        draw = ImageDraw.Draw(image)
        draw.text((50, 10), 'Author, source and award', fill='black')
        for row in range(8):
            for col in range(8):
                draw.rectangle((20 + col * 40, 70 + row * 40, 59 + col * 40, 109 + row * 40),
                               fill='white' if (row + col) % 2 == 0 else '#bbbbbb')
        draw.rectangle((19, 69, 340, 390), outline='black', width=2)
        draw.text((90, 420), 'Mate in two', fill='black')
        contents = io.BytesIO()
        image.save(contents, format='PNG')
        self.assertEqual(['8/8/8/8/8/8/8/8'], ocr.recognize(contents.getvalue()))
        for contents, code in ((b'not an image', 'unreadable'),):
            with self.assertRaises(ocr.RecognitionError) as error:
                ocr.recognize(contents)
            self.assertEqual(code, error.exception.code)
        image = Image.new('RGB', (256, 256), 'white')
        contents = io.BytesIO()
        image.save(contents, format='PNG')
        with self.assertRaises(ocr.RecognitionError) as error:
            ocr.recognize(contents.getvalue())
        self.assertEqual('not_found', error.exception.code)


if __name__ == '__main__':
    unittest.main()
