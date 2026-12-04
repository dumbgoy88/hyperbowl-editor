"""Characterize the level ZIP members. Requires NumPy."""
import argparse
from pathlib import Path
from zipfile import ZipFile

import numpy as np


def analyze(directory):
    signatures = (b'PK\x03\x04', b'RIFF', b'SQLite format 3', b'MM\0*',
                  b'filetype gx', b'\x89PNG', b'ACAnimation')
    for path in sorted(directory.glob('level*.zip')):
        with ZipFile(path) as archive:
            member, = archive.infolist()
            data = archive.read(member)
        values = np.frombuffer(data, dtype=np.uint8)
        counts = np.bincount(values, minlength=256)
        expected = len(data) / 256
        chi = np.sum((counts - expected) ** 2 / expected)
        freq = counts[counts > 0] / len(data)
        entropy = -np.sum(freq * np.log2(freq))
        sample = values[:2**20]
        corr = np.corrcoef(sample[1:], sample[:-1])[0, 1]
        # A repeating XOR key applied to biased data tends to elevate
        # byte coincidences at multiples of its length.
        peaks = [np.mean(sample[lag:] == sample[:-lag]) for lag in range(1, 257)]
        hits = []
        for key in range(256):
            for transform in (lambda x: x ^ key, lambda x: (x + key) % 256):
                prefix = bytes(map(transform, data[:16]))
                hits.extend(sig for sig in signatures if prefix.startswith(sig))
        print(member.filename, len(data), member.compress_size, data[:8].hex(),
              f'{entropy:.8f}', f'{chi:.2f}', f'{corr:.5f}',
              f'{max(peaks):.6f}', np.argmax(peaks) + 1, hits)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    analyze(parser.parse_args().directory)
