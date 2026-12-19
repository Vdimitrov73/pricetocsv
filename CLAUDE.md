# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

PriceToCSV is a Python tool for Canadian and US investors that downloads end-of-day adjusted close prices from Yahoo Finance and exports them as Quicken-compatible CSV files. It supports both US tickers (`VTI`, `TLT`, `AAPL`) and Canadian TSX tickers (`VUS.TO`, `XIC.TO`) with automatic symbol conversion.

## Development Environment

- **Language**: Python 3.9+
- **Dependencies**: Standard library only (no external packages)
- **Main script**: `PriceToCSV.py`
- **Configuration**: `config.json`

## Common Development Tasks

### Running the Application
```bash
# Interactive menu (Python)
python PriceToCSV.py

# Download today's prices (non-interactive)
python PriceToCSV.py --run

# Custom symbols
python PriceToCSV.py --symbols VTI VXUS VUS.TO

# Historical data
python PriceToCSV.py --history 2025-01-01 2025-01-31

# Custom config file
python PriceToCSV.py --config my_config.json --run
```

### Testing
```bash
# Verify version and CLI help
python PriceToCSV.py --version
python PriceToCSV.py --help

# Test symbol conversion logic
python -c "from PriceToCSV import display_name; print(display_name('VUS.TO', {}))"
```

No automated test suite exists; CI builds and publishes releases only.

### Code Structure
- **`PriceToCSV.py`**: Main application with CLI interface and Yahoo Finance integration
- **`config.json`**: Symbol list, fixed prices, and symbol aliases
- **`data_dir()`**: Handles Windows data directory for MSIX/frozen executables
- **`fetch_prices()`**: Yahoo Finance API integration
- **`display_name()`**: Symbol conversion for Quicken compatibility

### Key Functions
- `run_download()`: Main download orchestration
- `fetch_prices()`: Yahoo Finance API calls
- `display_name()`: Symbol name conversion
- `load_config()`/`save_config()`: Configuration management

### Adding New Features
1. Update `PriceToCSV.py` with new functionality
2. Add corresponding CLI arguments in `main()`
3. Update `README.md` with usage examples
4. Test with both interactive and CLI modes

### Symbol Management
- **US tickers**: Use symbols like `VTI`, `TLT`, `AAPL`
- **TSX tickers**: Use symbols like `VUS.TO`, `XIC.TO` (auto-converts to `VUS`, `XIC`)
- **Forex**: Use symbols like `CADEUR=X`, `CADUSD=X` (auto-converts to `EUR`, `USD`)
- **Fixed prices**: Add mutual funds to `fixed_prices` dictionary

### Configuration
- **Symbol aliases**: Map forex symbols to display names
- **Fixed prices**: Set static prices for mutual funds (positive finite numbers only)
- **Search order**: `--config` override → `%USERPROFILE%\Documents\PriceToCSV\config.json` (frozen exe/MSIX, seeded from bundled copy) → `config.json` next to `PriceToCSV.py` (plain Python). No CWD lookup. A missing explicit `--config` path exits with code `2`.
- **Saving**: `save_config()` returns `bool`, backs up to `config.json.bak`, and writes atomically (temp file + `fsync` + `replace`).

### Output Format
- CSV format: `Symbol,Price,Date`
- Precision: 4 decimal places for prices
- Date format: `MM/DD/YYYY`
- Output directory: `%USERPROFILE%\Documents\PriceToCSV\` (frozen exe/MSIX); script directory when run with plain Python
- Log file: `pricetocsv.log` in the same directory (UTF-8, rotating 1 MB × 3 backups), initialized in `main()` before `_hide_console()`
- Exit codes: `0` success, `1` total failure (no CSV / no Yahoo data for requested symbols), `2` invalid usage or config/data-dir error, `3` partial success (CSV written, some symbols failed)

### Windows Integration
- **MSIX/frozen**: Uses Windows known folder API (`FOLDERID_Documents`) for data directory
- **Console visibility**: Auto-hides console for non-interactive `--run` mode (frozen exe only)
- **Console encoding**: `sys.stdout`/`sys.stderr` reconfigured with `errors="replace"`; status messages are ASCII only
- **Task scheduling**: Recommended for daily downloads at 4:20 PM ET

### Yahoo Finance API
- **Endpoint**: `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}`
- **Parameters**: `interval=1d`, `period1`, `period2`, `events=adjclose`
- **Rate limiting**: Handle HTTP errors gracefully
- **Data**: Adjusted close prices only

## Architecture Notes

- **Single-file design**: All functionality in one Python script
- **Standard library only**: No external dependencies for portability
- **Config-driven**: All user settings in JSON configuration
- **Cross-platform (source)**: Plain Python runs on Windows/macOS/Linux; the frozen exe targets Windows and uses `FOLDERID_Documents` for its data directory
- **Windows-focused**: MSIX support and Task Scheduler integration

## Testing Strategy

- **Unit tests**: Test individual functions (symbol conversion, config loading)
- **Integration tests**: Test full download flow with mock API responses
- **CLI tests**: Test command-line argument parsing and behavior
- **Configuration tests**: Test config file loading and validation

## Deployment Notes

- **Standalone executable**: Built with PyInstaller (`pyinstaller==6.11.1`) for Windows
- **Microsoft Store**: Auto-updates and no SmartScreen warnings; MSIX packaging is handled externally, outside this repository (neither CI workflow builds the MSIX)
- **ZIP release**: Standalone `.exe` with no Python required; bundle includes `ImportPrices.vbs`, `QUICKEN_SETUP.md`, `INSTALL.md`, `CHANGELOG.md`, `LICENSE`, and `SHA256SUMS.txt`
- **Python version**: Compatible with Python 3.9+

## Common Issues

- **Rate limiting**: Yahoo Finance may return HTTP 429
- **Symbol not found**: Verify ticker symbols are valid
- **Date range**: Historical data limited by Yahoo Finance availability
- **Windows permissions**: Ensure write access to data directory

## Performance Considerations

- **API calls**: One per symbol per run (no response cache; re-runs fetch again)
- **Memory usage**: Minimal, processes one symbol at a time
- **File I/O**: Atomic CSV writes with `flush()` + `fsync()` + `replace()`
- **Network**: 10s timeout, 3 attempts with 1s/2s backoff, HTTP `Retry-After` honored on 429 (capped at 30s)

## CI/CD and Releases
- **GitLab CI** (`.gitlab-ci.yml`): builds the EXE on `vX.X.X` tags, uploads the zip, `setup.bat`, and `SHA256SUMS.txt` to the Generic Package Registry, and creates a release linking to those permanent URLs
- **GitHub Actions** (`build_exe.yml`): mirrors via GitLab push mirror, triggers on the same tags; `build` job packages the bundle and `release` job (with `contents: write`) creates the GitHub release
- **Tagging**: `git tag vX.X.X && git push origin vX.X.X` triggers both pipelines
- **`version.txt`**: PyInstaller version file, patched automatically by CI from the tag; both pipelines fail if `VERSION` in `PriceToCSV.py` does not match the tag
- **Pinned tools**: `pyinstaller==6.11.1` in both pipelines; `release-cli:v0.22.0` pinned in GitLab

## VBScript Integration
- **`ImportPrices.vbs`**: automates Quicken price import via SendKeys and refreshes currency rates through One Step Update (external feed); falls back to the newest `prices_*.csv` with a Yes/No prompt and exits non-zero on failure
- Requires Quicken 2007–2013, launched via custom Quicken toolbar button
- Setup instructions in `QUICKEN_SETUP.md`