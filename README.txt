# Matcha Tracker scraper update

Replace/add these files in the repository:

- `scripts/scraper.py`
- `scripts/update_data.py`
- `requirements.txt`
- `.github/workflows/update.yml`

The workflow uses one headless Chromium browser and one page, navigating product pages sequentially.
It installs Playwright Chromium and allows up to 30 minutes per run.

Important:
- Disable the Tampermonkey script's GitHub upload while Actions is the sole writer of `docs/data.json`.
- The Taiwan shipping AJAX action (`shipping_calculator`) is carried over from the supplied v2.5 userscript. It has not been independently verified against a live Network request. Unknown responses are marked unknown, not as Taiwan-prohibited.
- The first Actions run is a real-world compatibility test. The shop may block cloud runner traffic or change its page markup.
