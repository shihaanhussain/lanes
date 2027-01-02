# Lanes Ad Filter

This optional, standalone add-on for Chrome and Edge starts with filtering off. Use Chromium 145 or later for top-level site exceptions. Browser management policy can prevent local extensions.

## Try a local build

1. Unzip the QA package into its own folder. For development you can use this source folder directly.
2. Open the browser's Extensions page, enable Developer mode and choose **Load unpacked**. Select the folder containing this manifest.
3. Open a website, open **Lanes Ad Filter** from Extensions, then switch **Off** to **On**. Refresh the page. Reopen the popup to see the browser's latest tab counts.
4. If a page breaks, choose **Allow ads here** and refresh. This applies to the displayed hostname and all its subdomains. Remove an exception from **Dashboard**. Up to 100 exceptions are supported.
5. Switch filtering off to remove all active rules and keep saved choices. Remove the extension from the browser to clear its local data.

Choose **A Toolbar popup** for a compact summary, **B Site panel** for request counts by network group (default), or **C Dashboard** to see and remove exceptions. All three are toolbar popups. The selection is local to this browser profile.

## Scope and privacy

Three browser rules cover 21 hand-selected domains and their subdomains. Open **What gets filtered?** for the complete list. Only third-party scripts, images, frames, media, fetch/XHR requests, pings and embedded objects qualify. Stylesheets, fonts and direct visits stay available. After updating from 1.0.0, reopen the popup once to narrow previously enabled rules. This small list misses many ads, including ads delivered with the site's content. It can also block non-ad resources from listed hosts. Empty spaces may remain. Refresh affected tabs after changing the rules. No system DNS, proxy or VPN settings change.

The add-on asks for two permissions.

- **activeTab** lets the toolbar action identify the current site and request this tab's match counts. Restricted pages may have no eligible site. Counts are snapshots, may include earlier pages and may be unavailable.
- **declarativeNetRequest** lets the browser apply the local block rules when enabled. The browser can keep filtering while the popup is closed.

There are no page scripts, background workers, remote lists, analytics, browsing logs or automatic network calls. Only the chosen layout, explicit site exceptions and enabled rules are retained in this profile. The desktop app is independent.

## Local verification

From this directory run these checks on Windows with Node 24+ and recent browser builds supporting the DevTools Extensions domain.

    python -B tests/build_test.py
    node tests/browser.mjs
    node tests/browser.mjs --chrome
    python build.py path/to/new-output.zip

Each browser check creates a disposable headless profile. The test maps hostnames to loopback, checks script load results and confirms which requests actually reached the local server. It checks permissions, all layouts, count groups, similar domain names, site exceptions, disabling and re-enabling. The offline shop fixture also checks all 21 listed domains, third-party frames, first-party images and scripts, CSS and fonts from listed hosts, and a checkout form using local test data. Both browsers exercise rule recovery, every listed resource type and direct navigation. Edge also exercises extension reload and browser restart with filtering on and off. Chrome tests reopening the popup within the same browser session. Chrome restart and extension reload need a persistent installation because its temporary test extension disappears. These tests do not measure coverage on live sites. The build refuses to overwrite an existing ZIP.

## Recovery

An exception covers the named domain and its subdomains. When more than one rule applies, the panel shows the broadest matching exception. Use Dashboard to inspect each saved entry. If the stored list is unreadable while filtering is off, filtering stays off. You can explicitly discard the damaged list to start again. Closing the panel leaves it untouched.

If the popup reports **Rules incomplete**, the browser has only part of the expected rule set or different networks have different exceptions. Check Dashboard, then switch filtering off to keep the combined list of saved and active exceptions. Review the list before turning filtering on. If more than 100 sites were recovered, remove entries in Dashboard until 100 or fewer remain. Enabling filtering restores the standard rules.

If Lanes cannot read or save the exceptions safely, disable the extension in your browser's Extensions page. Free storage or restore access before trying again. Uninstalling the add-on removes its settings. Request totals clear after changes. Reopen the popup to get a fresh count.
