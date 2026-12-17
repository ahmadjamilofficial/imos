from __future__ import annotations

import subprocess
import sys


def test_browser_adapter_import_does_not_load_unrelated_webapp_integrations() -> None:
    code = (
        "import sys; "
        "from imos.adapters.webapps.browser_adapter import BrowserAdapter; "
        "assert 'imos.adapters.webapps.airtable_adapter' not in sys.modules; "
        "assert 'imos.adapters.webapps.asana_adapter' not in sys.modules; "
        "assert 'aiohttp' not in sys.modules"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
