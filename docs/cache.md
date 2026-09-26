# Cache notes

`--cache PATH` keeps SHA-256 results in a SQLite database.

- The key is the resolved path.
- A cached digest is reused only when size and mtime match.
- The cache is safe to delete; the next run rebuilds it.
- Writes are committed after each digest.

## Exit codes

- `0`: scan completed, even when no duplicates were found.
- `2`: a root does not exist or arguments are invalid.

A cron entry can run with JSON output and store the result:

```sh
python -m src.dedupe /srv/data --min-bytes 8192 --cache /var/tmp/dedupe.sqlite --json
```
