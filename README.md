# Follow the Money: Virginia campaign finance

A searchable explorer for every campaign finance record filed with the Virginia Department of Elections (State Board of Elections), 1999 to today.

## How it works

- **Nightly build** (`.github/workflows/build.yml`): downloads the Department's published CSV files (`scripts/fetch.sh`; newest three monthly folders each night, everything on the 1st of the month), rebuilds the data (`scripts/build.py`) and the site (`scripts/build-web.mjs`).
- **Data** (`site/data/`): small JSON summaries for the overview pages, plus Parquet files (transactions by year, reports, donors, payees) that the browser queries directly with DuckDB-WASM. No server or database is needed.
- **Nothing is dropped**: every row SBE publishes is kept. Each record carries `latest` (newest version of its report) and `kind` (regular or large-gift report); totals use the newest regular reports to avoid double counting.
- **Hosting**: GitHub Pages, deployed from the workflow once the repository is public.

Personal project, not official.
