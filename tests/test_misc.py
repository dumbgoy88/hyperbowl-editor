import os
from pathlib import Path
import struct
import tempfile
import unittest

from hbtools.misc import GX_EXTENSIONS, GXGroup, bwl_image, parse_fnt, parse_gx, parse_rec


class MiscTest(unittest.TestCase):
    def test_gx_edit_preserves_trivia(self):
        raw = b' filetype gx;\r\nversion 2.02;\n template t (# ignore )\n string x "a;b"; )'
        doc = parse_gx(raw)
        self.assertEqual(doc.to_bytes(), raw)
        group = next(x for x in doc.children if isinstance(x, GXGroup))
        group.children[group.children.index(b'"a;b"')] = b'"c"'
        self.assertEqual(doc.to_bytes(), raw.replace(b'"a;b"', b'"c"'))
        for bad in (raw[:-1], raw + b'>', raw + b'"open'):
            with self.assertRaises(ValueError):
                parse_gx(bad)

    def test_rec_stride_and_opaque_fields(self):
        header = b'CAnimation\0' + b'Camera\0'.ljust(54, b'Z') + struct.pack('<fI', 0.5, 1)
        frame = struct.pack('<12f4s', *range(12), b'flag')
        data = struct.pack('<f', 1) + (header + frame) * 2
        obj = parse_rec(data)
        self.assertEqual(obj.to_bytes(), data)
        self.assertEqual(obj.tracks[1].name, 'Camera')
        self.assertEqual(next(obj.tracks[0].frames())[-4:], (9, 10, 11, b'flag'))
        with self.assertRaises(ValueError):
            parse_rec(data[:-1])

    def test_font_omitted_code(self):
        data = b'16 width\n16 height\n65\n67\n4\n1\n2 count\n10\n8\n2\n0\n4\n0\n0\n4\n9\n<<EOF>>\n'
        self.assertEqual(parse_fnt(data).glyphs, {65: (0, 2, 4, 12), 67: (4, 2, 9, 12)})

    def test_tiff_matte(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            rgb, mask = Path(tmp, 'rgb.bwl'), Path(tmp, 'mask.bwl')
            Image.new('RGB', (3, 1), 'red').save(rgb, format='TIFF')
            Image.frombytes('L', (3, 1), bytes([0, 127, 255])).save(mask, format='TIFF')
            self.assertEqual(bwl_image(rgb, mask).getchannel('A').tobytes(), bytes([0, 127, 255]))

    @unittest.skipUnless(os.environ.get('HB_DATA'), 'set HB_DATA to the original disc Data directory')
    def test_original_corpus(self):
        counts = {}
        for path in Path(os.environ['HB_DATA']).iterdir():
            ext = path.suffix.lower()
            with self.subTest(file=path.name):
                if ext in GX_EXTENSIONS or ext == '.rec':
                    raw = path.read_bytes()
                    parsed = (parse_rec if ext == '.rec' else parse_gx)(raw)
                    self.assertEqual(parsed.to_bytes(), raw)
                elif ext == '.fnt':
                    font = parse_fnt(path.read_bytes())
                    self.assertEqual(len(font.glyphs), 43)
                    self.assertEqual(font.to_bytes(), path.read_bytes())
                elif ext == '.bwl':
                    self.assertGreater(bwl_image(path).width, 0)
                else:
                    continue
                counts[ext] = counts.get(ext, 0) + 1
        self.assertEqual(counts, {'.gaf': 57, '.gof': 3, '.lgt': 8, '.grp': 13, '.gmf': 8,
                                  '.rec': 23, '.bwl': 110, '.fnt': 2})
