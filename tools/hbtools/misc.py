"""Readers for original PC HyperBowl secondary assets."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import struct

GX_EXTENSIONS = {'.gaf', '.gof', '.gmf', '.grp', '.lgt'}
TOKEN = re.compile(rb'\s+|\#[^\r\n]*|"(?:\\.|[^"\\])*"|[()[\]<>;]|[^\s#"()[\]<>;]+')
CLOSE = {b'(': b')', b'[': b']', b'<': b'>'}


@dataclass
class GXGroup:
    """Concrete syntax tree. Leaves retain exact spelling, comments and whitespace."""
    opener: bytes
    children: list[bytes | GXGroup]

    def statements(self):
        """Yield direct statements as significant tokens and nested value groups."""
        parts = []
        for item in self.children:
            if isinstance(item, bytes):
                if item.isspace() or item.startswith(b'#'):
                    continue
                if item == b';':
                    if parts:
                        yield tuple(parts)
                        parts = []
                    continue
            parts.append(item)
            if isinstance(item, GXGroup) and item.opener != b'[':
                yield tuple(parts)
                parts = []
        if parts:
            yield tuple(parts)

    def to_bytes(self):
        return self.opener + b''.join(x if isinstance(x, bytes) else x.to_bytes()
                                     for x in self.children) + CLOSE.get(self.opener, b'')


def parse_gx(data: bytes) -> GXGroup:
    root = GXGroup(b'', [])
    stack = [root]
    pos = 0
    header = []
    while pos < len(data):
        match = TOKEN.match(data, pos)
        if match is None:
            raise ValueError(f'invalid GX token at byte {pos}')
        token = match[0]
        if len(header) < 6 and not token.isspace() and not token.startswith(b'#'):
            header.append(token)
        if token in CLOSE:
            child = GXGroup(token, [])
            stack[-1].children.append(child)
            stack.append(child)
        elif token in CLOSE.values():
            if CLOSE.get(stack[-1].opener) != token:
                raise ValueError(f'unexpected delimiter at byte {pos}')
            stack.pop()
        else:
            stack[-1].children.append(token)
        pos = match.end()
    if len(stack) != 1 or header != [b'filetype', b'gx', b';', b'version', b'2.02', b';']:
        raise ValueError('incomplete GX group or invalid GX 2.02 header')
    return root


MAGIC = b'CAnimation\0'
FRAME = struct.Struct('<12f4s')


@dataclass
class Track:
    name_field: bytes
    flag: int
    padding: bytes
    duration: float
    samples: bytes

    @property
    def name(self):
        return self.name_field.split(b'\0', 1)[0].decode('ascii')

    def frames(self):
        """Nine basis floats, three position floats, then four opaque bytes."""
        return FRAME.iter_unpack(self.samples)

    def to_bytes(self):
        if len(self.name_field) != 50 or len(self.padding) != 3 or len(self.samples) % FRAME.size:
            raise ValueError('invalid track size')
        header = struct.pack('<B3sfI', self.flag, self.padding, self.duration,
                             len(self.samples) // FRAME.size)
        return MAGIC + self.name_field + header + self.samples


@dataclass
class Recording:
    duration: float
    tracks: list[Track]

    def to_bytes(self):
        return struct.pack('<f', self.duration) + b''.join(t.to_bytes() for t in self.tracks)


def parse_rec(data: bytes) -> Recording:
    if len(data) < 4:
        raise ValueError('missing recording duration')
    duration, = struct.unpack_from('<f', data)
    tracks = []
    pos = 4
    while pos < len(data):
        if not data.startswith(MAGIC, pos) or pos + 73 > len(data):
            raise ValueError(f'invalid track header at {pos}')
        name = data[pos + 11:pos + 61]
        flag, padding, seconds, count = struct.unpack_from('<B3sfI', data, pos + 61)
        end = pos + 73 + count * FRAME.size
        if end > len(data):
            raise ValueError(f'truncated track at {pos}')
        tracks.append(Track(name, flag, padding, seconds, data[pos + 73:end]))
        pos = end
    return Recording(duration, tracks)


@dataclass
class Font:
    size: tuple[int, int]
    first: int
    last: int
    unknown_advance: int
    spacing: int
    # ASCII code -> left, top, right, bottom (source atlas coordinates)
    glyphs: dict[int, tuple[int, int, int, int]]
    # Each row ends at a character code, including any intervening empty slots.
    rows: list[tuple[int, int, int, int]]
    layout: bytes

    def to_bytes(self):
        values = [*self.size, self.first, self.last, self.unknown_advance, self.spacing]
        start = self.first
        for end, baseline, ascent, depth in self.rows:
            values.extend((sum(code in self.glyphs for code in range(start, end + 1)),
                           baseline, ascent, depth))
            for code in range(start, end + 1):
                glyph = self.glyphs.get(code)
                if glyph and (glyph[1], glyph[3]) != (baseline - ascent, baseline + depth):
                    raise ValueError('glyph vertical bounds disagree with row metrics')
                values.extend((glyph[0], glyph[2]) if glyph else (0, 0))
            start = end + 1
        metrics = iter(values)
        def replace(match):
            value = next(metrics, None)
            if value is None:
                raise ValueError('too few font metrics for layout')
            return match[0] if int(match[0]) == value else str(value).encode()
        result = re.sub(rb'(?m)^-?\d+', replace, self.layout)
        if next(metrics, None) is not None:
            raise ValueError('too many font metrics for layout')
        return result


def parse_fnt(data: bytes) -> Font:
    lines = iter(line for line in data.splitlines() if line.strip())

    def number():
        try:
            return int(next(lines).split()[0])
        except (StopIteration, ValueError) as exc:
            raise ValueError('invalid or missing font metric') from exc

    width, height, first, last, advance, spacing = (number() for _ in range(6))
    glyphs = {}
    rows = []
    code = first
    while code <= last:
        count, baseline, ascent, depth = (number() for _ in range(4))
        if count <= 0:
            raise ValueError('invalid row glyph count')
        while count:
            if code > last:
                raise ValueError('font row exceeds character range')
            left, right = number(), number()
            if right > left:
                glyphs[code] = left, baseline - ascent, right, baseline + depth
                count -= 1
            code += 1
        rows.append((code - 1, baseline, ascent, depth))
    if next(lines, b'').strip() != b'<<EOF>>' or next(lines, None) is not None:
        raise ValueError('invalid font terminator')
    return Font((width, height), first, last, advance, spacing, glyphs, rows, data)


def bwl_image(path: Path, matte: Path | None = None):
    from PIL import Image
    with Image.open(path, formats=['TIFF']) as source:
        image = source.copy()
        # Some four-sample RGB TIFFs have an unused zero-filled component.
        if (image.mode == 'RGBA' and 338 not in source.tag_v2
                and image.getchannel('A').getextrema() == (0, 0)):
            image = image.convert('RGB')
    if matte:
        mask = bwl_image(matte).convert('L')
        if mask.size != image.size:
            raise ValueError('matte dimensions differ from color image')
        image = image.convert('RGBA')
        image.putalpha(mask)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    for name in ('info', 'png', 'roundtrip'):
        cmd = subs.add_parser(name)
        cmd.add_argument('file', type=Path)
        if name in ('png', 'roundtrip'):
            cmd.add_argument('output', type=Path)
        if name == 'png':
            cmd.add_argument('--matte', type=Path)
    args = parser.parse_args()
    file = args.file
    ext = file.suffix.lower()
    if args.command == 'png':
        bwl_image(file, args.matte).save(args.output, format='PNG')
        return
    if ext in GX_EXTENSIONS:
        obj = parse_gx(file.read_bytes())
        summary = f'GX 2.02, {sum(isinstance(x, GXGroup) for x in obj.children)} top-level groups'
    elif ext == '.rec':
        obj = parse_rec(file.read_bytes())
        summary = f'{obj.duration:.3f} seconds\n' + '\n'.join(
            f'{t.name}: {len(t.samples) // FRAME.size} samples' for t in obj.tracks)
    elif ext == '.bwl' and args.command == 'info':
        image = bwl_image(file)
        print(image.size, image.mode)
        return
    elif ext == '.fnt':
        font = parse_fnt(file.read_bytes())
        obj = font
        summary = f'{font.size}, {len(font.glyphs)} glyphs, ASCII {font.first}..{font.last}'
    else:
        parser.error(f'unsupported {args.command} input: {ext}')
    if args.command == 'roundtrip':
        args.output.write_bytes(obj.to_bytes())
    else:
        print(summary)


if __name__ == '__main__':
    main()
