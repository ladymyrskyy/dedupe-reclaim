# dedupe-reclaim

Group duplicate files by size and SHA-256 content digest, then report how many bytes can be reclaimed.

## Quick start

```sh
git clone https://github.com/ladymyrskyy/dedupe-reclaim
cd dedupe-reclaim
python -m src.dedupe ~/Downloads --min-bytes 4096
```

A run over a downloads folder can look like this:

```text
Group 1: 2 files, 8192 bytes each, reclaim 8192 bytes
  /home/me/Downloads/report.pdf
  /home/me/Downloads/report (1).pdf
Total reclaimable: 8192 bytes
```

Machine-readable output is available for cron jobs and report generators:

```sh
python -m src.dedupe ~/Downloads --min-bytes 4096 --json
```

## How it works

The scanner walks each root without following symlinks. Files below `--min-bytes` are ignored before hashing. Candidates are bucketed by size; only buckets with two or more files are hashed with SHA-256. Matching digests become one duplicate group.

The optional `--cache` flag stores path, size, mtime, and digest in SQLite. A later run can reuse a digest when size and mtime are unchanged.

## Options

| flag | default | purpose |
| --- | --- | --- |
| `roots` | required | files or directories to scan |
| `--min-bytes` | `4096` | ignore smaller files |
| `--json` | off | print JSON instead of text |
| `--cache` | unset | SQLite hash cache path |

## Output

Text output lists each duplicate group, every path in the group, and a final total. JSON output contains `groups` and `total_reclaimable_bytes`. Groups are sorted by reclaimable bytes, largest first.

## Development and tests

```sh
python -m unittest discover -s tests
python -m py_compile src/dedupe.py
```

The implementation uses only the Python standard library. The tests build temporary files and do not touch real home directories.

## Limitations

The tool does not delete files. Hard links are treated as separate paths, and permission errors are skipped during scanning. Very large trees may benefit from `--cache` on repeated runs.
