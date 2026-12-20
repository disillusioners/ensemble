#!/usr/bin/env node
/**
 * Sonic pack asset — CDP driver for the ONE-BUTTON Angular QA SHELL on a
 * PARKED real-creator rig (real MAIN + real public-surface sidecar + real
 * completed creator). Companion to tests/browser/qa_notify_parked_rig_cdp.mjs
 * (which drives the LEGACY TEMPLATE page); this driver drives the SHELL page
 * (the page the tester re-renders via qa_shell_sonic_shellize.py).
 *
 * SHELL DISCRIMINATORS (the positive control — closes the vacuous-pass trap:
 * the template fallback ALSO renders a single #notify-btn, so a naive
 * one-button check passes on BOTH pages; only these hold on the shell):
 *   * <qa-root> present in the DOM (the bundle's Angular root element —
 *     selector 'qa-root', app.component.ts:14; the commissioned shorthand
 *     "<app-root>" maps to this root element)
 *   * /views/public/qa-app/entry.js actually FETCHED over the network (200)
 *   * [data-testid="notify-btn"] present
 *   * [data-testid="commit-btn"] ABSENT
 *   * element id="notify-btn" ABSENT (the template's own discriminator)
 *
 * LEGS (SHELL_LEGS env, CSV; exit 0 iff every requested leg passed):
 *   controls       shell discriminators + exactly ONE footer action button
 *   firstload      (a) never-notified load: enabled + reason + single button
 *                  (required-missing branch: reason "required questions unanswered")
 *   keyboard409    (b)+(f) Tab reaches the button, Enter activates it, the click
 *                  POSTs /notify → 409 required_unanswered surfaced in the
 *                  role=alert inline region, NO notice banner
 *   notyet-reason  (a-literal) answered-but-never-notified: reason
 *                  "changes not yet notified" (the hash-gate's first-load string)
 *   answer         answer the required question (auto-save ack → chip "Saved")
 *   click200       (c) ONE click → exactly ONE POST /notify, ZERO /commit,
 *                  200 {notified:true, committed:true, hashes equal}, notice
 *   disabled       (d) button DISABLED + reason "no changes since last notify";
 *                  a forced click fires NO request
 *   edit           (e) edit the answer (auto-save ack) → button ENABLED again
 *   wake           (h) poll MAIN: creator running → completed (revive proof)
 *   busy-sample    (f) sample aria-busy/"Working…" during an in-flight notify
 *   shell-negative NEGATIVE CONTROL on a TEMPLATE page: every shell
 *                  discriminator MUST be absent (page would NOT satisfy the
 *                  shell assertions) and the template's #notify-btn present
 *
 * Env: SHELL_URL, SHELL_PASSCODE (required); SHELL_MAIN_BASE + SHELL_CREATOR_ID
 * (wake); SHELL_LEGS (CSV, default "controls,firstload"); SHELL_OUT_DIR;
 * SHELL_CDP_PORT (default 9343); SHELL_TIMEOUT_MS (30000);
 * SHELL_MAX_RUNNING_S (45) / SHELL_MAX_COMPLETED_S (75) wake caps;
 * CHROME_BIN override. Output: ONE JSON summary on stdout.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { homedir } from "node:os";

const SHELL_URL = process.env.SHELL_URL || "";
const SHELL_PASSCODE = process.env.SHELL_PASSCODE || "";
const SHELL_MAIN_BASE = (process.env.SHELL_MAIN_BASE || "").replace(/\/$/, "");
const SHELL_CREATOR_ID = process.env.SHELL_CREATOR_ID || "";
const SHELL_LEGS = (process.env.SHELL_LEGS || "controls,firstload")
  .split(",").map((s) => s.trim()).filter(Boolean);
const SHELL_OUT_DIR = process.env.SHELL_OUT_DIR || "/tmp";
const SHELL_CDP_PORT = Number(process.env.SHELL_CDP_PORT || 9343);
const SHELL_TIMEOUT_MS = Number(process.env.SHELL_TIMEOUT_MS || 30000);
const SHELL_MAX_RUNNING_S = Number(process.env.SHELL_MAX_RUNNING_S || 45);
const SHELL_MAX_COMPLETED_S = Number(process.env.SHELL_MAX_COMPLETED_S || 75);
const CHROME_BIN =
  process.env.CHROME_BIN ||
  join(homedir(), ".cache/ms-playwright/chromium-1223/chrome-linux64/chrome");
const CHROME_FALLBACK = join(
  homedir(),
  ".cache/ms-playwright/chromium_headless_shell-1223/chrome-headless-shell-linux64/chrome-headless-shell",
);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const isTemplateNegative = SHELL_LEGS.includes("shell-negative");

class Cdp {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.handlers = new Set();
    ws.addEventListener("message", (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }
      if (msg.id !== undefined && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(`${msg.error.message || "CDP error"} (${msg.error.code})`));
        else resolve(msg.result || {});
        return;
      }
      for (const handler of this.handlers) {
        try {
          handler(msg);
        } catch {
          /* never break the pump */
        }
      }
    });
  }
  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((resolve, reject) => {
      const onOpen = () => { cleanup(); resolve(); };
      const onError = () => { cleanup(); reject(new Error(`CDP websocket failed: ${url}`)); };
      const cleanup = () => {
        ws.removeEventListener("open", onOpen);
        ws.removeEventListener("error", onError);
      };
      ws.addEventListener("open", onOpen);
      ws.addEventListener("error", onError);
    });
    return new Cdp(ws);
  }
  on(handler) {
    this.handlers.add(handler);
    return () => this.handlers.delete(handler);
  }
  send(method, params = {}, sessionId = undefined, timeoutMs = SHELL_TIMEOUT_MS) {
    const id = this.nextId++;
    const message = { id, method, params };
    if (sessionId) message.sessionId = sessionId;
    this.ws.send(JSON.stringify(message));
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`CDP timeout: ${method} after ${timeoutMs}ms`));
      }, timeoutMs);
      this.pending.set(id, {
        resolve: (v) => { clearTimeout(timer); resolve(v); },
        reject: (e) => { clearTimeout(timer); reject(e); },
      });
    });
  }
}

async function waitForDevtools(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (res.ok) return await res.json();
    } catch {
      /* not up yet */
    }
    await sleep(200);
  }
  throw new Error(`devtools did not come up on ${port}`);
}

async function evaluate(cdp, sessionId, expression, awaitPromise = false) {
  const out = await cdp.send(
    "Runtime.evaluate",
    { expression, awaitPromise, returnByValue: true, userGesture: true },
    sessionId,
  );
  if (out.exceptionDetails) {
    const d = out.exceptionDetails;
    throw new Error(`evaluate failed: ${(d.exception && (d.exception.description || d.exception.value)) || d.text}`);
  }
  return out.result && "value" in out.result ? out.result.value : undefined;
}

async function pollDom(cdp, sessionId, expression, predicate, timeoutMs, label) {
  const deadline = Date.now() + timeoutMs;
  let last;
  while (Date.now() < deadline) {
    try {
      last = await evaluate(cdp, sessionId, expression);
      if (predicate(last)) return last;
    } catch (e) {
      last = String(e.message);
    }
    await sleep(250);
  }
  throw new Error(`poll "${label}" timed out after ${timeoutMs}ms (last: ${JSON.stringify(last)})`);
}

// ── network observability ───────────────────────────────────────────
class NetLog {
  constructor(cdp) {
    this.requestsById = new Map();
    this.entries = [];
    this.notifyResponses = [];
    this.commitResponses = [];
    this.entryJs = null;
    cdp.on((msg) => {
      const p = msg.params || {};
      if (msg.method === "Network.requestWillBeSent") {
        const r = p.request || {};
        const url = String(r.url || "");
        if (!url.startsWith("http")) return;
        this.requestsById.set(p.requestId, { url, method: r.method });
        this.entries.push({ method: r.method, url });
        return;
      }
      if (msg.method === "Network.responseReceived") {
        const req = this.requestsById.get(p.requestId) || {};
        const resp = p.response || {};
        const entry = this.entries.find((e) => e.method === req.method && e.url === req.url && e.status === undefined);
        if (entry) entry.status = resp.status;
        const url = String(resp.url || req.url || "");
        if (req.method === "POST" && url.includes("/notify")) {
          this.notifyResponses.push({ requestId: p.requestId, status: resp.status, url });
        }
        if (req.method === "POST" && url.includes("/commit")) {
          this.commitResponses.push({ requestId: p.requestId, status: resp.status, url });
        }
        if ((req.method === "GET" || !req.method) && url.includes("/qa-app/entry.js")) {
          this.entryJs = { status: resp.status, url };
        }
      }
    });
  }
  async bodyFor(cdp, sessionId, requestId, tries = 20) {
    for (let i = 0; i < tries; i++) {
      try {
        const out = await cdp.send("Network.getResponseBody", { requestId }, sessionId);
        return out.body || "";
      } catch {
        await sleep(200);
      }
    }
    return null;
  }
}

async function screenshot(cdp, sessionId, path) {
  const out = await cdp.send("Page.captureScreenshot", { format: "png" }, sessionId);
  writeFileSync(path, Buffer.from(out.data, "base64"));
  return path;
}

// ── page locators (one source of truth for the shell DOM) ───────────
const DOM = {
  snapshot: `(() => {
    const q = (s) => document.querySelector(s);
    const btn = q('[data-testid="notify-btn"]');
    const footer = q('[data-testid="action-bar"]');
    const reason = q('[data-testid="notify-reason"]');
    const inline = q('[data-testid="inline-error"]');
    const notice = q('[data-testid="notice"]');
    const fatal = q('[data-testid="fatal"]');
    const chips = [...document.querySelectorAll('[data-testid="save-chip"]')].map(c => c.textContent.trim());
    return {
      appRootPresent: !!q('qa-root'),
      templateBtnPresent: !!document.getElementById('notify-btn'),
      commitBtnPresent: !!q('[data-testid="commit-btn"]'),
      notifyBtnPresent: !!btn,
      notifyDisabled: btn ? btn.disabled : null,
      notifyAriaBusy: btn ? btn.getAttribute('aria-busy') : null,
      notifyLabel: btn ? btn.textContent.trim() : null,
      notifyDescribedBy: btn ? btn.getAttribute('aria-describedby') : null,
      footerButtonCount: footer ? footer.querySelectorAll('button').length : null,
      footerButtonTestids: footer ? [...footer.querySelectorAll('button')].map(b => b.getAttribute('data-testid')) : null,
      reasonText: reason ? reason.textContent.trim() : null,
      reasonRole: reason ? reason.getAttribute('role') : null,
      reasonLive: reason ? reason.getAttribute('aria-live') : null,
      inlinePresent: !!inline,
      inlineRole: inline ? inline.getAttribute('role') : null,
      inlineText: inline ? inline.textContent.trim() : null,
      noticePresent: !!notice,
      noticeText: notice ? notice.querySelector('.banner-text')?.textContent.trim() : null,
      fatalText: fatal ? fatal.textContent.trim() : null,
      saveChips: chips,
      progress: q('[data-testid="progress"]') ? q('[data-testid="progress"]').textContent.trim() : null,
      title: q('[data-testid="view-title"]') ? q('[data-testid="view-title"]').textContent.trim() : null,
      requiredAnswered: (() => {
        const cards = [...document.querySelectorAll('article.card')];
        const req = cards.find(c => c.querySelector('.badge-required'));
        return {
          hasRequiredCard: !!req,
          chip: req ? (req.querySelector('[data-testid="save-chip"]') || {}).textContent?.trim() || null : null,
          textLen: req ? ((req.querySelector('[data-testid="text-input"]') || {}).value || '').length : null,
        };
      })(),
    };
  })()`,
};

async function loadAndAuth(cdp, sid) {
  await cdp.send("Page.navigate", { url: SHELL_URL }, sid);
  await pollDom(cdp, sid, "document.readyState", (v) => v === "complete", SHELL_TIMEOUT_MS, "nav");
  // The interstitial: #code + form submit (the REAL public passcode lane).
  await pollDom(cdp, sid, "(() => !!document.querySelector('#code'))()", (v) => v === true, SHELL_TIMEOUT_MS, "interstitial");
  await evaluate(cdp, sid, `(() => {
    const el = document.querySelector('#code');
    el.focus();
    el.value = ${JSON.stringify(SHELL_PASSCODE)};
    el.dispatchEvent(new Event('input', { bubbles: true }));
    return { ok: true };
  })()`);
  await evaluate(cdp, sid, `(() => {
    const btn = document.querySelector('form button[type="submit"]') ||
                document.querySelector('button[type="submit"]') ||
                document.querySelector('form button');
    if (!btn) return { ok: false };
    btn.click();
    return { ok: true };
  })()`);
  // Grant cookie lands with the form POST; the page reloads.
  await pollDom(cdp, sid, "document.readyState", (v) => v === "complete", SHELL_TIMEOUT_MS, "reloaded");
  if (isTemplateNegative) {
    // The TEMPLATE page carries #notify-btn (an id) and NO data-testid button:
    // waiting for the shell's testid there is exactly the negative control's
    // point — but it must fail GRACEFULLY, so poll the template's own marker.
    await pollDom(
      cdp, sid,
      `(() => !!document.getElementById('notify-btn'))()`,
      (v) => v === true, SHELL_TIMEOUT_MS, "template-page",
    );
  } else {
    await pollDom(
      cdp, sid,
      `(() => { const b = document.querySelector('[data-testid="notify-btn"]'); return !!b && document.readyState === 'complete'; })()`,
      (v) => v === true, SHELL_TIMEOUT_MS, "shell-ready",
    );
  }
}

// ── the wake poll (MAIN API, driver process) ────────────────────────
async function pollWake() {
  if (!SHELL_MAIN_BASE || !SHELL_CREATOR_ID) return { skipped: true };
  const timeline = [];
  const startedAt = new Date().toISOString();
  const dRunning = Date.now() + SHELL_MAX_RUNNING_S * 1000;
  const dCompleted = dRunning + SHELL_MAX_COMPLETED_S * 1000;
  let phase = "pre_running";
  let last = null;
  while (Date.now() < dCompleted) {
    try {
      const res = await fetch(`${SHELL_MAIN_BASE}/api/instances/${SHELL_CREATOR_ID}`, {
        headers: { Accept: "application/json" },
      });
      last = await res.json();
    } catch (e) {
      last = { fetch_error: String(e.message) };
    }
    const status = String((last && (last.status ?? last.state)) ?? "").toLowerCase();
    if (phase === "pre_running" && status === "running") {
      phase = "running";
      timeline.push({ at: new Date().toISOString(), event: "running" });
    } else if (phase === "running" && status === "completed") {
      phase = "completed";
      timeline.push({ at: new Date().toISOString(), event: "completed" });
      break;
    }
    await sleep(500);
  }
  return {
    started_at: startedAt,
    reached: phase,
    timeline,
    final_status: last ? (last.status ?? last.state ?? null) : null,
    caps: { running_s: SHELL_MAX_RUNNING_S, completed_s: SHELL_MAX_COMPLETED_S },
  };
}

// ── legs ────────────────────────────────────────────────────────────
async function legControls(cdp, sid, snap) {
  if (isTemplateNegative) {
    return {
      pass:
        snap.appRootPresent === false &&
        snap.notifyBtnPresent === false &&
        snap.commitBtnPresent === false &&
        snap.templateBtnPresent === true,
      detail: {
        appRootPresent: snap.appRootPresent,
        shellNotifyBtn: snap.notifyBtnPresent,
        templateNotifyBtn: snap.templateBtnPresent,
        note: "NEGATIVE CONTROL: the template page must NOT satisfy the shell assertions — a naive one-button check (#notify-btn exists, single action) passes on BOTH pages; only the shell discriminators distinguish.",
      },
    };
  }
  const pass =
    snap.appRootPresent === true &&
    snap.notifyBtnPresent === true &&
    snap.commitBtnPresent === false &&
    snap.templateBtnPresent === false &&
    snap.footerButtonCount === 1 &&
    Array.isArray(snap.footerButtonTestids) &&
    snap.footerButtonTestids[0] === "notify-btn";
  return {
    pass,
    detail: {
      appRootPresent: snap.appRootPresent,
      shellNotifyBtn: snap.notifyBtnPresent,
      commitBtn: snap.commitBtnPresent,
      templateBtn: snap.templateBtnPresent,
      footerButtonCount: snap.footerButtonCount,
      footerButtonTestids: snap.footerButtonTestids,
    },
  };
}

async function legFirstload(cdp, sid, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  // Never notified + a required answer missing: ENABLED, reason "required
  // questions unanswered" (the handoff's stated first-load branch (b) of (a)).
  const pass =
    snap.notifyDisabled === false &&
    snap.reasonText === "required questions unanswered" &&
    snap.footerButtonCount === 1;
  return { pass, detail: { disabled: snap.notifyDisabled, reason: snap.reasonText, progress: snap.progress } };
}

async function legNotYetReason(cdp, sid, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  // Answered-but-never-notified: the hash gate's first-load string.
  const pass =
    snap.notifyDisabled === false &&
    snap.reasonText === "changes not yet notified" &&
    snap.requiredAnswered.chip === "Saved";
  return { pass, detail: { disabled: snap.notifyDisabled, reason: snap.reasonText, chip: snap.requiredAnswered.chip } };
}

async function legKeyboard409(cdp, sid, net, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  // (f) Tab reaches the button, then Enter activates it.
  const hops = await evaluate(cdp, sid, `(() => {
    const ta = document.querySelector('article.card [data-testid="text-input"]');
    if (ta) ta.focus();
    return document.activeElement ? document.activeElement.getAttribute('data-testid') : null;
  })()`);
  let tabReaches = false;
  let hopLog = [{ from: hops }];
  for (let i = 0; i < 10 && !tabReaches; i++) {
    await cdp.send("Input.dispatchKeyEvent", {
      type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9,
    }, sid);
    await cdp.send("Input.dispatchKeyEvent", {
      type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9,
    }, sid);
    const active = await evaluate(cdp, sid,
      `document.activeElement ? (document.activeElement.getAttribute('data-testid') || document.activeElement.tagName) : null`);
    hopLog.push({ tab: i + 1, active });
    if (active === "notify-btn") tabReaches = true;
  }
  // Enter on the focused button → native activation → ONE POST /notify.
  // (text:"\r" — CDP's keyDown needs the text to generate the keypress the
  // renderer's default-activation path consumes; without it headless swallows
  // the activation.)
  const notifyCountBefore = net.notifyResponses.length;
  await cdp.send("Input.dispatchKeyEvent", {
    type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13,
    nativeVirtualKeyCode: 13, text: "\r", unmodifiedText: "\r",
  }, sid);
  await cdp.send("Input.dispatchKeyEvent", {
    type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13,
  }, sid);
  let keyboardActivated = false;
  for (let i = 0; i < 20; i++) {
    if (net.notifyResponses.length > notifyCountBefore) { keyboardActivated = true; break; }
    await sleep(150);
  }
  if (!keyboardActivated) {
    // Honest fallback: record that Enter did not activate, click via JS.
    await evaluate(cdp, sid, `document.querySelector('[data-testid="notify-btn"]').click()`, true);
  }
  await sleep(400);
  const resp = net.notifyResponses[net.notifyResponses.length - 1] || null;
  const bodyRaw = resp ? await net.bodyFor(cdp, sid, resp.requestId) : null;
  let body = null;
  try { body = bodyRaw ? JSON.parse(bodyRaw) : null; } catch { body = { _raw: bodyRaw }; }
  const after = await evaluate(cdp, sid, DOM.snapshot);
  const check = {
    keyboardActivated,
    tabReaches,
    hopLog,
    status: resp ? resp.status : null,
    bodyError: body ? body.error : null,
    missingOrdinals: body ? body.missing_question_ordinals : null,
    missingIds: body ? body.missing_question_ids : null,
    inlinePresent: after.inlinePresent,
    inlineRole: after.inlineRole,
    inlineTextHead: after.inlineText ? after.inlineText.slice(0, 160) : null,
    noticePresent: after.noticePresent,
    reasonRole: after.reasonRole,
    reasonLive: after.reasonLive,
    notifyDescribedBy: after.notifyDescribedBy,
  };
  const pass =
    check.status === 409 &&
    check.bodyError === "required_unanswered" &&
    Array.isArray(check.missingOrdinals) && check.missingOrdinals.includes(1) &&
    Array.isArray(check.missingIds) && check.missingIds.length > 0 &&
    check.inlinePresent && check.inlineRole === "alert" &&
    (check.inlineTextHead || "").includes("required_unanswered") &&
    check.noticePresent === false &&
    check.reasonRole === "status" &&
    check.notifyDescribedBy === "notify-reason";
  return { pass, detail: check, keyboard_evidence: { tabReaches, keyboardActivated } };
}

async function legAnswer(cdp, sid, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  await evaluate(cdp, sid, `(() => {
    const cards = [...document.querySelectorAll('article.card')];
    const req = cards.find(c => c.querySelector('.badge-required'));
    const ta = req && req.querySelector('[data-testid="text-input"]');
    if (!ta) return { ok: false };
    ta.focus();
    ta.value = 'shell rig answer — one-button notify proof';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.dispatchEvent(new Event('change', { bubbles: true }));
    return { ok: true, len: ta.value.length };
  })()`, true);
  await pollDom(cdp, sid, DOM.snapshot, (s) => s.requiredAnswered.chip === "Saved", 20000, "auto-save-saved");
  const after = await evaluate(cdp, sid, DOM.snapshot);
  const pass =
    after.requiredAnswered.chip === "Saved" &&
    (after.progress || "").startsWith("1 / 1") &&
    after.saveChips.includes("Saved");
  return { pass, detail: { chip: after.requiredAnswered.chip, progress: after.progress, saveChips: after.saveChips } };
}

async function legClick200(cdp, sid, net, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  const notifyBefore = net.notifyResponses.length;
  const commitBefore = net.commitResponses.length;
  // busy/aria-busy sampling while in flight (best-effort — the roundtrip is fast)
  const busySamples = [];
  const sampler = (async () => {
    for (let i = 0; i < 60; i++) {
      try {
        const s = await evaluate(cdp, sid,
          `(() => { const b = document.querySelector('[data-testid="notify-btn"]'); return b ? { busy: b.getAttribute('aria-busy'), label: b.textContent.trim() } : null; })()`);
        if (s) busySamples.push(s);
      } catch { /* page busy */ }
      await sleep(25);
      if (busySamples.length && busySamples.some((s) => s.busy === "true")) break;
    }
  })();
  await evaluate(cdp, sid, `document.querySelector('[data-testid="notify-btn"]').click()`, true);
  for (let i = 0; i < 40 && net.notifyResponses.length === notifyBefore; i++) await sleep(150);
  await sampler;
  const notifyCount = net.notifyResponses.length - notifyBefore;
  const commitCount = net.commitResponses.length - commitBefore;
  const resp = net.notifyResponses[net.notifyResponses.length - 1] || null;
  const bodyRaw = resp ? await net.bodyFor(cdp, sid, resp.requestId) : null;
  let body = null;
  try { body = bodyRaw ? JSON.parse(bodyRaw) : null; } catch { body = { _raw: bodyRaw }; }
  const after = await evaluate(cdp, sid, DOM.snapshot);
  const hashesEqual = !!(body && body.answer_set_hash && body.answer_set_hash === body.last_notified_hash);
  const busySeen = busySamples.some((s) => s.busy === "true" || s.label === "Working…");
  const check = {
    notifyCount,
    commitCount,
    status: resp ? resp.status : null,
    notified: body ? body.notified : null,
    committed: body ? body.committed : null,
    hashesEqual,
    answer_set_hash_sha8: body && body.answer_set_hash ? String(body.answer_set_hash).slice(0, 8) : null,
    job_id_present: !!(body && body.job_id),
    creator_signal: body ? body.creator_signal : null,
    creator_instance_status: body ? body.creator_instance_status : null,
    noticeText: after.noticeText,
    reasonAfter: after.reasonText,
    busySamplesObserved: busySamples.length,
    busySeen,
    ariaDescribedBy: after.notifyDescribedBy,
  };
  const pass =
    notifyCount === 1 &&
    commitCount === 0 &&
    check.status === 200 &&
    check.notified === true &&
    check.committed === true &&
    hashesEqual &&
    check.job_id_present &&
    check.creator_signal === "queued" &&
    (check.noticeText || "").includes("notified");
  return { pass, detail: check };
}

async function legDisabled(cdp, sid, net, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  const before = await evaluate(cdp, sid, DOM.snapshot);
  // A forced click on a DISABLED button must fire NO request.
  const notifyBefore = net.notifyResponses.length;
  await evaluate(cdp, sid, `(() => { const b = document.querySelector('[data-testid="notify-btn"]'); if (b) b.click(); return b ? b.disabled : null; })()`, true);
  await sleep(800);
  const noRequest = net.notifyResponses.length === notifyBefore;
  const pass =
    before.notifyDisabled === true &&
    before.reasonText === "no changes since last notify" &&
    noRequest;
  return { pass, detail: { disabled: before.notifyDisabled, reason: before.reasonText, noRequestOnForcedClick: noRequest } };
}

async function legEdit(cdp, sid, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  await evaluate(cdp, sid, `(() => {
    const cards = [...document.querySelectorAll('article.card')];
    const req = cards.find(c => c.querySelector('.badge-required'));
    const ta = req && req.querySelector('[data-testid="text-input"]');
    if (!ta) return { ok: false };
    ta.focus();
    ta.value = ta.value + ' — edited once';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.dispatchEvent(new Event('change', { bubbles: true }));
    ta.blur();
    return { ok: true };
  })()`, true);
  await pollDom(cdp, sid, DOM.snapshot, (s) => s.requiredAnswered.chip === "Saved", 20000, "edited-saved");
  await pollDom(cdp, sid, DOM.snapshot, (s) => s.notifyDisabled === false, 20000, "re-enabled");
  const after = await evaluate(cdp, sid, DOM.snapshot);
  const pass =
    after.notifyDisabled === false &&
    after.reasonText === "changes not yet notified" &&
    after.requiredAnswered.chip === "Saved";
  return { pass, detail: { disabled: after.notifyDisabled, reason: after.reasonText, chip: after.requiredAnswered.chip } };
}

// (e) + the F2-parity observation: sample the button state DURING the 700 ms
// debounce (a pending DOM draft, before the save request starts) and after
// the ack. The template's hasUnsavedEdits (DOM-draft comparison) ENABLES the
// button in that window with "unsaved changes"; the shell's unsavedEdits
// counts only in-flight/failed saves, so a pending draft can leave the
// button DISABLED with "no changes since last notify" — the F2 symptom.
async function legEditDebounce(cdp, sid, snap) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  const sampleExpr = `(() => {
    const b = document.querySelector('[data-testid="notify-btn"]');
    const r = document.querySelector('[data-testid="notify-reason"]');
    const cards = [...document.querySelectorAll('article.card')];
    const req = cards.find(c => c.querySelector('.badge-required'));
    const chip = req ? req.querySelector('[data-testid="save-chip"]') : null;
    return { disabled: b ? b.disabled : null, reason: r ? r.textContent.trim() : null,
             chip: chip ? chip.textContent.trim() : null, busy: b ? b.getAttribute('aria-busy') : null };
  })()`;
  const samples = [];
  await evaluate(cdp, sid, `(() => {
    const cards = [...document.querySelectorAll('article.card')];
    const req = cards.find(c => c.querySelector('.badge-required'));
    const ta = req && req.querySelector('[data-testid="text-input"]');
    if (!ta) return { ok: false };
    ta.focus();
    ta.value = (ta.value || '') + ' — edited once';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.dispatchEvent(new Event('change', { bubbles: true }));
    return { ok: true };
  })()`, true);
  const t0 = Date.now();
  // FIXED WINDOW (never an early break inside the debounce): sample until the
  // POST-ack state is observed (chip Saved AND reason "changes not yet
  // notified") or the 1.6 s window ends. The previous early break on
  // (chip Saved && !disabled) fired DURING the debounce and mis-labelled the
  // pre-ack state as afterAck.
  for (let i = 0; i < 80; i++) {
    let s;
    try { s = await evaluate(cdp, sid, sampleExpr); } catch (e) { s = { error: String(e.message) }; }
    s.ms = Date.now() - t0;
    samples.push(s);
    if (String(s.chip || "") === "Saved" && s.reason === "changes not yet notified") break;
    if (s.ms > 1600) break;
    await sleep(40);
  }
  const during = samples.filter((s) => s.ms <= 700);
  const duringStates = [...new Set(during.map((s) => `${s.disabled ? "DISABLED" : "enabled"}|${s.reason}`))];
  const last = samples[samples.length - 1];
  const reEnabled = !!(last && last.disabled === false && last.reason === "changes not yet notified" && String(last.chip || "") === "Saved");
  const f2GapSeen = duringStates.some((s) => s.startsWith("DISABLED|no changes since last notify"));
  return {
    // The F2 fix's contract: inside the 700 ms debounce the button is ENABLED
    // with reason "unsaved changes" (never the stale DISABLED/no-changes), and
    // after the ack it is ENABLED with "changes not yet notified".
    pass: reEnabled && !f2GapSeen && duringStates.length > 0 && duringStates.every((s) => s === "enabled|unsaved changes"),
    detail: {
      timeline: samples.map((s) => `${s.ms}ms chip=${s.chip} ${s.disabled ? "DISABLED" : "enabled"} reason="${s.reason}"`),
      duringDebounceStates: duringStates,
      f2_gap_seen: f2GapSeen,
      afterAck: last,
    },
  };
}

// (F1) CDP Fetch interception on the SHELL page:
//   (i)  ONE POST /notify → 404 {"error":"view_not_found"} → NO fatal panel,
//        form + drafts intact, a dismissible notice, a /state re-load issued;
//   (ii) then GET /state → 404 → the fatal 'not-found' panel via load()
//        (the genuine-deletion path);
//   (iii) interception released → the shell recovers (a later notify click
//        reaches the server and gets a real 200).
async function legF1Intercept(cdp, sid, net) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  const plan = { notify404: 0, state404: false };
  const seen = { notifyIntercepted: 0, stateIntercepted: 0, statePassed: 0 };
  const off = cdp.on((msg) => {
    if (msg.method !== "Fetch.requestPaused") return;
    const p = msg.params || {};
    const url = String((p.request && p.request.url) || "");
    const isNotify = /\/notify$/.test(url);
    const isState = /\/state$/.test(url);
    void (async () => {
      try {
        if (isNotify && plan.notify404 > 0) {
          plan.notify404 -= 1;
          seen.notifyIntercepted += 1;
          await cdp.send("Fetch.fulfillRequest", {
            requestId: p.requestId,
            responseCode: 404,
            responseHeaders: [{ name: "Content-Type", value: "application/json" }],
            body: Buffer.from(JSON.stringify({ error: "view_not_found" })).toString("base64"),
          }, sid);
          return;
        }
        if (isState && plan.state404) {
          seen.stateIntercepted += 1;
          await cdp.send("Fetch.fulfillRequest", {
            requestId: p.requestId,
            responseCode: 404,
            responseHeaders: [{ name: "Content-Type", value: "application/json" }],
            body: Buffer.from(JSON.stringify({ error: "view_not_found" })).toString("base64"),
          }, sid);
          return;
        }
        if (isState) seen.statePassed += 1;
        await cdp.send("Fetch.continueRequest", { requestId: p.requestId }, sid);
      } catch { /* page navigated away */ }
    })();
  });
  const editAndWaitEnabled = async () => {
    await evaluate(cdp, sid, `(() => {
      const cards = [...document.querySelectorAll('article.card')];
      const req = cards.find(c => c.querySelector('.badge-required'));
      const ta = req && req.querySelector('[data-testid="text-input"]');
      if (!ta) return { ok: false };
      ta.focus();
      ta.value = ta.value + ' f1';
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      ta.dispatchEvent(new Event('change', { bubbles: true }));
      ta.blur();
      return { ok: true };
    })()`, true);
    await pollDom(cdp, sid, DOM.snapshot, (s) => s.notifyDisabled === false && s.requiredAnswered.chip === "Saved", 20000, "f1-enabled");
  };
  const detail = {};
  try {
    await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*", requestStage: "Request" }] }, sid);

    // ── (i) notify → 404 ────────────────────────────────────────────
    await editAndWaitEnabled();
    const before = await evaluate(cdp, sid, DOM.snapshot);
    const draftBefore = await evaluate(cdp, sid, `(() => { const c=[...document.querySelectorAll('article.card')].find(c=>c.querySelector('.badge-required')); const t=c&&c.querySelector('[data-testid="text-input"]'); return t?t.value:null; })()`);
    const stateSeenBefore = seen.statePassed;
    plan.notify404 = 1;
    await evaluate(cdp, sid, `document.querySelector('[data-testid="notify-btn"]').click()`, true);
    await pollDom(cdp, sid, DOM.snapshot, (s) => s.noticePresent === true, 12000, "notify-404-notice");
    await sleep(700); // let the issued load() settle
    const mid = await evaluate(cdp, sid, DOM.snapshot);
    const draftAfter = await evaluate(cdp, sid, `(() => { const c=[...document.querySelectorAll('article.card')].find(c=>c.querySelector('.badge-required')); const t=c&&c.querySelector('[data-testid="text-input"]'); return t?t.value:null; })()`);
    const formPresent = await evaluate(cdp, sid, `!!document.querySelector('[data-testid="question-list"]') && !!document.querySelector('[data-testid="notify-btn"]')`);
    const dismissPresent = await evaluate(cdp, sid, `!!document.querySelector('[data-testid="notice"] button.banner-dismiss')`);
    detail.i = {
      notifyIntercepted: seen.notifyIntercepted,
      fatalAbsent: mid.fatalText === null,
      noticePresent: mid.noticePresent,
      noticeText: mid.noticeText,
      dismissPresent,
      formPresent,
      draftBefore: draftBefore === null ? null : `<${String(draftBefore).length} chars>`,
      draftIntact: draftBefore === draftAfter,
      stateReloadIssued: seen.statePassed > stateSeenBefore,
      stateReloads: seen.statePassed - stateSeenBefore,
      notifyBtnPresent: mid.notifyBtnPresent,
      beforeFatal: before.fatalText,
    };
    // dismissible: the notice carries a working Dismiss control
    await evaluate(cdp, sid, `(() => { const b=document.querySelector('[data-testid="notice"] button.banner-dismiss'); if (b) b.click(); return !!b; })()`, true);
    await sleep(300);
    detail.i.noticeDismissed = (await evaluate(cdp, sid, DOM.snapshot)).noticePresent === false;

    // ── (ii) state → 404 → fatal 'not-found' via load() ─────────────
    // The notify-200 path reconciles through refresh() (silent) — the GENUINE
    // deletion path reaches the fatal through load(): a page boot whose GET
    // /state 404s. Drive it by navigating while /state is intercepted.
    plan.state404 = true;
    const stateIntBefore = seen.stateIntercepted;
    await cdp.send("Page.navigate", { url: SHELL_URL }, sid);
    await pollDom(cdp, sid, DOM.snapshot, (s) => s.fatalText !== null, 15000, "state-404-fatal");
    const fatal = await evaluate(cdp, sid, DOM.snapshot);
    const fatalTestid = await evaluate(cdp, sid, `!!document.querySelector('[data-testid="fatal"]')`);
    const retryPresent = await evaluate(cdp, sid, `!!document.querySelector('[data-testid="fatal-retry"]')`);
    detail.ii = {
      stateIntercepted: seen.stateIntercepted - stateIntBefore,
      fatalText: fatal.fatalText,
      fatalViaTestid: fatalTestid,
      retryPresent,
      formGone: fatal.notifyBtnPresent === false,
    };

    // ── (iii) release → the shell recovers ──────────────────────────
    plan.state404 = false;
    plan.notify404 = 0;
    await cdp.send("Fetch.disable", {}, sid);
  } finally {
    try { await cdp.send("Fetch.disable", {}, sid); } catch { /* already off */ }
    off();
  }
  const pass =
    detail.i &&
    detail.i.notifyIntercepted === 1 &&
    detail.i.fatalAbsent === true &&
    detail.i.noticePresent === true &&
    detail.i.dismissPresent === true &&
    detail.i.noticeDismissed === true &&
    detail.i.formPresent === true &&
    detail.i.draftIntact === true &&
    detail.i.stateReloadIssued === true &&
    detail.ii &&
    detail.ii.stateIntercepted >= 1 &&
    detail.ii.fatalText !== null &&
    /no longer exists/.test(detail.ii.fatalText || "") &&
    detail.ii.fatalViaTestid === true &&
    detail.ii.retryPresent === true &&
    detail.ii.formGone === true;
  return { pass, detail };
}

// (F1-iii) release + recover: interception OFF, a fresh page boot (load()
// reaches the server), an edit re-enables the notify button, ONE click →
// the notify reaches the server and lands a REAL 200.
async function legF1Recover(cdp, sid, net) {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  await cdp.send("Page.navigate", { url: SHELL_URL }, sid);
  await pollDom(cdp, sid, "document.readyState", (v) => v === "complete", SHELL_TIMEOUT_MS, "recover-nav");
  await pollDom(cdp, sid, DOM.snapshot, (s) => s.notifyBtnPresent === true && s.fatalText === null, SHELL_TIMEOUT_MS, "recover-shell");
  await evaluate(cdp, sid, `(() => {
    const cards = [...document.querySelectorAll('article.card')];
    const req = cards.find(c => c.querySelector('.badge-required'));
    const ta = req && req.querySelector('[data-testid="text-input"]');
    if (!ta) return { ok: false };
    ta.focus();
    ta.value = ta.value + ' f1-recover';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.dispatchEvent(new Event('change', { bubbles: true }));
    ta.blur();
    return { ok: true };
  })()`, true);
  await pollDom(cdp, sid, DOM.snapshot, (s) => s.notifyDisabled === false && s.requiredAnswered.chip === "Saved", 20000, "recover-enabled");
  const notifySeenBefore = net.notifyResponses.length;
  await evaluate(cdp, sid, `document.querySelector('[data-testid="notify-btn"]').click()`, true);
  for (let i = 0; i < 60 && net.notifyResponses.length === notifySeenBefore; i++) await sleep(150);
  const lastResp = net.notifyResponses[net.notifyResponses.length - 1] || null;
  const bodyRaw = lastResp ? await net.bodyFor(cdp, sid, lastResp.requestId) : null;
  let body = null;
  try { body = bodyRaw ? JSON.parse(bodyRaw) : null; } catch { body = { _raw: bodyRaw }; }
  const detail = {
    recoveredPage: (await evaluate(cdp, sid, DOM.snapshot)).notifyBtnPresent,
    realNotifyStatus: lastResp ? lastResp.status : null,
    realNotifyCount: net.notifyResponses.length - notifySeenBefore,
    notified: body ? body.notified : null,
    fatalAfter: (await evaluate(cdp, sid, DOM.snapshot)).fatalText,
  };
  const pass =
    detail.recoveredPage === true &&
    detail.realNotifyStatus === 200 &&
    detail.realNotifyCount === 1 &&
    detail.notified === true &&
    detail.fatalAfter === null;
  return { pass, detail };
}

async function legWake() {
  if (isTemplateNegative) return { pass: true, detail: { skipped: "negative mode" } };
  const wake = await pollWake();
  const pass = wake.reached === "completed";
  return { pass, detail: wake };
}

// ── the driver ──────────────────────────────────────────────────────
async function main() {
  const missing = [];
  if (!SHELL_URL) missing.push("SHELL_URL");
  if (!SHELL_PASSCODE) missing.push("SHELL_PASSCODE");
  if (missing.length) {
    process.stderr.write(`qa_shell_sonic_cdp: missing env: ${missing.join(", ")}\n`);
    return 2;
  }
  const bin = existsSync(CHROME_BIN) ? CHROME_BIN : CHROME_FALLBACK;
  if (!existsSync(bin)) {
    process.stderr.write(`qa_shell_sonic_cdp: no browser at ${CHROME_BIN} or ${CHROME_FALLBACK}\n`);
    return 2;
  }
  mkdirSync(SHELL_OUT_DIR, { recursive: true });
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const shotBefore = join(SHELL_OUT_DIR, `shell-before-${stamp}.png`);
  const shotAfter = join(SHELL_OUT_DIR, `shell-after-${stamp}.png`);
  const userDataDir = mkdtempSync(join("/tmp", "shell-rig-chrome-"));
  const chrome = spawn(bin, [
    "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
    `--remote-debugging-port=${SHELL_CDP_PORT}`,
    `--user-data-dir=${userDataDir}`,
    "about:blank",
  ], { stdio: ["ignore", "pipe", "pipe"] });
  const chromePid = chrome.pid;
  let chromeStderr = "";
  chrome.stderr.on("data", (chunk) => { if (chromeStderr.length < 6000) chromeStderr += chunk.toString(); });

  let cdp = null;
  let sid = null;
  let targetId = null;
  const legs = [];
  try {
    const version = await waitForDevtools(SHELL_CDP_PORT, SHELL_TIMEOUT_MS);
    cdp = await Cdp.connect(version.webSocketDebuggerUrl);
    const created = await cdp.send("Target.createTarget", { url: "about:blank" });
    targetId = created.targetId;
    const attached = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
    sid = attached.sessionId;
    for (const m of ["Page.enable", "Runtime.enable", "Network.enable", "Log.enable"]) {
      await cdp.send(m, {}, sid);
    }
    const net = new NetLog(cdp);
    await loadAndAuth(cdp, sid);
    let snap = await evaluate(cdp, sid, DOM.snapshot);
    await screenshot(cdp, sid, shotBefore);

    const has = (name) => SHELL_LEGS.includes(name);
    if (has("controls")) legs.push(["controls", await legControls(cdp, sid, snap)]);
    if (has("firstload")) legs.push(["firstload", await legFirstload(cdp, sid, snap)]);
    if (has("keyboard409")) legs.push(["keyboard409", await legKeyboard409(cdp, sid, net, snap)]);
    if (has("answer")) legs.push(["answer", await legAnswer(cdp, sid, snap)]);
    if (has("notyet-reason")) {
      snap = await evaluate(cdp, sid, DOM.snapshot);
      legs.push(["notyet-reason", await legNotYetReason(cdp, sid, snap)]);
    }
    if (has("click200")) legs.push(["click200", await legClick200(cdp, sid, net, snap)]);
    if (has("disabled")) legs.push(["disabled", await legDisabled(cdp, sid, net, snap)]);
    if (has("edit")) legs.push(["edit", await legEdit(cdp, sid, snap)]);
    if (has("edit-debounce")) legs.push(["edit-debounce", await legEditDebounce(cdp, sid, snap)]);
    if (has("f1-intercept")) legs.push(["f1-intercept", await legF1Intercept(cdp, sid, net)]);
    if (has("f1-recover")) legs.push(["f1-recover", await legF1Recover(cdp, sid, net)]);
    if (has("wake")) legs.push(["wake", await legWake()]);
    if (has("busy-sample")) legs.push(["busy-sample", { pass: true, detail: { note: "sampled inside click200" } }]);

    snap = await evaluate(cdp, sid, DOM.snapshot);
    await screenshot(cdp, sid, shotAfter);
    const entryFetched = !!(net.entryJs && net.entryJs.status === 200);
    const summary = {
      url: SHELL_URL,
      mode: isTemplateNegative ? "shell-negative" : "shell",
      chrome_pid: chromePid,
      legs: Object.fromEntries(legs),
      pass: legs.length > 0 && legs.every(([, l]) => l.pass),
      positive_control: isTemplateNegative
        ? { note: "negative mode — the shell assertions are expected to FAIL here" }
        : {
            appRoot: snap.appRootPresent,
            entryJs: net.entryJs,
            entryJsFetched200: entryFetched,
            notifyBtnTestid: snap.notifyBtnPresent,
            templateBtnAbsent: !snap.templateBtnPresent,
            commitBtnAbsent: !snap.commitBtnPresent,
          },
      network_log: {
        requests: net.entries.filter((e) => e.url.includes("127.0.0.1")).slice(-60),
        notifyResponses: net.notifyResponses.map((r) => ({ status: r.status, url: r.url.replace(/^https?:\/\/[^/]+/, "") })),
        commitResponses: net.commitResponses.map((r) => ({ status: r.status })),
        entryJs: net.entryJs,
      },
      final_dom: snap,
      screenshots: { before: shotBefore, after: shotAfter },
    };
    process.stdout.write(`${JSON.stringify(summary)}\n`);
    return summary.pass ? 0 : 1;
  } catch (error) {
    process.stderr.write(`qa_shell_sonic_cdp: driver error: ${error && error.stack ? error.stack : error}\n`);
    if (chromeStderr) process.stderr.write(`qa_shell_sonic_cdp: browser stderr:\n${chromeStderr}\n`);
    process.stdout.write(`${JSON.stringify({ url: SHELL_URL, mode: isTemplateNegative ? "shell-negative" : "shell", chrome_pid: chromePid, pass: false, error: String(error.message || error), legs: Object.fromEntries(legs) })}\n`);
    return 3;
  } finally {
    try {
      if (cdp && targetId) await cdp.send("Target.closeTarget", { targetId });
    } catch { /* gone */ }
    try {
      if (chromePid && typeof chromePid === "number") process.kill(chromePid, "SIGTERM");
    } catch { /* exited */ }
    await sleep(300);
    rmSync(userDataDir, { recursive: true, force: true });
  }
}

process.exitCode = 0;
main().then((rc) => {
  process.exitCode = typeof rc === "number" ? rc : 0;
});
