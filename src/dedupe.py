'''Find duplicate files by size and SHA-256 content digest.'''
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Sequence

CHUNK_SIZE = 1024 * 1024


class DedupeError(Exception):
    '''Raised when a root cannot be scanned.'''


@dataclass(frozen=True)
class FileEntry:
    path: Path
    size: int
    mtime_ns: int


@dataclass
class DuplicateGroup:
    digest: str
    size: int
    paths: list[Path]

    @property
    def reclaimable_bytes(self) -> int:
        return self.size * (len(self.paths) - 1)

    def as_dict(self) -> dict[str, object]:
        return {
            'digest': self.digest,
            'size': self.size,
            'count': len(self.paths),
            'reclaimable_bytes': self.reclaimable_bytes,
            'paths': [str(path) for path in self.paths],
        }


def iter_files(roots: Sequence[str], min_bytes: int) -> Iterator[FileEntry]:
    seen: set[Path] = set()
    for raw_root in roots:
        root = Path(raw_root).expanduser()
        if not root.exists():
            raise DedupeError(f'path does not exist: {root}')
        candidates: Iterable[Path]
        if root.is_file():
            candidates = (root,)
        elif root.is_dir():
            candidates = root.rglob('*')
        else:
            continue
        for candidate in candidates:
            try:
                if candidate.is_symlink() or not candidate.is_file():
                    continue
                stat = candidate.stat()
            except OSError:
                continue
            if stat.st_size < min_bytes:
                continue
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            yield FileEntry(candidate, stat.st_size, stat.st_mtime_ns)


def group_by_size(entries: Iterable[FileEntry]) -> dict[int, list[FileEntry]]:
    buckets: dict[int, list[FileEntry]] = {}
    for entry in entries:
        buckets.setdefault(entry.size, []).append(entry)
    return {size: group for size, group in buckets.items() if len(group) > 1}


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b''):
            digest.update(chunk)
    return digest.hexdigest()


class HashCache:
    def __init__(self, db_path: Path) -> None:
        self.connection = sqlite3.connect(db_path)
        self.connection.execute(
            'CREATE TABLE IF NOT EXISTS hashes ('
            'path TEXT PRIMARY KEY, size INTEGER NOT NULL, '
            'mtime_ns INTEGER NOT NULL, digest TEXT NOT NULL)'
        )
        self.connection.commit()

    def get(self, entry: FileEntry) -> str | None:
        key = str(entry.path.resolve())
        row = self.connection.execute(
            'SELECT digest FROM hashes WHERE path = ? AND size = ? AND mtime_ns = ?',
            (key, entry.size, entry.mtime_ns),
        ).fetchone()
        return row[0] if row else None

    def put(self, entry: FileEntry, digest: str) -> None:
        key = str(entry.path.resolve())
        self.connection.execute(
            'INSERT OR REPLACE INTO hashes (path, size, mtime_ns, digest) '
            'VALUES (?, ?, ?, ?)',
            (key, entry.size, entry.mtime_ns, digest),
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()


def find_duplicates(
    entries: Iterable[FileEntry], cache: HashCache | None = None
) -> list[DuplicateGroup]:
    groups: list[DuplicateGroup] = []
    for size, bucket in group_by_size(entries).items():
        by_digest: dict[str, list[Path]] = {}
        for entry in bucket:
            digest = cache.get(entry) if cache else None
            if digest is None:
                try:
                    digest = hash_file(entry.path)
                except OSError:
                    continue
                if cache:
                    cache.put(entry, digest)
            by_digest.setdefault(digest, []).append(entry.path)
        for digest, paths in by_digest.items():
            if len(paths) > 1:
                groups.append(DuplicateGroup(digest, size, sorted(paths)))
    return sorted(groups, key=lambda group: group.reclaimable_bytes, reverse=True)


def format_text(groups: Sequence[DuplicateGroup]) -> str:
    lines: list[str] = []
    total = 0
    for index, group in enumerate(groups, start=1):
        total += group.reclaimable_bytes
        lines.append(
            f'Group {index}: {len(group.paths)} files, '
            f'{group.size} bytes each, reclaim {group.reclaimable_bytes} bytes'
        )
        lines.extend(f'  {path}' for path in group.paths)
    lines.append(f'Total reclaimable: {total} bytes')
    return '\n'.join(lines)


def format_json(groups: Sequence[DuplicateGroup]) -> str:
    payload = {
        'groups': [group.as_dict() for group in groups],
        'total_reclaimable_bytes': sum(group.reclaimable_bytes for group in groups),
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='dedupe',
        description='Group duplicate files by size and content digest.',
    )
    parser.add_argument('roots', nargs='+', help='files or directories to scan')
    parser.add_argument('--min-bytes', type=int, default=4096)
    parser.add_argument('--json', action='store_true', help='emit JSON')
    parser.add_argument('--cache', type=Path, help='sqlite hash cache path')
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.min_bytes < 0:
        parser.error('--min-bytes must be zero or greater')
    cache = HashCache(args.cache) if args.cache else None
    try:
        entries = list(iter_files(args.roots, args.min_bytes))
        groups = find_duplicates(entries, cache)
        print(format_json(groups) if args.json else format_text(groups))
    except DedupeError as exc:
        print(f'dedupe: {exc}', file=sys.stderr)
        return 2
    finally:
        if cache:
            cache.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
