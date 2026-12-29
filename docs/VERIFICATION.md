# Release verification · 0.1.2

**Tested locally on Linux x86-64; every input was fabricated.** No files from a real Downloads folder, cloud drive or document collection were opened. No public repository or release was created by this verification.

- 31 standard-library test cases on Python 3.12.16 and 3.13.5 cover first-match routing, UTC dates, templates, invalid rules, filename aliases, file-as-directory conflicts, partial downloads, link refusal, preflight invalidation, atomic no-replace, fresh-file conflicts on undo, same-size edited file with restored mtime, concurrent application writers, crash windows before/after rename, root replacement, receipts and restoration.
- One case builds 503 deterministic synthetic files, moves a seeded selected subset, compares destination bytes against independent original bytes, undoes the batch, and compares the complete initial flat filename→bytes map, including unselected files. One CLI test restarts the application process between commands. Real HTTP requests check host, session and origin controls and state changes through the same API the UI uses.
- Real Chromium 158.0.8127.0, launched through Playwright against the actual local HTTP server: search, filter, expand a rule's explanation, retain selection across filters, cancel a dialog using Escape, confirm a move, open receipt, undo, add/edit/reorder rules, JSON export/import without silent application, refresh/stale preview rejection, 50-row pagination and empty results. Three views checked for horizontal overflow at 320, 390, 744, 768 and 1280 pixels, including long filenames. No JS page errors. Screenshots in this directory were captured from the actual demo.
- Visual iteration: the initial narrow table broke paths awkwardly and the original explanation lived too far below a long list. The narrow view now stacks destination beneath filename, and the explanation opens immediately below the relevant row. No decorative placeholder cards or invented metrics.

- Independent review found that a mid-undo error could leave the old receipt on screen. New Chromium regression: before fix, a simulated second-rename failure produces ledger 1 moved/1 returned but UI 2 moved/0 returned (assertion fails). After fix the actual two paths, receipt rows, refreshed intake, and batch summary agree; retry includes only the remaining move. Two additional degraded-refresh cases (a successful undo whose subsequent journal read fails, and an interrupted undo whose read also fails) hide stale actions, preserve the original error, and allow a read-only refresh before returning remaining files. Tests use synthetic local files exclusively.
- Selection actions no longer float over pagination; the desktop table is a keyboard-focusable scrolling region with a sticky header. Geometry and real page changes verify the action bar never covers paging at 1280×850, 768×850, 390×844 and 320×680. See [interrupted return receipt](screens/04-interrupted-return.png).

- Version 0.1.2 changes only presentation and release metadata following cross-product visual review: the title bar is cool gray, navigation is charcoal, and selected rows and primary actions use blue. System sans typography is used throughout. Neutral table/grid borders clarify file attributes; actual workflow and interruption handling remain unchanged. The real browser captures and geometry checks are regenerated for this release. The browser harness measures actual computed text/background contrast over 16 representative states and asserts at least 4.5:1 (observed minimum 5.76:1); it also checks that selected rows and the enabled primary action visibly use their expected blue colors. This targeted check is not an exhaustive accessibility audit.

## Reproduce

```sh
python -m unittest discover -s tests -v
FOLIO_TEST_CHROMIUM=/path/to/chromium python tests/browser_flow.py
FOLIO_TEST_CHROMIUM=/path/to/chromium python tests/browser_recovery.py
python scripts/build_portable.py ../release
python -m pip wheel --no-index --no-build-isolation --no-deps -w ../release .
```

The browser harness is optional and requires Playwright and a Chromium binary; they are not runtime dependencies. Wheel building uses locally installed setuptools/wheel. Source and portable ZIPs are designed to rebuild byte-for-byte from a fixed checkout. Final package smoke tests cover executing the standalone archive and separately installing the wheel outside the checkout; neither presupposes an installed source tree.

**Not tested:** physical Windows/macOS, alternate browsers, screen readers, arbitrary network filesystems, adversarial directory modifications, OS shutdown or physical disk loss. CI definitions are provided; no hosted CI run is claimed. This preview is for backed-up, local intake folders not actively written by other programs.
