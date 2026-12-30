# FolioFerry

**An offline file intake desk: review the next path of each file, move only the approved rows, and keep a receipt you can undo.** For recurring downloads, reading lists, image deliveries and spreadsheet exports. It is not a watcher or a duplicate remover.

![The intake desk with a real blocked handbook, a partial download, and proposed invoice and photo routes](docs/screens/01-intake-desktop.png)

## Try it, without aiming it at your files

Use Python 3.10+ on a local filesystem. There are **no runtime dependencies**.

- **Source folder, Windows:** double-click **Start-FolioFerry.cmd**. With no argument it opens a sandbox of fictional files. Drop one **folder** on the same launcher to review that folder. The launcher uses the Windows Python Launcher (`py`); if only `python` is installed, use the commands below.
- **Source folder, any platform:** run `python -m folioferry demo`. To review a real folder: `python -m folioferry desk "/path/to/incoming"`.
- **Single-file version:** `python FolioFerry-0.1.2.pyz demo` or `python FolioFerry-0.1.2.pyz desk "D:\Incoming"`. Python is required; this is not a Windows EXE.
- **Installable wheel:** `python -m pip install --no-index ./folioferry-0.1.2-py3-none-any.whl`, then `folioferry demo`.

Your browser opens locally. If it doesn't, use the complete URL printed in your terminal. Stop the server with Ctrl+C. The demo prints its unique scratch location and does not erase it on exit. No files are uploaded. Do not share the session URL.

## A three-minute inspection

1. Open the demo. Look at **handbook.pdf**: its destination already exists, so it cannot be selected. Inspect its name to see why. **book.epub.part** is excluded rather than mistaken for a finished download.
2. Inspect **invoice-1048.pdf**. Both *Billing papers* and *Reading desk* match, but the earlier rule routes it to its billing month. Select the invoice and **Volunteer-hours.csv**. Filter the list; the selection survives. **Review moves** lists the exact two routes before the final click.
3. In **Move history**, open the receipt and choose **Undo confirmed moves**. Source paths return. An edited destination or a replacement at the original name blocks undo before any files in that batch are returned.
4. In **Routing rules**, add a rule matching `*.txt`, sending it to `Notes/{year}` with filename `{slug}{ext}`. Save and preview. **Kitchen notes.txt** now has a proposed route. Export the recipe to reuse it with another folder.

Five real screen states: [desktop intake](docs/screens/01-intake-desktop.png), [returned batch](docs/screens/02-receipt.png), [narrow conflict inspection](docs/screens/03-mobile-conflict.png), [interrupted return](docs/screens/04-interrupted-return.png), [rule editor](docs/screens/05-rule-editor.png).

## Rules

Each rule has a unique title, a list of filename globs, a destination folder relative to the intake folder, and a filename template. Case-insensitive name matching uses Unicode normalization and first-match priority. Use an empty folder to rename in place. All rule fields are data, not code.

```json
[
  {"title":"Receipts","patterns":["*receipt*.pdf","*invoice*.pdf"],
   "folder":"Billing/{year}/{month}","filename":"{name}"},
  {"title":"Photos","patterns":["*.jpg","*.jpeg"],
   "folder":"Photos/{year}/{month}","filename":"{slug}{ext}"}
]
```

`{name}` is the full original name; `{stem}` and `{ext}` split the final extension (including the dot); `{slug}` normalizes the stem's punctuation and case. Date fields `{year}`, `{month}`, `{day}` use the **UTC modification time**, not EXIF or invoice issue dates. The UI's pattern box uses commas to separate globs. Edit or import through JSON for full control. No regex execution, content extraction, uploads or third-party rules.

## CLI

All read output is JSON. Nothing is moved without both an exact preview ID and explicit filenames.

```text
python -m folioferry plan "D:\Intake"
python -m folioferry apply "D:\Intake" --confirm PREVIEW_SHA --file invoice.pdf --file photo.png
python -m folioferry history "D:\Intake"
python -m folioferry show "D:\Intake" BATCH_ID
python -m folioferry undo "D:\Intake" BATCH_ID
python -m folioferry reconcile "D:\Intake"
python -m folioferry rules "D:\Intake"
python -m folioferry rules "D:\Intake" --import-json recipe.json
```

Place global `--state PATH` **before** the command to use an alternate state location outside the intake folder. Standard storage is the user's local app data on Windows or XDG state location elsewhere. Journals are partitioned by path, device and folder identity. Removing application state removes undo history, not the moved files.

## Guardrails and boundaries

- Reviews immediate files only. Hidden dot-names, directories, and incomplete filename suffixes never become actions. Symlinks, junctions, hard-linked files, reserved portable names and conflicting routes are not eligible. Never select a whole drive. A rules change or changed preview invalidates an old plan.
- No overwrite, delete, copy-then-remove, content modification or recursive cleanup. One reviewed operation uses an OS no-replace rename on the **same filesystem**. Unsupported filesystems refuse, never fall back to lossy moves. Newly created empty directories are deliberately kept.
- Apply records a durable intent, fingerprints each selected file, and writes per-file results. Undo checks identity and SHA-256 contents and preflights **all** confirmed moves. A batch is not a single filesystem transaction. If an error interrupts it, inspect the receipt; completed items can be returned independently of skipped ones. After a return error, the desk rereads the journal before offering another attempt. If the reread fails, it suspends stale receipt actions until a read-only refresh succeeds.
- Reconcile classifies interrupted operations from actual paths/identity/content without moving files; ambiguous outcomes need human inspection. The preview primarily uses names and metadata, **not content hashes of every file on every scan**. Avoid active downloads, shared writable folders, network/sync drives, and concurrent external writers. This is not a backup or hostile-filesystem sandbox.
- Windows, Linux and macOS have explicit no-replace adapters. This build was exercised on Linux with Chromium. Native Windows/macOS, unusual filesystems, Safari/Firefox, assistive technology and sudden power loss remain **unverified**. See [verification](docs/VERIFICATION.md).

## Development

```sh
python -m unittest discover -s tests -v
python -m folioferry demo
# Optional real-browser QA: install Playwright locally, supply an existing Chromium.
FOLIO_TEST_CHROMIUM=/path/to/chromium python tests/browser_flow.py
```

[Product and design decisions](docs/DESIGN.md) · [Architecture and milestones](docs/ARCHITECTURE.md) · [MIT license](LICENSE)
