#!/usr/bin/env bash
set -euo pipefail
pip install -r requirements.txt
# No sudo / --with-deps on Render native runtime. Keep binaries with the installed package.
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-0}"
python -m playwright install chromium
# A missing system library should not prevent the existing site from starting.
python - <<'PY' || echo 'WARNING: Chromium smoke test failed; check system libraries / use Docker if needed.'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page();page.set_content('<h1>Seeda build check</h1>');assert page.locator('h1').inner_text()=='Seeda build check';browser.close()
print('Chromium smoke test OK')
PY
