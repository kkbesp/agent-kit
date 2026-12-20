---
name: ui-qa
description: Acceptance of a web UI in a real browser at desktop and mobile width — every page state and every dropdown, select, popover, tooltip, modal, drawer, tab and menu opened, screenshots actually looked at, plus a scripted layout audit. Use before saying any UI, admin panel, landing, mini app or PWA change is done, and when the owner reports visual bugs. Triggers - проверь интерфейс, вёрстка, кабинет, дропдаун, модалка, выглядит плохо.
---

# UI QA in a real browser

Build, HTTP 200 and passing tests say nothing about how the screen looks. The owner checks every dropdown and popup personally; find the defects first. This skill is the procedure; drive the browser with whatever is available: Playwright MCP, Chrome DevTools MCP, Cra (`cra`), a Playwright script (`npx playwright`), or another browser skill the owner installed. Examples use the Playwright `page` API.

## Setup

- Start the app from the project's scripts (skill `terminal-ops` for background processes). Take the URL and test account from the project docs; never invent fixtures.
- One browser session for the whole check, closed at the end. Leave the owner's own tabs and logged-in profile alone unless asked.
- Save evidence to the ignored artifacts dir (`.artifacts/qa/<feature>/`) by absolute path, and open every screenshot as an image: a screenshot you did not look at is not a check.

## Per screen, at 1440×900 and 390×844

Resize with `page.setViewportSize({ width: 390, height: 844 })` or the tool's emulate command.

1. **Load and audit.** Navigate, wait for a real readiness condition (`waitForFunction` on content, not a timeout), run the bundled audit, take a full-page screenshot:
   ```js
   const fs = await import("node:fs/promises");
   const audit = await fs.readFile("<this skill dir>/scripts/layout-audit.js", "utf8");
   const report = await page.evaluate(audit);   // byType, issues, popupTriggers, openOverlays
   await page.screenshot({ path: "/abs/.artifacts/qa/x/list-desktop.png", fullPage: true });
   ```
   It flags horizontal page scroll, elements outside the viewport, truncated or spilling text, broken images, overlapping controls, small tap targets and unnamed controls. Fix visual defects first; list unnamed controls as accessibility debt.
2. **Open every overlay** — each entry of `popupTriggers` and every button that opens something (selects, date pickers, menus, popovers, tooltips via `hover`, modals, drawers, tabs, accordions, row actions). One script per trigger: click or hover → `waitForFunction` for the overlay → audit → screenshot → close with `Escape` or its button → confirm closed. Check that the overlay sits inside the viewport, is not clipped by a parent, aligns to its trigger, shows options without truncation, scrolls inside long lists, shows the selected state, and returns focus to the trigger.
3. **States:** empty data, loading, error (stop the API or use the app's error path), long text and numbers, many rows, disabled and read-only controls, validation message on every field.
4. **Interaction:** submit each form with valid and invalid data, keyboard-only pass (`Tab`, `Enter`, `Escape`), hover and focus styles, sticky headers on scroll.
5. **Console and network:** collect them during the actions (`page.on("console")`, `page.on("response")`, or the MCP's tools). An uncaught error, a 4xx/5xx on an app request or a failed asset is a defect.
6. **Design system:** compare spacing, radius, colors, type scale and component choice with the project's tokens and component library. A hand-styled clone of a library component is a defect.

## Automation gotchas

- Strict locators need exactly one match: for "some element exists" use `waitForFunction(() => !!document.querySelector(sel))`; to pick one of many use `nth(N)` or a snapshot ref.
- Snapshot refs die when the page changes; re-snapshot before acting on new content.
- A popup that opens a new tab: arm `page.waitForEvent("popup")` before the click.
- Do the whole step (action → wait → audit → screenshot) in one script call; a call per click is what made earlier sessions slow.

## Report

A table per screen: state or overlay → viewport → defect → screenshot path → fixed? Fix what is in scope, repeat the same steps for fixed items, then report. Anything not checked (no test data, external service) is named explicitly.
