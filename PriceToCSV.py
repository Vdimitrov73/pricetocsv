"""
PriceToCSV v1.2.7
Download end-of-day adjusted close prices from Yahoo Finance.
Produces Quicken-compatible CSV:  Symbol, Price, Date
Standard library only — no external dependencies.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import logging.handlers
import math
import os
import shutil
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERSION   = "1.2.7"
APP_NAME  = "PriceToCSV"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
LOG_NAME  = "pricetocsv.log"

# Process exit codes (documented in README.md)
EXIT_OK      = 0
EXIT_FAILURE = 1
EXIT_USAGE   = 2
EXIT_PARTIAL = 3

_LOG_MAX_BYTES   = 1_000_000
_LOG_BACKUPS     = 3
_MAX_ATTEMPTS    = 3
_MAX_RETRY_AFTER = 30
_RETRYABLE_HTTP  = (408, 425, 429, 500, 502, 503, 504)

_HEADERS  = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

_log = logging.getLogger(APP_NAME)


# ── Paths ─────────────────────────────────────────────────────────────────────

def data_dir() -> Path:
    """
    MSIX/Store (frozen exe): Documents\\PriceToCSV\\
    Plain Python script    : directory where the script lives
    """
    if getattr(sys, "frozen", False):
        # Frozen MSIX/PyInstaller exe — use Documents
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", wintypes.BYTE * 8),
            ]

        fid = GUID(
            0xFDD39AD0, 0x238F, 0x46AF,
            (0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7)
        )
        path_ptr = wintypes.LPWSTR()
        ret = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(fid), 0, None, ctypes.byref(path_ptr)
        )
        if ret == 0 and path_ptr.value:
            base_path = Path(path_ptr.value)
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        else:
            base_path = Path.home() / "Documents"
        base = base_path / APP_NAME

    else:
        # Plain Python script — use script's own directory
        base = Path(__file__).parent

    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _log.error("Cannot create data directory %s: %s", base, exc)
        print(f"[ERROR] Cannot create data directory {base}: {exc}")
        raise SystemExit(EXIT_USAGE) from exc
    return base

def exe_dir() -> Path:
    """Directory containing the running exe or script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent  # MSIX install dir
    return Path(__file__).parent            # script directory

def resolve_config(override: str | None) -> Path:
    if override:
        return Path(override)

    if getattr(sys, "frozen", False):
        # MSIX: always use persistent data dir
        data_path = data_dir() / "config.json"
        if not data_path.exists():
            bundled = exe_dir() / "config.json"
            if bundled.exists():
                try:
                    shutil.copy2(bundled, data_path)
                except OSError as exc:
                    _log.error("Cannot seed config %s from %s: %s",
                               data_path, bundled, exc)
                    print(f"[WARN] Cannot seed config {data_path}: {exc}")
        return data_path

    # Plain Python: config.json lives next to the script
    return Path(__file__).parent / "config.json"


# ── Console visibility ────────────────────────────────────────────────────────

def _hide_console() -> None:
    """Hide the console window for silent --run mode (frozen exe only)."""
    if sys.platform == "win32":
        import ctypes
        hWnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hWnd:
            ctypes.windll.user32.ShowWindow(hWnd, 0)  # SW_HIDE = 0


# ── Logging ───────────────────────────────────────────────────────────────────

def _configure_streams() -> None:
    """Best effort: make stdout/stderr replace characters they cannot encode."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (OSError, ValueError):
            pass


def setup_logging() -> None:
    """Attach a rotating UTF-8 log file in the data directory (once per process)."""
    if getattr(_log, "_pricetocsv_configured", False):
        return
    try:
        log_path = data_dir() / LOG_NAME
        handler = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=_LOG_MAX_BYTES,
            backupCount=_LOG_BACKUPS,
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"[WARN] Cannot open log file: {exc}")
        return
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(message)s")
    )
    _log.addHandler(handler)
    _log.setLevel(logging.INFO)
    _log.propagate = False
    setattr(_log, "_pricetocsv_configured", True)


# ── Config ────────────────────────────────────────────────────────────────────

_DEFAULT_CFG: dict = {
    "symbols": [],
    "fixed_prices": {},
    "symbol_aliases": {
        "CADEUR=X": "EUR",
        "CADUSD=X": "USD"
    }
}


def _default_config() -> dict:
    return {
        "symbols": [],
        "fixed_prices": {},
        "symbol_aliases": dict(_DEFAULT_CFG["symbol_aliases"]),
    }


def load_config(path: Path) -> dict:
    if not path.exists():
        _log.warning("Config not found: %s; using defaults", path)
        print(f"[WARN] Config not found ({path}); using defaults.")
        return _default_config()
    try:
        with path.open(encoding="utf-8") as f:
            cfg = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        _log.error("Cannot read config %s: %s", path, exc)
        print(f"[WARN] Cannot read config ({exc}); using defaults.")
        return _default_config()

    if not isinstance(cfg, dict):
        _log.error("Config root in %s is %s, expected a JSON object",
                   path, type(cfg).__name__)
        print("[WARN] Config root must be a JSON object; using defaults.")
        return _default_config()

    cfg.setdefault("symbols", [])
    cfg.setdefault("fixed_prices", {})
    cfg.setdefault("symbol_aliases", dict(_DEFAULT_CFG["symbol_aliases"]))

    if not isinstance(cfg.get("symbols"), list):
        _log.warning("Invalid 'symbols' in config; using []")
        print("[WARN] Invalid 'symbols' in config; using [].")
        cfg["symbols"] = []
    else:
        symbols = []
        for item in cfg["symbols"]:
            if isinstance(item, str) and item.strip():
                symbols.append(item)
            else:
                _log.warning("Ignoring non-string symbol entry: %r", item)
                print(f"[WARN] Ignoring non-string symbol entry: {item!r}")
        cfg["symbols"] = symbols

    if not isinstance(cfg.get("fixed_prices"), dict):
        _log.warning("Invalid 'fixed_prices' in config; using {}")
        print("[WARN] Invalid 'fixed_prices' in config; using {}.")
        cfg["fixed_prices"] = {}

    if not isinstance(cfg.get("symbol_aliases"), dict):
        _log.warning("Invalid 'symbol_aliases' in config; using defaults")
        print("[WARN] Invalid 'symbol_aliases' in config; using defaults.")
        cfg["symbol_aliases"] = dict(_DEFAULT_CFG["symbol_aliases"])
    else:
        aliases = {}
        for key, value in cfg["symbol_aliases"].items():
            if isinstance(key, str) and isinstance(value, str):
                aliases[key] = value
            else:
                _log.warning("Ignoring invalid alias entry: %r: %r", key, value)
                print(f"[WARN] Ignoring invalid alias entry: {key!r}: {value!r}")
        cfg["symbol_aliases"] = aliases

    return cfg


def save_config(cfg: dict, path: Path) -> bool:
    """Back up the current config, then write the new one atomically."""
    backup = path.with_name(path.name + ".bak")
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        if path.exists():
            shutil.copy2(path, backup)
        with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(cfg, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp_path.replace(path)
        _log.info("Config saved to %s", path)
        return True
    except OSError as exc:
        _log.error("Cannot save config %s: %s", path, exc)
        print(f"[WARN] Cannot save config: {exc}")
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# ── Symbol helpers ────────────────────────────────────────────────────────────

def display_name(symbol: str, aliases: dict) -> str:
    """
    Convert internal ticker to Quicken-friendly output name:
      CADEUR=X  →  EUR   (via alias or auto: last 3 chars before =X)
      VUS.TO    →  VUS   (strip .TO suffix)
      VTI       →  VTI   (unchanged)
    """
    if symbol in aliases:
        return aliases[symbol]
    if symbol.endswith(".TO"):
        return symbol[:-3]
    if symbol.endswith("=X") and len(symbol) >= 5:
        return symbol[-5:-2]
    return symbol


def is_forex(symbol: str) -> bool:
    return symbol.endswith("=X")


# ── Yahoo Finance ─────────────────────────────────────────────────────────────

def _retry_after_seconds(exc: urllib.error.HTTPError) -> int | None:
    """Numeric Retry-After (seconds) from a 429 response, capped at _MAX_RETRY_AFTER."""
    try:
        raw = exc.headers.get("Retry-After") if exc.headers else None
    except (AttributeError, TypeError):
        return None
    if not raw:
        return None
    try:
        seconds = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if seconds < 0:
        return None
    return min(seconds, _MAX_RETRY_AFTER)


def _get_json(url: str) -> dict | None:
    req = urllib.request.Request(url, headers=_HEADERS)
    for attempt in range(_MAX_ATTEMPTS):
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in _RETRYABLE_HTTP and attempt < _MAX_ATTEMPTS - 1:
                wait = _retry_after_seconds(exc) if exc.code == 429 else None
                if wait is None:
                    wait = 1 << attempt  # 1, 2 seconds
                _log.warning("HTTP %s for %s; retrying in %ss", exc.code, url, wait)
                print(f"HTTP {exc.code}, retrying in {wait}s...")
                time.sleep(wait)
                continue
            _log.error("HTTP %s for %s", exc.code, url)
            print(f"HTTP {exc.code} - symbol not found or rate-limited")
        except urllib.error.URLError as exc:
            if attempt < _MAX_ATTEMPTS - 1:
                wait = 1 << attempt  # 1, 2 seconds
                _log.warning("Network error for %s: %s (retry in %ss)",
                             url, exc.reason, wait)
                print(f"Network error ({exc.reason}), retrying in {wait}s...")
                time.sleep(wait)
                continue
            _log.error("Network error for %s: %s", url, exc.reason)
            print(f"Network error: {exc.reason}")
        except (TimeoutError, socket.timeout) as exc:
            if attempt < _MAX_ATTEMPTS - 1:
                wait = 1 << attempt  # 1, 2 seconds
                _log.warning("Timeout for %s: %s (retry in %ss)", url, exc, wait)
                print(f"Timeout ({exc}), retrying in {wait}s...")
                time.sleep(wait)
                continue
            _log.error("Timeout for %s: %s", url, exc)
            print(f"Timeout: {exc}")
        except (json.JSONDecodeError, OSError) as exc:
            _log.error("Response error for %s: %s", url, exc)
            print(f"Response error: {exc}")
        except Exception as exc:
            _log.exception("Unexpected error for %s", url)
            print(f"Unexpected error: {exc}")
        break
    return None


def fetch_prices(symbol: str, period1: int, period2: int) -> list[tuple[str, float]]:
    """Return list of (MM/DD/YYYY, price) for adjusted close."""
    encoded = urllib.parse.quote(symbol, safe="")
    url = (
        f"{YAHOO_URL}{encoded}"
        f"?interval=1d&period1={period1}&period2={period2}&events=adjclose"
    )
    data = _get_json(url)
    if data is None:
        return []
    try:
        result = data["chart"]["result"][0]
        meta = result.get("meta") or {}
        meta_sym = meta.get("symbol", "") if isinstance(meta, dict) else ""
        if meta_sym and str(meta_sym).upper() != symbol.upper():
            _log.error("Symbol mismatch for %s: API returned %s", symbol, meta_sym)
            print(f"Symbol mismatch: requested {symbol}, got {meta_sym}")
            return []
        timestamps = result.get("timestamp") or []
        adj_close  = result["indicators"]["adjclose"][0]["adjclose"]
    except (KeyError, IndexError, TypeError, AttributeError):
        _log.error("Unexpected API response structure for %s", symbol)
        print("Unexpected API response structure")
        return []

    if not isinstance(timestamps, list) or not isinstance(adj_close, list):
        _log.error("Malformed price series for %s: timestamp=%s adjclose=%s",
                   symbol, type(timestamps).__name__, type(adj_close).__name__)
        print(f"Malformed price series for {symbol}")
        return []

    if len(timestamps) != len(adj_close):
        _log.error("Data length mismatch for %s: %d prices vs %d timestamps",
                   symbol, len(adj_close), len(timestamps))
        print(f"Data length mismatch for {symbol}: "
              f"{len(adj_close)} prices vs {len(timestamps)} timestamps")
        return []

    rows: list[tuple[str, float]] = []
    for ts, price in zip(timestamps, adj_close):
        if isinstance(ts, bool) or not isinstance(ts, (int, float)):
            _log.warning("Skipping non-numeric timestamp for %s: %r", symbol, ts)
            continue
        if isinstance(price, bool) or not isinstance(price, (int, float)):
            _log.warning("Skipping non-numeric price for %s: %r", symbol, price)
            continue
        if not math.isfinite(price):
            _log.warning("Skipping non-finite price for %s: %r", symbol, price)
            continue
        try:
            date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%m/%d/%Y")
        except (OverflowError, OSError, ValueError) as exc:
            _log.warning("Skipping invalid timestamp %r for %s: %s", ts, symbol, exc)
            continue
        rows.append((date_str, round(float(price), 4)))
    return rows


# ── Download orchestration ────────────────────────────────────────────────────

def _to_ts(date_str: str) -> int:
    return int(datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


def _dedupe(items: list[str]) -> list[str]:
    """Return items with duplicates removed, preserving first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _fixed_price_value(value: object) -> float | None:
    """Coerce a fixed price to a positive finite float, else return None."""
    if isinstance(value, bool):
        return None
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val <= 0:
        return None
    return val


def _fetch_sym(sym: str, p1: int, p2: int, historical: bool) -> list[tuple[str, float]] | None:
    """Fetch prices for one symbol; returns None on failure."""
    print(f"  {sym:<16}", end=" ", flush=True)
    prices = fetch_prices(sym, p1, p2)
    if not prices:
        print("- no data retrieved")
        _log.warning("No data retrieved for %s", sym)
        return None
    if historical:
        print(f"{len(prices)} record(s)")
        _log.info("%s: %d record(s)", sym, len(prices))
        return prices
    else:
        date_str, price = prices[-1]
        print(f"{price}  ({date_str})")
        _log.info("%s: %s (%s)", sym, price, date_str)
        return [prices[-1]]


def run_download(
    cfg:     dict,
    symbols: list[str] | None = None,
    start:   str | None       = None,
    end:     str | None       = None,
    out_dir: Path | None      = None,
) -> int:
    """Download prices and write the CSV. Returns EXIT_OK, EXIT_FAILURE or EXIT_PARTIAL."""
    out_dir  = out_dir or data_dir()
    active   = _dedupe([
        s.strip().upper() for s in (symbols or cfg.get("symbols", []))
        if isinstance(s, str) and s.strip()
    ])
    fixed    = {str(k).upper(): v for k, v in cfg.get("fixed_prices", {}).items()}
    aliases  = {
        str(k).upper(): v for k, v in cfg.get("symbol_aliases", {}).items()
        if isinstance(v, str)
    }

    if not active and not fixed:
        _log.warning("No symbols configured")
        print("[WARN] No symbols configured. Use option 3 in the menu or --symbols.")
        return EXIT_FAILURE

    # Partition into regular tickers vs forex
    regular = [s for s in active if not is_forex(s)]
    forex   = [s for s in active if is_forex(s)]

    historical = bool(start and end)
    today_str  = datetime.today().strftime("%m/%d/%Y")

    if historical:
        p1    = _to_ts(start)
        p2    = _to_ts(end) + 86399
        label = f"{start.replace('-','')}_{end.replace('-','')}"
        print(f"\nDownloading historical prices  ({start} -> {end})\n")
        _log.info("Historical download: %s to %s (%d symbol(s))",
                  start, end, len(active))
    else:
        now   = int(time.time())
        p1    = now - 86400 * 7
        p2    = now
        label = datetime.today().strftime("%Y%m%d")
        print(f"\nDownloading end-of-day prices  ({datetime.today().strftime('%Y-%m-%d')})\n")
        _log.info("End-of-day download (%d symbol(s))", len(active))

    # ── Validate fixed prices first (no output rows yet) ───────────────────
    fixed_valid: list[tuple] = []
    for sym, price in fixed.items():
        price_f = _fixed_price_value(price)
        if price_f is None:
            _log.warning("Invalid fixed price for %s: %r (skipped)", sym, price)
            print(f"  {sym:<16} [WARN] invalid fixed price {price!r} - skipped")
            continue
        price_f = round(price_f, 4)
        out_sym = display_name(sym, aliases)
        print(f"  {sym:<16} {price_f}  (fixed)")
        _log.info("%s: %s (fixed)", sym, price_f)
        fixed_valid.append((sym, out_sym, price_f))

    # ── Section 2: Regular tickers ────────────────────────────────────────────
    regular_rows: list[tuple] = []
    failed: list[str] = []
    for sym in regular:
        if sym in fixed:
            continue
        result = _fetch_sym(sym, p1, p2, historical)
        if result is None:
            failed.append(sym)
            continue
        out_sym = display_name(sym, aliases)
        for date_str, price in result:
            regular_rows.append((out_sym, round(price, 4), date_str))

    # ── Section 3: Forex / exchange rates ─────────────────────────────────────
    forex_rows: list[tuple] = []
    for sym in forex:
        if sym in fixed:
            continue
        result = _fetch_sym(sym, p1, p2, historical)
        if result is None:
            failed.append(sym)
            continue
        out_sym = display_name(sym, aliases)
        for date_str, price in result:
            forex_rows.append((out_sym, round(price, 4), date_str))

    # A run that requested market symbols must not silently emit a fixed-only CSV.
    # Symbols covered by fixed_prices are not Yahoo requests, so they don't trip this.
    yahoo_active = [s for s in active if s not in fixed]
    if yahoo_active and not regular_rows and not forex_rows:
        _log.error("No Yahoo Finance data retrieved for: %s", ", ".join(yahoo_active))
        print("\n[ERROR] No Yahoo Finance data retrieved; CSV not written.")
        return EXIT_FAILURE

    # ── Section 1 (deferred): Fixed rows ──────────────────────────────────────
    fixed_rows: list[tuple] = []
    if historical:
        dates = sorted(
            {r[2] for r in regular_rows + forex_rows},
            key=lambda d: datetime.strptime(d, "%m/%d/%Y"),
        )
        if not dates:
            dates = [datetime.strptime(start, "%Y-%m-%d").strftime("%m/%d/%Y")]
        for _sym, out_sym, price_f in fixed_valid:
            for d in dates:
                fixed_rows.append((out_sym, price_f, d))
    else:
        for _sym, out_sym, price_f in fixed_valid:
            fixed_rows.append((out_sym, price_f, today_str))

    rows = fixed_rows + regular_rows + forex_rows

    if not rows:
        _log.error("No data to write")
        print("\n[WARN] No data to write.")
        return EXIT_FAILURE

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _log.error("Cannot create output dir %s: %s", out_dir, exc)
        print(f"[ERROR] Cannot create output dir {out_dir}: {exc}")
        return EXIT_FAILURE
    csv_path = out_dir / f"prices_{label}.csv"
    tmp_path = csv_path.with_name(f"{csv_path.name}.{os.getpid()}.tmp")
    try:
        with tmp_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Symbol", "Price", "Date"])
            writer.writerows(rows)
            f.flush()
            os.fsync(f.fileno())
        tmp_path.replace(csv_path)
    except OSError as exc:
        _log.error("Cannot write CSV %s: %s", csv_path, exc)
        print(f"[ERROR] Cannot write CSV {csv_path}: {exc}")
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return EXIT_FAILURE

    _log.info("Wrote %d row(s) to %s", len(rows), csv_path)
    print(f"\n  [OK]  {len(rows)} row(s) written -> {csv_path}\n")

    if failed:
        _log.error("Failed symbols: %s", ", ".join(failed))
        print(f"  [WARN] Failed symbols: {', '.join(failed)}\n")
        return EXIT_PARTIAL
    return EXIT_OK


# ── Menu helpers ──────────────────────────────────────────────────────────────

_SEP_W = 54
_SEP   = "-" * _SEP_W


def _sym_summary(syms: list[str], max_show: int = 5) -> str:
    """Compact one-line summary — show first N symbols then (+X more)."""
    if not syms:
        return "(none)"
    if len(syms) <= max_show:
        return ", ".join(syms)
    shown = ", ".join(syms[:max_show])
    return f"{shown}  (+{len(syms) - max_show} more)"


def _prompt(text: str) -> str | None:
    """Read a line from stdin; return None on EOF or Ctrl+C."""
    try:
        return input(text)
    except (EOFError, KeyboardInterrupt):
        return None


# ── Interactive menu ──────────────────────────────────────────────────────────

def menu(cfg: dict, cfg_path: Path) -> None:
    out = data_dir()
    closed_msg = "\n  Input closed. Goodbye!\n"

    while True:
        syms  = cfg.get("symbols", [])
        fixed = cfg.get("fixed_prices", {})

        print(f"\n{_SEP}")
        print(f"  PriceToCSV  v{VERSION}")
        print(_SEP)
        print(f"  Symbols : {_sym_summary(syms)}")
        print(f"  Fixed   : {', '.join(fixed) or '(none)'}")
        print(f"  Output  : {out}")
        print(_SEP)
        print("  1  Download prices (today)")
        print("  2  Download historical prices")
        print("  3  Edit symbol list")
        print("  Q  Quit")
        print(_SEP)

        answer = _prompt("  Select: ")
        if answer is None:
            print(closed_msg)
            break
        choice = answer.strip().upper()

        if choice == "1":
            run_download(cfg, out_dir=out)

        elif choice == "2":
            print()
            start_raw = _prompt("  Start date (YYYY-MM-DD): ")
            end_raw   = _prompt("  End date   (YYYY-MM-DD): ")
            if start_raw is None or end_raw is None:
                print(closed_msg)
                break
            start = start_raw.strip()
            end   = end_raw.strip()
            try:
                datetime.strptime(start, "%Y-%m-%d")
                datetime.strptime(end,   "%Y-%m-%d")
            except ValueError:
                print("  [ERROR] Invalid date. Use YYYY-MM-DD.")
                continue
            if start > end:
                print("  [ERROR] Start date must be before end date.")
                continue
            run_download(cfg, start=start, end=end, out_dir=out)

        elif choice == "3":
            print(f"\n  Current symbols ({len(syms)}): {_sym_summary(syms, max_show=8)}")
            raw = _prompt("  New list (comma-separated, blank to cancel): ")
            if raw is None:
                print(closed_msg)
                break
            raw = raw.strip()
            if raw:
                cfg["symbols"] = [s.strip().upper() for s in raw.split(",") if s.strip()]
                if save_config(cfg, cfg_path):
                    print(f"  [OK]  Saved {len(cfg['symbols'])} symbol(s).")

        elif choice == "Q":
            print("\n  Goodbye!\n")
            break

        else:
            print("  Invalid option. Enter 1, 2, 3 or Q.")


# ── CLI entry point ───────────────────────────────────────────────────────────

def _system_exit_code(exc: SystemExit) -> int:
    return exc.code if isinstance(exc.code, int) else EXIT_USAGE


def main() -> int:
    _configure_streams()
    ap = argparse.ArgumentParser(
        prog="PriceToCSV",
        description=(
            "Download end-of-day adjusted close prices from Yahoo Finance "
            "and export as Quicken-compatible CSV (Symbol, Price, Date)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  PriceToCSV.exe --run                              Download today (config symbols)
  PriceToCSV.exe --symbols VTI VXUS VUS.TO          Download today (custom symbols)
  PriceToCSV.exe --history 2025-01-01 2025-01-31    Historical range
  PriceToCSV.exe --config my_config.json --run      Custom config

  python PriceToCSV.py                              Interactive menu (Python)
  python PriceToCSV.py --run                        Download today (Python)
        """,
    )
    ap.add_argument("--run",     action="store_true",
                    help="Non-interactive: download today's prices using config symbols")
    ap.add_argument("--symbols", nargs="+", metavar="SYMBOL",
                    help="Override ticker list (e.g. VTI VXUS VUS.TO)")
    ap.add_argument("--history", nargs=2, metavar=("START", "END"),
                    help="Historical range in YYYY-MM-DD format")
    ap.add_argument("--config",  metavar="FILE",
                    help="Path to a custom config.json")
    ap.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    try:
        args = ap.parse_args()
    except SystemExit as exc:              # --help / --version / usage error
        return _system_exit_code(exc)

    try:
        setup_logging()                    # must precede _hide_console()
    except SystemExit as exc:
        return _system_exit_code(exc)

    if args.run and getattr(sys, "frozen", False):
        _hide_console()

    _log.info("%s %s starting; argv=%s", APP_NAME, VERSION, sys.argv[1:])

    try:
        cfg_path = resolve_config(args.config)
    except SystemExit as exc:
        return _system_exit_code(exc)

    if args.config and not cfg_path.exists():
        _log.error("Config file not found: %s", cfg_path)
        print(f"[ERROR] Config file not found: {cfg_path}")
        return EXIT_USAGE

    cfg = load_config(cfg_path)

    symbols = [s.upper() for s in args.symbols] if args.symbols else None
    start   = args.history[0] if args.history else None
    end     = args.history[1] if args.history else None

    for label, val in [("--history START", start), ("--history END", end)]:
        if val:
            try:
                datetime.strptime(val, "%Y-%m-%d")
            except ValueError:
                message = f"{label} must be YYYY-MM-DD, got: {val!r}"
                _log.error("%s", message)
                ap.print_usage(sys.stderr)
                print(f"{ap.prog}: error: {message}", file=sys.stderr)
                return EXIT_USAGE

    if start and end and start > end:
        message = "--history START must be before END date."
        _log.error("%s (%s > %s)", message, start, end)
        ap.print_usage(sys.stderr)
        print(f"{ap.prog}: error: {message}", file=sys.stderr)
        return EXIT_USAGE

    if args.run or args.symbols or args.history:
        try:
            return run_download(cfg, symbols=symbols, start=start, end=end)
        except SystemExit as exc:
            return _system_exit_code(exc)

    if not getattr(sys.stdin, "isatty", lambda: False)():
        _log.error("Interactive menu requested without a TTY; use --run")
        print("[ERROR] No interactive terminal detected. "
              "Use --run for scheduled or redirected runs.")
        return EXIT_USAGE

    try:
        menu(cfg, cfg_path)
    except SystemExit as exc:
        return _system_exit_code(exc)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
