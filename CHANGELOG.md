# Changelog

All notable changes to PriceToCSV are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.2.8] — 2026-12-19

### Added
- Rotating UTF-8 log file `pricetocsv.log` in the data directory (1 MB max,
  3 backups), initialized in `main()` before the console is hidden
- Exit-code contract: `0` success, `1` total failure (no CSV or no Yahoo data
  for requested symbols), `2` invalid usage (including missing `--config`
  file, unwritable data directory, non-TTY interactive launch), `3` partial
  success (CSV written, some symbols failed)
- `ImportPrices.vbs`: newest-`prices_*.csv` fallback with confirmation prompt
  and non-zero exit codes on failure

### Changed
- `save_config()` returns `bool`, keeps a `config.json.bak` backup, and writes
  atomically (temp file + `fsync()` + `replace()`)
- `ImportPrices.vbs`: activates the import dialog before typing the path and
  escapes SendKeys metacharacters
- `run_download()` de-duplicates symbols, skips fixed-price symbols in both
  fetch loops, and refuses to write a fixed-only CSV when all requested Yahoo
  symbols failed
- Release bundles now include `ImportPrices.vbs`, `QUICKEN_SETUP.md`,
  `INSTALL.md`, `CHANGELOG.md`, `LICENSE`, and `SHA256SUMS.txt`
- GitLab release links now point at the Generic Package Registry instead of
  7-day job artifacts
- CI pins PyInstaller (`6.11.1`) and `release-cli` (`v0.22.0`), verifies
  `VERSION` matches the tag, and runs `PriceToCSV.exe --version` after building
- GitHub Actions workflow split into `build` and `release` jobs with
  `contents: write` scoped to the release job only
- Documentation aligned with actual output/config paths, currency-feed behavior,
  and the exit-code/logging contract

### Fixed
- Windows redirected console output no longer fails with `UnicodeEncodeError`
  (streams use `errors="replace"`; printed status messages are ASCII)
- Yahoo Finance requests now URL-encode symbols
- `_get_json()` retries HTTP 408, 425, 500 and `TimeoutError`, honors numeric
  `Retry-After` on HTTP 429 (capped at 30s), and logs retries
- `fetch_prices()` handles null `meta`/`timestamp`, rejects mismatched
  timestamp/price arrays, and skips non-numeric or non-finite values
- Fixed prices that are booleans, non-numeric, non-finite, or `<= 0` are
  skipped with a warning
- `load_config()` validates the JSON root is an object, validates
  `symbol_aliases`, and ignores non-string symbol/alias entries
- Interactive menu handles EOF/Ctrl+C and non-TTY invocation; comment lines in
  `PriceToCSV.py` no longer contain literal tabs

---

## [1.2.7] — 2026-10-06

### Fixed
- Historical mode: fixed prices now expand per market date instead of today's date
- `_to_ts()`: UTC-anchored, fixes local-TZ shift on historical ranges
- `_get_json()`: retry transient URLError/timeout (1s, 2s)
- `load_config()`: no shared mutable defaults + type guards
- Fixed-price strings coerced, bad values skipped without aborting run
- CSV write atomic (.tmp → replace) with OSError handling

## [1.2.6] — 2026-05-23

### Fixed
- fetch_prices(): added symbol mismatch check against meta.symbol to prevent
  wrong prices from reaching Quicken on redirected/delisted tickers
- fetch_prices(): added timestamp/adjclose array parity check for silent data loss
- _get_json(): exponential backoff retry (1s, 2s) on HTTP 429/502/503/504

## [1.2.5] — 2026-03-19

### Added
- Windows package published to the **Microsoft Store** (MSIX, auto-updates, no SmartScreen)
- `ImportPrices.vbs`: automates Quicken to import today's prices and update
  EUR/USD currency exchange rates with one click
- `QUICKEN_SETUP.md`: full setup guide for QUICKEN.INI configuration,
  toolbar button, and daily usage (replaces `QUICKEN_UPDATE.md`)

### Changed
- `INSTALL.md`: Microsoft Store added as Option A (recommended install method)
- `README.md`: MS Store link added to Download and Quick Start sections;
  Quicken import section now references `ImportPrices.vbs` and `QUICKEN_SETUP.md`
- `README.FIRST.txt`: STEP 1 updated for MS Store users; STEP 4 updated to
  reflect automated import via `ImportPrices.vbs`

---

## [1.2.0] — 2026-03-15

### Changed
- `--help` / `--version` epilog now shows `PriceToCSV.exe` examples first,
  with `python PriceToCSV.py` listed as the Python-user alternative
- README.md fully rewritten: download links, flow diagram, scheduling guide,
  file reference table, contributing section — modelled on t3_compute

### Added
- `README.FIRST.txt`: STEP 5 — Windows Task Scheduler setup (4:20 PM ET daily)
- `README.FIRST.txt`: NOTE explaining EUR/USD exchange rates must be updated
  manually in Quicken via Tools → Currency List
- `README.md`: Scheduling section, Quicken import note, price precision note,
  disclaimer, contributing guide, GitLab/GitHub source links

---

## [1.1.2] — 2026-03-14

### Fixed
- `.gitlab-ci.yml`: removed venv activation steps (not needed — standard library only)
- `.gitlab-ci.yml`: replaced `echo >` with `Set-Content`/`Add-Content -Encoding utf8`
  to guarantee UTF-8 dotenv output for the release stage

---

## [1.1.1] — 2026-03-14

### Fixed
- `.gitlab-ci.yml`: corrected runner tag from `windows` to `saas-windows-medium-amd64`
- `.gitlab-ci.yml`: added `release` stage matching t3_compute pipeline structure

---

## [1.1.0] — 2026-03-14

### Fixed
- Price formatting now uses natural Python float representation
  (`72.4` not `72.4000`, `0.729` not `0.7290`)

### Changed
- CSV row order: **fixed prices → regular tickers → forex/exchange rates**
- Symbol output names: `.TO` suffix stripped, forex mapped to currency code
  (`CADEUR=X` → `EUR`, `CADUSD=X` → `USD`)
- Menu "Symbols" line shows compact summary when more than 5 symbols configured
- Saving symbols confirms count (`✓  Saved 21 symbol(s).`)

### Added
- `symbol_aliases` config key for custom ticker → display name mappings

---

## [1.0.0] — 2026-03-14

### Added
- Interactive menu: download today, download historical, edit symbols, quit
- `--run`, `--symbols`, `--history`, `--config`, `--version` CLI flags
- Adjusted close price fetch via Yahoo Finance Chart API v8
- US tickers, Canadian `.TO` tickers, and forex `=X` pairs
- Fixed-price support for mutual funds
- Quicken-compatible CSV: `Symbol, Price, Date (MM/DD/YYYY)`
- Platform-aware output directory (Windows `%LOCALAPPDATA%`, Linux/macOS `~/.local/share`)
- Standard library only — no third-party dependencies
- GitLab CI pipeline for Windows .exe via PyInstaller
- `.github/workflows/build_exe.yml` for GitHub Actions mirror release

---
