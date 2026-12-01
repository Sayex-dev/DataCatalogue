#!/usr/bin/env python3
"""
Bilder-Pruner (Dry-Run).

Hasht jede Bilddatei im Bilder-Ordner und meldet byte-identische Duplikate.
Es wird NICHTS geloescht, verschoben oder umbenannt - der Report ist rein lesend.

Aufruf:
    python src/prune_bilder.py [ordner] [--algo sha256|md5]

Exit-Code: 0 = kein Duplikat gefunden, 1 = Duplikate gefunden.
"""

import argparse
import hashlib
import os
import sys

IMAGE_EXTENSIONS = {
    '.jpg', '.jpeg', '.jpe', '.png', '.gif', '.bmp', '.tif', '.tiff',
    '.webp', '.heic', '.heif', '.avif',
}

CHUNK_SIZE = 1024 * 1024


def hash_file(path, algo):
    """Return the hex digest of a file's raw bytes."""
    digest = hashlib.new(algo)
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b''):
            digest.update(chunk)
    return digest.hexdigest()


def collect_images(folder):
    """Yield (path, size) for every image file below folder."""
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames.sort()
        for name in sorted(filenames):
            if os.path.splitext(name)[1].lower() in IMAGE_EXTENSIONS:
                path = os.path.join(dirpath, name)
                if os.path.isfile(path):
                    yield path, os.path.getsize(path)


def find_duplicates(folder, algo):
    """Group images by content hash; return {hash: [(path, size), ...]}."""
    by_hash = {}
    for path, size in collect_images(folder):
        by_hash.setdefault(hash_file(path, algo), []).append((path, size))
    return {h: files for h, files in by_hash.items() if len(files) > 1}


def human_size(num_bytes):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if num_bytes < 1024 or unit == 'GB':
            return f'{num_bytes:.0f} {unit}' if unit == 'B' else f'{num_bytes:.1f} {unit}'
        num_bytes /= 1024.0


def main():
    parser = argparse.ArgumentParser(
        description='Meldet byte-identische Bild-Duplikate (nur lesend).')
    parser.add_argument('folder', nargs='?', default='bilder',
                        help='Bilder-Ordner (Default: bilder)')
    parser.add_argument('--algo', default='sha256',
                        choices=['sha256', 'sha1', 'md5', 'blake2b'],
                        help='Hash-Verfahren (Default: sha256)')
    args = parser.parse_args()

    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        print(f'ERROR: Ordner nicht gefunden: {folder}')
        return 2

    total = sum(1 for _ in collect_images(folder))
    duplicates = find_duplicates(folder, args.algo)

    print('=' * 70)
    print(f'BILDER-PRUNER (Dry-Run, {args.algo})')
    print('=' * 70)
    print(f'Ordner: {folder}')
    print(f'Bilder geprueft: {total}')
    print(f'Duplikat-Gruppen: {len(duplicates)}')

    if not duplicates:
        print('\nKeine byte-identischen Duplikate gefunden.')
        print('=' * 70)
        return 0

    wasted = 0
    for index, (digest, files) in enumerate(sorted(duplicates.items()), start=1):
        size = files[0][1]
        wasted += size * (len(files) - 1)
        print(f'\n[{index}] {args.algo}:{digest[:16]}...  '
              f'{len(files)}x  je {human_size(size)}')
        for path, _ in files:
            print(f'    {os.path.relpath(path, folder)}')

    print('\n' + '-' * 70)
    print(f'Betroffene Dateien: {sum(len(f) for f in duplicates.values())}')
    print(f'Redundanter Speicher: {human_size(wasted)}')
    print('Hinweis: Es wurde nichts geloescht (Dry-Run).')
    print('=' * 70)
    return 1


if __name__ == '__main__':
    sys.exit(main())
