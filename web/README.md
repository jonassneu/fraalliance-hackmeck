# Site tools

Two browser tools for the start page (`site/index.html`, written by [`fra/simplepage.py`](../fra/simplepage.py)).
They are not needed to run the forecast.

```bash
cd web && npm ci && cd ..
node web/check.mjs            # the page on 8 screen sizes, light and dark: layout and behaviour
node web/shot.mjs             # the README pictures -> assets/screenshots/
```

| File | Purpose |
| --- | --- |
| `check.mjs` | Loads the page on phone and desk sizes and fails when something is wider than the screen, text is cut off or sits on other text, the lanes and the time ruler do not line up, the light / dark button, reading an hour, the keyboard or full screen do not work, or a script error appears |
| `shot.mjs` | Takes the pictures the README shows; a fixed clock (`node web/shot.mjs page.html out/ 2026-11-29T12:40:00Z`) shows a page as it was then |

Both use `playwright-core` with a Chrome or Chromium that is already installed: `CHROME_PATH`, else the Playwright
cache, else the system's browser.
