============================================================
  PriceToCSV — Quick Start
============================================================

STEP 1 — Get the tool
---------------------
  Microsoft Store (recommended — auto-updates, no warnings):
    Search for PriceToCSV in the Microsoft Store, then
    launch it from the Start menu.

  ZIP release:
    Double-click PriceToCSV.exe   (no Python required)
    or: python PriceToCSV.py      (if you have Python 3.9+)

STEP 2 — Use the menu
----------------------
  1  Download prices (today)
  2  Download historical prices
  3  Edit symbol list
  Q  Quit

  Or skip the menu entirely (ideal for scheduled runs):

  PriceToCSV.exe --run
  PriceToCSV.exe --symbols VTI VXUS VUS.TO TLT
  PriceToCSV.exe --history 2025-01-01 2025-01-31
  PriceToCSV.exe --version

  Exit codes: 0 = success, 1 = total failure, 2 = invalid usage,
              3 = partial success (CSV written, some symbols failed).

STEP 3 — Find your CSV
-----------------------
  Frozen exe / MSIX:
    %USERPROFILE%\Documents\PriceToCSV\prices_YYYYMMDD.csv
  Plain Python:  next to PriceToCSV.py

  Log file: %USERPROFILE%\Documents\PriceToCSV\pricetocsv.log
            (plain Python: next to PriceToCSV.py)

STEP 4 — Import into Quicken
-----------------------------
  AUTOMATED (recommended):
    Use ImportPrices.vbs for one-click import + currency update.
    See QUICKEN_SETUP.md for setup instructions.

  MANUAL:
    File > Import > Import Prices
    Select the CSV file and click Import.

    CSV format:  Symbol, Price, Date (MM/DD/YYYY)

    NOTE: EUR and USD exchange rates in the CSV are NOT imported
    by Quicken's price import. The automated script updates them
    from the external Quicken currency feed (see QUICKEN_SETUP.md).
    Manual fallback: Tools > Currency List > double-click USD or
    EUR > enter rate.

STEP 5 — Schedule daily downloads (optional)
---------------------------------------------
  Recommended run time: 4:20 PM ET (North American markets
  close at 4:00 PM ET — prices are final by ~4:15 PM ET).

  Windows Task Scheduler:
  1. Open Task Scheduler > Create Basic Task
  2. Trigger: Daily at 4:20 PM
  3. Action: Start a program
     Program : C:\path\to\PriceToCSV.exe
     Arguments: --run
     Start in : optional (the exe always uses Documents\PriceToCSV)
  4. Click Finish

  A non-zero exit code (1, 2 or 3) is shown as the task's last run
  result and logged in pricetocsv.log.

  MS Store users: PriceToCSV is installed system-wide.
  Use the full path shown in Task Scheduler when browsing
  for the executable.

============================================================
  For full documentation see README.md
  For Quicken automation see QUICKEN_SETUP.md
============================================================
