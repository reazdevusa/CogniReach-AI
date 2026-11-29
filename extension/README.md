# CogniReach Lead Capture (Chrome extension)

One-click LinkedIn → pipeline capture. Viewing a profile? Click the extension,
pick a campaign, done — the lead lands in CogniReach and queues for enrichment.

## Install (unpacked)

1. `chrome://extensions` → enable **Developer mode** (top right)
2. **Load unpacked** → select this `extension/` folder
3. Pin "CogniReach Lead Capture" to the toolbar

## Configure

1. In CogniReach: **Settings → Public API keys → Mint key** (needs
   `leads:write` + `campaigns:read` scopes)
2. Click the extension → **Connection settings**:
   - API base URL: `http://localhost:8010` (or your deployment)
   - API key: `crk_…`
3. Save — campaigns load into the dropdown automatically

## Use

Open any LinkedIn profile (`/in/…`) or company page → click the extension →
the scraped card previews → pick the campaign → **Capture lead**.

Dedup (90-day window) and suppression apply server-side; a duplicate returns
`queued: false` and is shown in the popup.

## Notes

- LinkedIn's DOM shifts; scraping is best-effort across multiple selectors.
  Name/URL always capture; title/company fall back gracefully.
- Nothing is stored in the page context — keys live in `chrome.storage.sync`.
