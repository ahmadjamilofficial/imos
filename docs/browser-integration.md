# Existing browser session integration

IMOS can use a Chromium browser session that the user explicitly exposes through a local Chrome DevTools Protocol (CDP) endpoint. This is opt-in; IMOS does not inspect arbitrary browser profiles or bypass browser authentication.

## Requirements

- Chromium-based browser.
- The browser was launched with remote debugging enabled on a local loopback port.
- The debugging endpoint is reachable from the same machine, normally `http://127.0.0.1:9222`.

CDP grants broad control over every tab and authenticated page in that browser context. Only enable it on a trusted local machine. Do not expose the debugging port to a LAN, public network, or untrusted process.

## Attach

```powershell
imos browser attach --cdp-url http://127.0.0.1:9222
imos browser tabs
```

The current adapter accepts only loopback CDP URLs. Remote hostnames and IP addresses are rejected. Existing browser sessions are attached through Playwright's Chromium CDP connection; IMOS reuses the first available context and its open pages. Tab metadata reports which page IMOS currently selected; it does not guarantee detection of the browser window's operating-system-level foreground tab. It does not export the attached browser's cookies to IMOS storage, and disconnecting IMOS does not close the user's browser or context.

## Available browser actions

The agent can list tabs, switch tabs, open a new tab, navigate, inspect page text and links, fill forms, take screenshots, download files, and use supported page interactions. Closing an existing tab requires explicit approval.

```text
imos browser attach
imos browser tabs
imos browser detach
```

## Limitations

- This is Chromium CDP support, not a universal adapter for every Chrome/Edge/Firefox profile.
- The browser must already expose the local debugging endpoint. IMOS does not silently relaunch the user's normal browser with debugging flags.
- Only the first browser context is selected; context selection and browser-wide active-tab detection need further work.
- Browser authentication challenges, CAPTCHAs, and access controls are not bypassed.
- The user remains responsible for approving purchases, external communications, account registration, publication, and other consequential actions.
