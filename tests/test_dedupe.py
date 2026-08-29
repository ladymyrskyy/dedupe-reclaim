import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from src.dedupe import (
    DedupeError,
    DuplicateGroup,
    HashCache,
    find_duplicates,
    format_json,
    iter_files,
    main,
)


class DedupeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path


class IterFilesTest(DedupeTest):
    def test_min_bytes_filters_small_files(self):
        self.write('small.bin', b'x' * 8)
        self.write('large.bin', b'x' * 64)
        entries = list(iter_files([str(self.root)], 32))
        self.assertEqual([entry.path.name for entry in entries], ['large.bin'])

    def test_missing_root_raises(self):
        with self.assertRaises(DedupeError):
            list(iter_files([str(self.root / 'missing')], 0))


class DuplicateTest(DedupeTest):
    def test_groups_same_size_and_content(self):
        self.write('a.bin', b'same' * 100)
        self.write('b.bin', b'same' * 100)
        self.write('c.bin', b'different' * 100)
        groups = find_duplicates(iter_files([str(self.root)], 1))
        self.assertEqual(len(groups), 1)
        self.assertEqual({path.name for path in groups[0].paths}, {'a.bin', 'b.bin'})
        self.assertEqual(groups[0].reclaimable_bytes, 400)

    def test_cache_reuses_digests(self):
        self.write('a.bin', b'cache' * 100)
        self.write('b.bin', b'cache' * 100)
        entries = list(iter_files([str(self.root)], 1))
        cache = HashCache(self.root / 'cache.sqlite')
        try:
            groups = find_duplicates(entries, cache)
        finally:
            cache.close()
        self.assertEqual(len(groups), 1)


class FormatTest(unittest.TestCase):
    def test_json_contract(self):
        group = DuplicateGroup('abc', 10, [Path('/tmp/a'), Path('/tmp/b')])
        payload = json.loads(format_json([group]))
        self.assertEqual(payload['total_reclaimable_bytes'], 10)
        self.assertEqual(payload['groups'][0]['count'], 2)


class MainTest(DedupeTest):
    def test_text_output_reports_total(self):
        self.write('one.txt', b'z' * 64)
        self.write('two.txt', b'z' * 64)
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = main([str(self.root), '--min-bytes', '1'])
        self.assertEqual(code, 0)
        self.assertIn('Total reclaimable: 64 bytes', buffer.getvalue())

    def test_json_flag(self):
        self.write('one.txt', b'z' * 64)
        self.write('two.txt', b'z' * 64)
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = main([str(self.root), '--min-bytes', '1', '--json'])
        payload = json.loads(buffer.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload['total_reclaimable_bytes'], 64)
