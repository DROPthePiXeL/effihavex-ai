# Frontend development

The first panel uses a native custom element, Shadow DOM and Home Assistant's built-in icons. This keeps the frontend framework-free and gives the integration no extra runtime dependencies. The panel loads from the Home Assistant origin. It uses no external fonts, scripts or CDN connections.

- `custom_components/effihavex_ai/panel/advisory-panel.js` contains the view, state and English and Polish dictionaries.
- `custom_components/effihavex_ai/panel/panel.css` contains layout and component styles.
- `custom_components/effihavex_ai/panel/tokens.css` provides theme values. Keep the primary light tokens synchronized with [the design token reference](../branding/tokens.json).
- `custom_components/effihavex_ai/advisory_panel.py` registers the panel and local routes. Update the asset list when adding runtime assets.

Panel mutations use Home Assistant's administrator-authorized WebSocket commands. The client polls on Monitor and Optimize while visible. Settings refreshes on request. The client clears polling and expiry timers on disconnect.

## Verification

```powershell
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

Node 20.18.1 passed four tests for the light palette, selected contrast pairs, translation coverage and bundle size. In the split-meter and Recorder increment, the initial local assets total 16,566 bytes when gzipped individually.

Edge Chromium passed a desktop and 320 px mobile fixture using a temporary profile, localhost assets and synthetic WebSocket responses. The fixture checks access messaging, preview and apply for signed and split sensor mappings, Polish formatting, measured directions and derived net power, on-demand Recorder coverage, revision-based invalidation, Recorder unavailability, audit display, theme changes and stop priority during a delayed evaluation. The native integration test is separate.
