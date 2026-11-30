"""Frontend checks run with Node.js (skipped when Node is not installed).

- JavaScript syntax of app.js and admin.js.
- tests/js/test_render.cjs: the answer renderer escapes HTML (XSS protection),
  turns [S1] into citation chips and formats lists/headings.

Node is found on PATH, or via the NODE_BIN environment variable (e.g. a portable
Node in the Downloads folder).
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = os.getenv("NODE_BIN") or shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node.js not installed (set NODE_BIN to run these tests)")


@pytest.mark.parametrize("script", ["app.js", "admin.js"])
def test_javascript_syntax(script):
    result = subprocess.run([NODE, "--check", str(ROOT / "app" / "web" / "static" / script)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_renderer_escapes_html_and_formats_citations():
    result = subprocess.run([NODE, str(ROOT / "tests" / "js" / "test_render.cjs"),
                             str(ROOT / "app" / "web" / "static" / "app.js")], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
