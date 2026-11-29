/* CogniReach Lead Capture — popup controller.
   Reads the active tab (LinkedIn profile or company page), scrapes the
   visible identity via injected DOM scraping, then POSTs to the tenant's
   public API. */

const $ = (id) => document.getElementById(id);
const status = (msg, cls = "info") => { const el = $("status"); el.textContent = msg; el.className = cls; };

let profile = null;

async function loadSettings() {
  const s = await chrome.storage.sync.get(["cr_api", "cr_key"]);
  $("api").value = s.cr_api || "http://localhost:8010";
  $("key").value = s.crk_key || s.cr_key || "";
}
$("save").addEventListener("click", async () => {
  await chrome.storage.sync.set({ cr_api: $("api").value.trim(), cr_key: $("key").value.trim() });
  status("Settings saved.", "ok");
  loadCampaigns();
});

function apiBase() { return ($("api").value || "http://localhost:8010").replace(/\/+$/, ""); }
function apiKey() { return $("key").value.trim(); }

async function loadCampaigns() {
  if (!apiKey()) { $("campaign").innerHTML = "<option value=''>Set API key below</option>"; return; }
  try {
    const r = await fetch(`${apiBase()}/api/public/v1/campaigns`, { headers: { "X-API-Key": apiKey() } });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const campaigns = await r.json();
    $("campaign").innerHTML = campaigns.length
      ? campaigns.map((c) => `<option value="${c.id}">${c.name}</option>`).join("")
      : "<option value=''>No campaigns — create one first</option>";
    $("capture").disabled = !campaigns.length;
  } catch (e) {
    $("campaign").innerHTML = "<option value=''>API unreachable</option>";
    status(`Can't reach API: ${e.message}`, "err");
  }
}

/* Injected into the active tab — best-effort LinkedIn profile scraping.
   LinkedIn's DOM shifts often; every selector has a graceful fallback. */
function scrapePage() {
  const txt = (sel) => document.querySelector(sel)?.textContent?.trim() || null;
  const og = (prop) => document.querySelector(`meta[property="${prop}"]`)?.content || null;
  const name = txt("h1.text-heading-xlarge") || txt("h1") || og("og:title")?.split(" | ")[0];
  const title = txt(".text-body-medium.break-words") || null;
  const company =
    txt("button[aria-label*='Current company'] .inline-show-more-text--is-expanded") ||
    txt(".pv-top-card--experience-list .inline-show-more-text") ||
    txt("a[href*='/company/'] .inline-show-more-text") ||
    (() => { const m = title?.match(/at (.+)$/i); return m ? m[1] : null; })();
  const parts = (name || "").split(/\s+/);
  return {
    url: location.href,
    first_name: parts.slice(0, -1).join(" ") || name,
    last_name: parts.length > 1 ? parts.at(-1) : null,
    title, company_name: company, source_url: location.href,
  };
}

async function capture() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: scrapePage });
    profile = result;
    const linkedin = /linkedin\.com\/(in|company)\//.test(tab.url) ? tab.url : null;
    profile.linkedin_url = linkedin;
    $("p-name").textContent = `${profile.first_name ?? ""} ${profile.last_name ?? ""}`.trim() || "Unknown";
    $("p-title").textContent = profile.title || "";
    $("p-company").textContent = profile.company_name || "";
    $("profile").hidden = false;
    status("Profile captured — pick a campaign and send.", "info");
  } catch {
    status("Couldn't read this tab — open a LinkedIn profile first.", "err");
  }
}

$("capture").addEventListener("click", async () => {
  const campaignId = $("campaign").value;
  if (!profile) return status("Capture a profile first.", "err");
  if (!campaignId) return status("Pick a campaign.", "err");
  status("Sending…");
  try {
    const r = await fetch(`${apiBase()}/api/public/v1/leads?campaign_id=${campaignId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-API-Key": apiKey() },
      body: JSON.stringify({
        first_name: profile.first_name, last_name: profile.last_name,
        title: profile.title, company_name: profile.company_name,
        linkedin_url: profile.linkedin_url,
        corporate_email: null, company_domain: null,
        country: null, timezone: null,
      }),
    });
    const data = await r.json().catch(() => ({}));
    if (r.status === 202) {
      status(data.queued ? "Lead queued — enrichment started." : `Skipped: ${data.reason}`, "ok");
    } else {
      status(`Rejected (${r.status}): ${data.detail || JSON.stringify(data)}`, "err");
    }
  } catch (e) {
    status(`Send failed: ${e.message}`, "err");
  }
});

// auto-capture on open so the preview card is ready
document.addEventListener("DOMContentLoaded", async () => {
  await loadSettings();
  await loadCampaigns();
  await capture();
});
