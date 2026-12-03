# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the display text in the browser with known dot rows."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from urllib.parse import quote

from test_rigs import Browser, wait_for


PAGE = Path(__file__).resolve().parents[1] / "brl-view"
BROWSER = os.environ.get("BRAILLE_BROWSER") or str(
    Path.home() / ".cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell"
)


class DisplayDecodeTests(unittest.TestCase):
    def test_decoded_rows(self):
        html = (PAGE / "index.html").read_text(encoding="utf-8")
        script = (PAGE / "display.js").read_text(encoding="utf-8")
        html = html.replace('<script src="/display.js" defer></script>', "")
        html = html.replace('</body>', f"<script>{script}</script></body>")
        url = "data:text/html," + quote(html)
        with tempfile.TemporaryDirectory() as temporary:
            with Browser(BROWSER, Path(temporary)).open(url + "#english") as browser:
                wait_for(lambda: browser.evaluate("typeof draw === 'function'"),
                         "Display script did not load")
                for dots, expected, labels in (
                    ([0x13, 0x11, 0x07, 0x07, 0x15], "hello", list("hello")),
                    ([0xD3, 0x51, 0x87, 0x07, 0x15], "hello", list("hello")),
                    ([0x20, 0x13, 0, 0x3C, 0x01, 0x03, 0x16], "H 12!",
                     ["", "H", "", "", "1", "2", "!"]),
                    ([0x3C, 0x01, 0x20, 0x20, 0x01, 0x03, 0x20, 0x04, 0x09], "1ABc",
                     ["", "1", "", "", "A", "B", "", "", "c"]),
                    ([], "", []),
                ):
                    row = (dots + [0] * 40)[:40]
                    with self.subTest(dots=dots):
                        actual = browser.evaluate(f"""(() => {{
                            draw({json.dumps(row)});
                            return [document.querySelector('#row-text')?.textContent ?? null,
                                    Array.from(document.querySelectorAll('.character'),
                                               label => label.textContent)];
                        }})()""")
                        self.assertEqual(actual, [expected, (labels + [""] * 40)[:40]])
            with Browser(BROWSER, Path(temporary)).open(url) as browser:
                wait_for(lambda: browser.evaluate("typeof draw === 'function'"),
                         "Display script did not load")
                self.assertEqual(
                    browser.evaluate("""draw([0x13, 0x11, 0xC7, 0x07, 0x15, 0, 0x02, 0x06, 0]);
                        document.querySelector('#row-text').textContent"""),
                    "hello 12",
                )


if __name__ == "__main__":
    unittest.main()
