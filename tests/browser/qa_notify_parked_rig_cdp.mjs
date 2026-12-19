#!/usr/bin/env node
/**
 * CDP driver — browser /notify against a PARKED real rig (template renderer).
 *
 * Companion to qa_write_path_harness.mjs (the fixture legs). Where the
 * fixture harness proves the ANGULAR shell's button against the fixture,
 * THIS driver proves the LEGACY TEMPLATE page (daemon/services/
 * live_view_qa_render.py) against a REAL parked rig (real MAIN + real
 * sidecar + real completed creator A): passcode interstitial → shell →
 * one required answer → click #notify-btn → the /notify response → the
 * creator's REAL wake (running) → its REAL completion.
 *
 * The page under test has exactly ONE primary action, #notify-btn, which
 * POSTs `BASE + "/notify"` with `X-View-Write-Token: TOKEN` (the token is
 * baked into the page — park.json never carries the raw token, only its
 * sha8). The driver never needs the raw token.
 *
 * Env (nothing hardcoded):
 *   QA_URL             (required) the parked view URL
 *                      (e.g. http://127.0.0.1:19852/views/public/reports/<rel>)
 *   QA_PASSCODE        (required) the interstitial passcode (from park.json)
 *   QA_MAIN_BASE       (required for the wake poll) e.g. http://127.0.0.1:8076
 *   QA_CREATOR_ID      (required for the wake poll) the completed creator's id
 *   QA_OUT_DIR         screenshot directory (default /tmp)
 *   QA_CDP_PORT        DevTools port (default 9334)
 *   QA_TIMEOUT_MS      per-step timeout (default 30000)
 *   QA_MAX_RUNNING_S   wake → running cap (default 60)
 *   QA_MAX_COMPLETED_S running → completed cap (default 120)
 *   CHROME_BIN         browser binary override (default: the vendored
 *                      chromium-1223 build, then the headless shell)
 *
 * Output: ONE JSON summary on stdout; exit 0 iff the /notify response is
 * 200 + creator_signal "queued" + job_id present AND the creator reaches
 * running then completed within the caps.
 */

import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { homedir } from "node:os";

const QA_URL = process.env.QA_URL || "";
const QA_PASSCODE = process.env.QA_PASSCODE || "";
const QA_MAIN_BASE = (process.env.QA_MAIN_BASE || "").replace(/\/$/, "");
const QA_CREATOR_ID = process.env.QA_CREATOR_ID || "";
const QA_OUT_DIR = process.env.QA_OUT_DIR || "/tmp";
const QA_CDP_PORT = Number(process.env.QA_CDP_PORT || 9334);
const QA_TIMEOUT_MS = Number(process.env.QA_TIMEOUT_MS || 30000);
const QA_MAX_RUNNING_S = Number(process.env.QA_MAX_RUNNING_S || 60);
const QA_MAX_COMPLETED_S = Number(process.env.QA_MAX_COMPLETED_S || 120);
const CHROME_BIN =
  process.env.CHROME_BIN ||
  join(homedir(), ".cache/ms-playwright/chromium-1223/chrome-linux64/chrome");
const CHROME_FALLBACK = join(
  homedir(),
  ".cache/ms-playwright/chromium_headless_shell-1223/chrome-headless-shell-linux64/chrome-headless-shell",
);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ── tiny CDP client (mirrors qa_write_path_harness.mjs) ────────────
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
        if (msg.error) {
          reject(new Error(`${msg.error.message || "CDP error"} (${msg.error.code})`));
        } else {
          resolve(msg.result || {});
        }
        return;
      }
      for (const handler of this.handlers) {
        try {
          handler(msg);
        } catch {
          /* a handler must never break the pump */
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

  send(method, params = {}, sessionId = undefined, timeoutMs = QA_TIMEOUT_MS) {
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
  throw new Error(`devtools did not come up on ${port} within ${timeoutMs}ms`);
}

async function evaluate(cdp, sessionId, expression, awaitPromise = false) {
  const out = await cdp.send(
    "Runtime.evaluate",
    {
      expression,
      awaitPromise,
      returnByValue: true,
      userGesture: true,
    },
    sessionId,
  );
  if (out.exceptionDetails) {
    const d = out.exceptionDetails;
    throw new Error(
      `evaluate failed: ${(d.exception && (d.exception.description || d.exception.value)) || d.text}`,
    );
  }
  return out.result && "value" in out.result ? out.result.value : undefined;
}

async function poll(cdp, sessionId, expression, predicate, timeoutMs, label) {
  const deadline = Date.now() + timeoutMs;
  let last;
  while (Date.now() < deadline) {
    try {
      last = await evaluate(cdp, sessionId, expression);
      if (predicate(last)) return last;
    } catch (e) {
      last = String(e.message);
    }
    await sleep(300);
  }
  throw new Error(`poll "${label}" timed out after ${timeoutMs}ms (last: ${JSON.stringify(last)})`);
}

async function screenshot(cdp, sessionId, path) {
  const out = await cdp.send("Page.captureScreenshot", { format: "png" }, sessionId);
  writeFileSync(path, Buffer.from(out.data, "base64"));
  return path;
}

// ── the /notify response waiter ────────────────────────────────────
// Armed BEFORE the click: requestWillBeSent records requestId → method/url;
// responseReceived matches a POST whose URL carries "/notify"; the body is
// fetched once the load finishes for that request id.
function armNotifyWaiter(cdp) {
  const state = {
    requestsById: new Map(),
    notifyRequestId: null,
    notifyStatus: null,
    notifyFinished: null,
    notifyBody: null,
    bodyError: null,
  };
  cdp.on((msg) => {
    // NOTE: do NOT filter by sessionId — the page's own fetch may be
    // attributed to any session; consumers filter by URL (harness note).
    const params = msg.params || {};
    if (msg.method === "Network.requestWillBeSent") {
      const request = params.request || {};
      state.requestsById.set(params.requestId, {
        url: request.url,
        method: request.method,
      });
      return;
    }
    if (msg.method === "Network.responseReceived" && state.notifyRequestId === null) {
      const response = params.response || {};
      const req = state.requestsById.get(params.requestId) || {};
      if (req.method === "POST" && (response.url || "").includes("/notify")) {
        state.notifyRequestId = params.requestId;
        state.notifyStatus = response.status;
      }
      return;
    }
    if (msg.method === "Network.loadingFinished" && params.requestId === state.notifyRequestId) {
      state.notifyFinished = true;
      return;
    }
    if (msg.method === "Network.loadingFailed" && params.requestId === state.notifyRequestId) {
      state.notifyFinished = true;
      state.bodyError = params.errorText || "loading failed";
    }
  });
  return state;
}

async function fetchNotifyBody(cdp, sessionId, waiter, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline && !waiter.notifyFinished) await sleep(200);
  if (waiter.notifyRequestId === null) return null;
  while (Date.now() < deadline) {
    try {
      const body = await cdp.send(
        "Network.getResponseBody",
        { requestId: waiter.notifyRequestId },
        sessionId,
      );
      waiter.notifyBody = body.body || "";
      return waiter;
    } catch {
      await sleep(200);
    }
  }
  waiter.bodyError = waiter.bodyError || "getResponseBody timed out";
  return waiter;
}

// ── the wake timeline poll (MAIN, shared-DB queue backlog) ─────────
async function pollWakeTimeline(cdp, sessionId) {
  const timeline = [];
  const stamp = () => new Date().toISOString();
  let phase = "pre_running";
  const startedAt = stamp();
  const deadlineRunning = Date.now() + QA_MAX_RUNNING_S * 1000;
  const deadlineCompleted = deadlineRunning + QA_MAX_COMPLETED_S * 1000;
  let lastRow = null;
  while (Date.now() < deadlineCompleted) {
    let row = null;
    try {
      const res = await fetch(`${QA_MAIN_BASE}/api/instances/${QA_CREATOR_ID}`, {
        headers: { Accept: "application/json" },
      });
      row = await res.json();
    } catch (e) {
      row = { fetch_error: String(e.message) };
    }
    lastRow = row;
    const status = String((row && (row.status ?? row.state)) ?? "").toLowerCase();
    if (phase === "pre_running" && status === "running") {
      phase = "running";
      timeline.push({ at: stamp(), event: "running", status });
    } else if (phase === "running" && status === "completed") {
      phase = "completed";
      timeline.push({ at: stamp(), event: "completed", status });
      break;
    }
    await sleep(500);
  }
  const reached = phase;
  return {
    started_at: startedAt,
    reached,
    timeline,
    final_status_raw: lastRow ? (lastRow.status ?? lastRow.state ?? null) : null,
    elapsed_note:
      `running cap ${QA_MAX_RUNNING_S}s + completed cap ${QA_MAX_COMPLETED_S}s`,
  };
}

// ── the driver ─────────────────────────────────────────────────────
async function main() {
  const missing = [];
  if (!QA_URL) missing.push("QA_URL");
  if (!QA_PASSCODE) missing.push("QA_PASSCODE");
  if (!QA_MAIN_BASE) missing.push("QA_MAIN_BASE");
  if (!QA_CREATOR_ID) missing.push("QA_CREATOR_ID");
  if (missing.length) {
    process.stderr.write(`qa_notify_parked_rig_cdp: missing env: ${missing.join(", ")}\n`);
    return 2;
  }
  const bin = existsSync(CHROME_BIN) ? CHROME_BIN : CHROME_FALLBACK;
  if (!existsSync(bin)) {
    process.stderr.write(
      `qa_notify_parked_rig_cdp: browser not found at ${CHROME_BIN} or ${CHROME_FALLBACK} (set CHROME_BIN)\n`,
    );
    return 2;
  }
  mkdirSync(QA_OUT_DIR, { recursive: true });
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const shotBefore = join(QA_OUT_DIR, `parked-before-notify-${stamp}.png`);
  const shotAfter = join(QA_OUT_DIR, `parked-after-notify-${stamp}.png`);

  const userDataDir = mkdtempSync(join("/tmp", "parked-rig-chrome-"));
  const chromeArgs = [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    "--disable-dev-shm-usage",
    `--remote-debugging-port=${QA_CDP_PORT}`,
    `--user-data-dir=${userDataDir}`,
    "about:blank",
  ];
  const chrome = spawn(bin, chromeArgs, { stdio: ["ignore", "pipe", "pipe"] });
  const chromePid = chrome.pid;
  let chromeStderr = "";
  chrome.stderr.on("data", (chunk) => {
    if (chromeStderr.length < 8000) chromeStderr += chunk.toString();
  });

  let cdp = null;
  let sid = null;
  let targetId = null;
  const timeline0 = { notify_response_at: null };

  try {
    const version = await waitForDevtools(QA_CDP_PORT, QA_TIMEOUT_MS);
    cdp = await Cdp.connect(version.webSocketDebuggerUrl);
    const created = await cdp.send("Target.createTarget", { url: "about:blank" });
    targetId = created.targetId;
    const attached = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
    sid = attached.sessionId;
    await cdp.send("Page.enable", {}, sid);
    await cdp.send("Runtime.enable", {}, sid);
    await cdp.send("Network.enable", {}, sid);
    await cdp.send("Log.enable", {}, sid);

    // Navigate → the passcode interstitial (#code + form POST to the same URL).
    await cdp.send("Page.navigate", { url: QA_URL }, sid);
    await poll(cdp, sid, "document.readyState", (v) => v === "complete", QA_TIMEOUT_MS, "interstitial-ready");
    await poll(cdp, sid, "(() => !!document.querySelector('#code'))()", (v) => v === true, QA_TIMEOUT_MS, "interstitial");
    const passcodeFilled = await evaluate(
      cdp,
      sid,
      `(() => {
        const el = document.querySelector('#code');
        if (!el) return { ok: false, why: 'no #code' };
        el.focus();
        el.value = ${JSON.stringify(QA_PASSCODE)};
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        return { ok: true, valueLength: el.value.length };
      })()`,
    );
    const submit = await evaluate(
      cdp,
      sid,
      `(() => {
        const btn = document.querySelector('form button[type="submit"]') ||
                    document.querySelector('button[type="submit"]') ||
                    document.querySelector('form button');
        if (!btn) return { ok: false, why: 'no submit button' };
        btn.click();
        return { ok: true, text: btn.textContent };
      })()`,
    );
    if (!(passcodeFilled && passcodeFilled.ok) || !(submit && submit.ok)) {
      throw new Error(
        `interstitial not satisfiable: filled=${JSON.stringify(passcodeFilled)} submit=${JSON.stringify(submit)}`,
      );
    }

    // The grant cookie lands with the form POST; the shell page reloads.
    await poll(cdp, sid, "document.readyState", (v) => v === "complete", QA_TIMEOUT_MS, "shell-ready");
    await poll(
      cdp,
      sid,
      "(() => !!document.getElementById('notify-btn') && document.querySelectorAll('.question').length >= 1)()",
      (v) => v === true,
      QA_TIMEOUT_MS,
      "shell-page",
    );

    // Fill ONE required answer so the page allows notify (the REQUIRED
    // gate stays server-side — a click that fails it renders a 409).
    const required = await evaluate(
      cdp,
      sid,
      `(() => {
        const q = document.querySelector('.question[data-required="true"]');
        if (!q) return null;
        return {
          qid: q.getAttribute('data-question-id'),
          answerType: q.getAttribute('data-answer-type'),
        };
      })()`,
    );
    if (!required) throw new Error("no required question on the template page");
    if (required.answerType === "text") {
      await evaluate(
        cdp,
        sid,
        `(() => {
          const q = document.querySelector('.question[data-required="true"]');
          const ta = q.querySelector('textarea');
          ta.focus();
          ta.value = 'noted — notify via browser (parked rig)';
          ta.dispatchEvent(new Event('input', { bubbles: true }));
          ta.dispatchEvent(new Event('change', { bubbles: true }));
          return true;
        })()`,
        true,
      );
    } else {
      await evaluate(
        cdp,
        sid,
        `(() => {
          const q = document.querySelector('.question[data-required="true"]');
          const opt = q.querySelector('.option input, input[type="radio"], input[type="checkbox"]');
          if (!opt) return false;
          opt.click();
          opt.dispatchEvent(new Event('change', { bubbles: true }));
          return true;
        })()`,
        true,
      );
    }
    // Wait until the required answer is SAVED (the page auto-saves).
    await poll(
      cdp,
      sid,
      `(() => {
        const q = document.querySelector('.question[data-required="true"]');
        const m = q.querySelector('[data-save-state]');
        return m ? m.getAttribute('data-save-state') : null;
      })()`,
      (v) => v === "saved",
      QA_TIMEOUT_MS,
      "required-answer-saved",
    );
    const notifyDisabledBefore = await evaluate(
      cdp,
      sid,
      "(() => { const b = document.getElementById('notify-btn'); return b ? b.disabled : null; })()",
    );

    await screenshot(cdp, sid, shotBefore);

    // Arm the waiter BEFORE the click, then click the REAL button.
    const waiter = armNotifyWaiter(cdp);
    await evaluate(cdp, sid, "document.getElementById('notify-btn').click()", true);
    timeline0.notify_response_at = new Date().toISOString();
    await fetchNotifyBody(cdp, sid, waiter, QA_TIMEOUT_MS * 2);

    await screenshot(cdp, sid, shotAfter);

    // The page's post-notify UI signal (#notify-state) + reason line.
    const ui = await evaluate(
      cdp,
      sid,
      `(() => {
        const s = document.getElementById('notify-state');
        const r = document.getElementById('notify-reason');
        return {
          notifyStateText: s ? s.textContent : null,
          notifySaveState: s ? s.getAttribute('data-save-state') : null,
          notifyReason: r ? r.textContent : null,
        };
      })()`,
    );

    let notifyBodyParsed = null;
    if (waiter.notifyBody !== null) {
      try {
        notifyBodyParsed = JSON.parse(waiter.notifyBody);
      } catch {
        notifyBodyParsed = { _raw: waiter.notifyBody };
      }
    }
    const notify = {
      ran: true,
      status: waiter.notifyStatus,
      body: notifyBodyParsed,
      body_error: waiter.bodyError,
      ui,
      notifyDisabledBefore,
      screenshots: { before: shotBefore, after: shotAfter },
    };
    notify.pass =
      notify.status === 200 &&
      !!notifyBodyParsed &&
      notifyBodyParsed.creator_signal === "queued" &&
      !!notifyBodyParsed.job_id;

    // The REAL wake + REAL completion (poll MAIN every 0.5 s).
    if (notify.pass) {
      const wake = await pollWakeTimeline(cdp, sid);
      const summary = {
        url: QA_URL,
        chrome_pid: chromePid,
        control_path: "button#notify-btn (real click; no JS-function fallback needed)",
        required_question: required,
        notify,
        wake,
        pass: notify.pass && wake.reached === "completed",
      };
      process.stdout.write(`${JSON.stringify(summary)}\n`);
      return summary.pass ? 0 : 1;
    }
    process.stdout.write(
      `${JSON.stringify({ url: QA_URL, chrome_pid: chromePid, control_path: "button#notify-btn", required_question: required, notify, wake: null, pass: false })}\n`,
    );
    return 1;
  } catch (error) {
    process.stderr.write(
      `qa_notify_parked_rig_cdp: driver error: ${error && error.stack ? error.stack : error}\n`,
    );
    if (chromeStderr) {
      process.stderr.write(`qa_notify_parked_rig_cdp: browser stderr:\n${chromeStderr}\n`);
    }
    process.stdout.write(
      `${JSON.stringify({ url: QA_URL, chrome_pid: chromePid, pass: false, error: String(error.message || error), notify_response_at: timeline0.notify_response_at })}\n`,
    );
    return 3;
  } finally {
    try {
      if (cdp && targetId) {
        await cdp.send("Target.closeTarget", { targetId });
      }
    } catch {
      /* already gone */
    }
    try {
      if (chromePid && typeof chromePid === "number") {
        process.kill(chromePid, "SIGTERM");
      }
    } catch {
      /* already exited */
    }
    await sleep(300);
    rmSync(userDataDir, { recursive: true, force: true });
  }
}

process.exitCode = 0;
main().then((rc) => {
  process.exitCode = typeof rc === "number" ? rc : 0;
});
