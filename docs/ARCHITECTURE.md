# Architecture

- **core.py** checks declarative recipes, validates paths, indexes existing directory entries, detects file-vs-folder, normalization and case collisions, and emits deterministic previews. Rule and filesystem metadata participate in the preview fingerprint. Directories are scanned once per preview when checking destinations; no recursive walk.
- **ledger.py** binds a workspace to its root identity and stores recipe and batch/row records in SQLite outside the folder. A cross-process advisory lock serializes this application's writers. File bytes are streamed into SHA-256, never loaded in one allocation. Before apply, the full preview ID and exact selected basenames must still match.
- **localui.py** serves bundled HTML/CSS/JS at an ephemeral loopback port. Reads of working data require a fresh session secret supplied in a URL fragment; state-changing requests also require an exact local Origin. Static assets contain no user data. Requests cannot choose an absolute working root. No tracking, external fonts, CDN, analytics, user accounts, external network calls, or daemon.
- **__main__.py** exposes the same desk engine over CLI, a synthetic demo and the browser desk. The UI only renders filenames with text nodes. Errors are not silently converted to successful moves.

## State machine

```text
planned -> moving -> moved -> returning -> undone
        -> skipped
interrupted moving / returning -> inspect actual endpoints under writer lock
  confirmed single matching endpoint -> moved / skipped / undone
  ambiguous evidence -> uncertain, no automatic move
```

SQLite records intent before calling the system primitive (Linux renameat2 RENAME_NOREPLACE, macOS renamex_np RENAME_EXCL, Windows non-replacing os.rename). The original path is not unlinked by application code. Same-process failures stop the rest of the batch, not simply log-and-continue. Destructive fallback on unsupported platforms is not implemented. Linux ordinary ext4 tests are not proof of system crash durability on every disk or volume.

## Roadmap, ordered by release risk

1. Native Windows NTFS and macOS APFS release checks: locked files, portable filename errors, case-insensitive collisions, independent packaging and screen-reader verification.
2. User-requested compact rule composer, comparative recipe preview, accessible conflict grouping. Require measured improvements on a reproducible 5,000-file intake benchmark.
3. Explicit multiple intake folders with independent journals and saved recipes. Keep filesystem and watcher changes opt-in. Before any cross-volume support, design and test copy/verify/finalize recovery separately; it cannot inherit no-replace rename semantics.
