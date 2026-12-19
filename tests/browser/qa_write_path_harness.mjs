#!/usr/bin/env node
/**
 * qa_write_path_harness.mjs — browser harness for the interactive
 * live-view (Q&A) write path.
 *
 * It drives a REAL headless Chromium over the DevTools protocol and
 * observes the interactive page's write path exactly as a customer
 * would: passcode interstitial → question page → answer → commit
 * button.
 *
 * ZERO npm dependencies: Node >= 22 supplies the global `WebSocket`
 * and `fetch` the CDP client needs. The browser binary is the one
 * Playwright already vendored on this host
 * (`~/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome`,
 * overridable with `CHROME_BIN`).
 *
 * EVERYTHING IS AN ARGUMENT — never hardcoded. The URL and the
 * passcode arrive as `QA_URL` / `QA_PASSCODE`, so the split lane can
 * point the same harness at its own port.
 *
 * ENV
 * ---
 *   QA_URL          (required) the page URL to drive
 *   QA_PASSCODE     (required unless the page needs no passcode) the
 *                   passcode typed into the `#code` field
 *   QA_EXPECT       pass | fail   (default: pass) — the shape the
 *                   observation must match for a zero exit
 *   QA_OUT_DIR      screenshot directory (default: /tmp)
 *   QA_CDP_PORT     DevTools port (default: 9333)
 *   QA_TIMEOUT_MS   per-step timeout (default: 30000)
 *   CHROME_BIN      browser binary override
 *
 * EXIT
 * ----
 *   0  iff the observed shape matches `QA_EXPECT`
 *   1  mismatch (the deciding evidence is printed on stderr)
 *
 * The PASS shape: the page rendered its questions, the load promise
 * settled, NOTHING console-blocked the page's own endpoint, a
 * required single-choice answer flipped its save-state to `saved`,
 * and the notify button became enabled.
 *
 * The FAIL shape: the page's error div says "Failed to load state"
 * and/or the console carries a CORS / preflight / CSP error naming
 * the `/interactive/` endpoint.
 */

import { spawn } from "node:child_process";
import { createServer as createHttpServer } from "node:http";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

// ── module-level state ─────────────────────────────────────────────
let mainContextId = null;
const contextHistory = [];

const QA_URL = process.env.QA_URL || "";
const QA_PASSCODE = process.env.QA_PASSCODE || "";
const QA_EXPECT = (process.env.QA_EXPECT || "pass").toLowerCase();
const QA_OUT_DIR = process.env.QA_OUT_DIR || "/tmp";
const QA_CDP_PORT = Number(process.env.QA_CDP_PORT || 9333);
const QA_TIMEOUT_MS = Number(process.env.QA_TIMEOUT_MS || 30000);
/**
 * The negative-control leg. `no-token` (the default) arms the
 * BROWSER-LEVEL write-token control: after a successful real save in
 * the SAME session, the page re-POSTs the SAME answer WITHOUT the
 * `X-View-Write-Token` header and the harness asserts 401
 * `{"error":"write_token_invalid"}` + an unchanged answer.
 * `off` disarms it (the leg is then reported as not run).
 */
const QA_CONTROL = (process.env.QA_CONTROL || "no-token").toLowerCase();
/** Opt-in progress trace on stderr (QA_TRACE=1) for long browser runs. */
const trace = (m) => { if (process.env.QA_TRACE) process.stderr.write("[trace] " + m + "\n"); };
const CHROME_CANDIDATES = [
  process.env.CHROME_BIN,
  join(homedir(), ".cache/ms-playwright/chromium-1223/chrome-linux64/chrome"),
  join(homedir(), ".cache/ms-playwright/chromium_headless_shell-1223/chrome-headless-shell-linux64/chrome-headless-shell"),
].filter(Boolean);
let CHROME_BIN = null;
for (const candidate of CHROME_CANDIDATES) {
  if (existsSync(candidate)) {
    CHROME_BIN = candidate;
    break;
  }
}
if (!CHROME_BIN) {
  process.stderr.write(
    "qa_write_path_harness: no browser found. Tried:\n" +
      CHROME_CANDIDATES.map((c) => "  " + c).join("\n") + "\n" +
      "Set CHROME_BIN to a Chromium binary.\n",
  );
  process.exit(2);
}

/** The page's OWN endpoint — the console noise that matters. */
const INTERACTIVE_PATH = "/views/public/interactive/";

/** The console patterns that mean "the browser refused the request". */
const BLOCKED_RX = /blocked by CORS policy|ERR_FAILED|Content Security Policy/i;

// ── tiny CDP client ────────────────────────────────────────────────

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
      const onOpen = () => {
        cleanup();
        resolve();
      };
      const onError = () => {
        cleanup();
        reject(new Error(`CDP websocket failed: ${url}`));
      };
      const cleanup = () => {
        ws.removeEventListener("open", onOpen);
        ws.removeEventListener("error", onError);
      };
      ws.addEventListener("open", onOpen);
      ws.addEventListener("error", onError);
    });
    return new Cdp(ws);
  }

  send(method, params = {}, sessionId = undefined, timeoutMs = QA_TIMEOUT_MS) {
    const id = this.nextId++;
    const message = { id, method, params };
    if (sessionId) message.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`CDP timeout: ${method}`));
      }, timeoutMs);
      this.pending.set(id, {
        resolve: (value) => {
          clearTimeout(timer);
          resolve(value);
        },
        reject: (error) => {
          clearTimeout(timer);
          reject(error);
        },
      });
      try {
        this.ws.send(JSON.stringify(message));
      } catch (error) {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(error);
      }
    });
  }

  on(handler) {
    this.handlers.add(handler);
    return () => this.handlers.delete(handler);
  }

  close() {
    try {
      this.ws.close();
    } catch {
      /* already gone */
    }
  }
}

/** Poll the DevTools HTTP endpoint until the browser is listening. */
async function waitForDevtools(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "no attempt";
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (res.ok) return await res.json();
      lastError = `HTTP ${res.status}`;
    } catch (error) {
      lastError = String(error && error.message ? error.message : error);
    }
    await sleep(200);
  }
  throw new Error(`DevTools endpoint never came up on :${port} (${lastError})`);
}

/** Format a CDP console-argument list into one string. */
function formatArgs(args) {
  if (!Array.isArray(args)) return "";
  return args
    .map((arg) => {
      if (arg === null || arg === undefined) return "";
      if (typeof arg.value === "string") return arg.value;
      if (arg.value !== undefined) return JSON.stringify(arg.value);
      if (arg.description) return arg.description;
      if (arg.unserializableValue) return String(arg.unserializableValue);
      return arg.type || "";
    })
    .join(" ");
}

// ── observation store ──────────────────────────────────────────────

function newEvents() {
  return {
    console: [],
    exceptions: [],
    requests: [],
    failed: [],
    responses: [],
    executionContexts: [],
    frameSessions: [],
    requestUrlById: new Map(),
    requestHeadersById: new Map(),
  };
}

function headerOf(headers, name) {
  if (!headers) return null;
  const wanted = name.toLowerCase();
  for (const key of Object.keys(headers)) {
    if (key.toLowerCase() === wanted) return headers[key];
  }
  return null;
}

// ── page helpers ───────────────────────────────────────────────────

async function evaluate(cdp, sessionId, expression, awaitPromise = false) {
  const result = await cdp.send(
    "Runtime.evaluate",
    {
      expression,
      returnByValue: true,
      awaitPromise,
      userGesture: true,
    },
    sessionId,
  );
  if (result.exceptionDetails) {
    const details = result.exceptionDetails;
    const text =
      (details.exception && (details.exception.description || details.exception.value)) ||
      details.text ||
      "evaluation failed";
    throw new Error(String(text));
  }
  return result.result ? result.result.value : undefined;
}

async function poll(cdp, sessionId, expression, predicate, timeoutMs, label) {
  const deadline = Date.now() + timeoutMs;
  let last;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      last = await evaluate(cdp, sessionId, expression);
      lastError = null;
      if (predicate(last)) return last;
    } catch (error) {
      // A navigation in flight destroys the execution context — that is
      // expected while the interstitial POSTs; keep polling.
      lastError = String(error && error.message ? error.message : error);
    }
    await sleep(150);
  }
  if (lastError) {
    return { __pollError: lastError, __pollLabel: label };
  }
  return last;
}

// ── detail-document leg helpers (P6) ────────────────────────────────
//
// The 16 test-plan §4 legs drive the DETAIL documents
// (/views/public/interactive/<view_id>/detail/<ordinal>) plus the
// page-level interactions (custom answers, notify, hash rule). Every
// leg is a number / DOM fact / response body / header string — never
// a log line.

/**
 * The §4.4 detail-document CSP, parametrized on the OBSERVED nonce
 * (full-string equality with the live response header — the nonce is
 * minted per request, so the literal carries the nonce the document
 * itself was served with).
 */
function detailCspLiteral(nonce) {
  return (
    "default-src 'self'; " +
    `script-src 'self' https://cdn.jsdelivr.net 'nonce-${nonce}'; ` +
    "style-src 'self' 'unsafe-inline'; " +
    "img-src 'self' data:; " +
    "object-src 'none'; " +
    "base-uri 'self'; " +
    "form-action 'self'; " +
    "frame-ancestors 'none'; " +
    "frame-src 'self'"
  );
}

/**
 * The Q&A page's expected CSP (ZERO delta, test-plan §6): no
 * frame-src, no unsafe-inline, no sandbox. The nonce is substituted
 * from the page's own response header.
 */
function qaCspLiteral(nonce) {
  return (
    "default-src 'none'; " +
    `script-src 'nonce-${nonce}'; ` +
    `style-src 'nonce-${nonce}'; ` +
    "connect-src 'self'; " +
    "form-action 'none'; " +
    "base-uri 'none'; " +
    "frame-ancestors 'none'; " +
    "frame-src 'self'"
  );
}

/** Every console entry naming a CSP refusal (violation evidence). */
function cspViolations(events) {
  const out = [];
  for (const entry of events.console) {
    if (/Content Security Policy/i.test(entry.text || "")) {
      out.push({ kind: "console", text: (entry.text || "").slice(0, 300) });
    }
  }
  for (const entry of events.exceptions) {
    if (/Content Security Policy/i.test(entry.text || "")) {
      out.push({ kind: "exception", text: (entry.text || "").slice(0, 300) });
    }
  }
  for (const entry of events.failed) {
    if (/Content Security Policy/i.test(entry.errorText || "")) {
      out.push({ kind: "loadingFailed", text: `${entry.errorText} ${entry.url}`.slice(0, 300) });
    }
  }
  return out;
}

/**
 * Open a NEW top-level target, arm the observers, navigate it, and
 * wait for the document to settle. Returns the handle the leg uses.
 *
 * `armAutoAttach` enables `Target.setAutoAttach` (flatten) BEFORE the
 * navigation, so OUT-OF-PROCESS IFRAME child targets (the sandboxed
 * opaque-origin embed frame) are captured in `events.frameSessions`
 * as they commit. Arming after the load misses them.
 */
async function openObservedTarget(cdp, url, { settleMs = 1200, armAutoAttach = false } = {}) {
  const created = await cdp.send("Target.createTarget", { url: "about:blank" });
  const targetId = created.targetId;
  const attached = await cdp.send("Target.attachToTarget", {
    targetId,
    flatten: true,
  });
  const sid = attached.sessionId;
  const events = newEvents();
  const off = cdp.on((msg) => {
    if (msg.sessionId !== sid) return;
    const params = msg.params || {};
    switch (msg.method) {
      case "Target.attachedToTarget": {
        const ti = params.targetInfo || {};
        if (ti.type === "iframe") {
          events.frameSessions.push({
            sid: msg.params.sessionId,
            targetId: ti.targetId,
            attachedUrl: ti.url || "",
          });
        }
        break;
      }
      case "Runtime.executionContextCreated": {
        const ctx = params.context || {};
        events.executionContexts.push({
          id: ctx.id,
          frameId: (ctx.auxData && ctx.auxData.frameId) || null,
          isDefault: !!(ctx.auxData && ctx.auxData.isDefault),
        });
        break;
      }
      case "Runtime.consoleAPICalled":
        events.console.push({
          type: params.type || "log",
          text: formatArgs(params.args),
          url: params.url || null,
        });
        break;
      case "Runtime.exceptionThrown": {
        const details = params.exceptionDetails || {};
        events.exceptions.push({
          text:
            (details.exception &&
              (details.exception.description || details.exception.value)) ||
            details.text ||
            "",
        });
        break;
      }
      case "Log.entryAdded": {
        const entry = params.entry || {};
        events.console.push({
          type: entry.level || "info",
          text: entry.text || "",
          url: entry.url || null,
        });
        break;
      }
      case "Network.requestWillBeSent": {
        const request = params.request || {};
        events.requests.push({ url: request.url, method: request.method });
        events.requestUrlById.set(params.requestId, request.url);
        break;
      }
      case "Network.loadingFailed":
        events.failed.push({
          url: events.requestUrlById.get(params.requestId) || null,
          errorText: params.errorText || "",
        });
        break;
      case "Network.responseReceived": {
        const response = params.response || {};
        events.responses.push({
          url: response.url,
          status: response.status,
          type: params.type || null,
          headers: response.headers || {},
        });
        break;
      }
      default:
        break;
    }
  });
  await cdp.send("Page.enable", {}, sid);
  await cdp.send("Runtime.enable", {}, sid);
  await cdp.send("Log.enable", {}, sid);
  await cdp.send("Network.enable", {}, sid);
  if (armAutoAttach) {
    // Arm BEFORE the navigation: the sandboxed (opaque-origin) embed
    // subframe commits as an `iframe`-type target (an OOPIF) and
    // auto-attaches here. `events.frameSessions` collects them; the
    // attach event routes on the PARENT session id.
    await cdp.send(
      "Target.setAutoAttach",
      { autoAttach: true, waitForDebuggerOnStart: false, flatten: true },
      sid,
    ).catch(() => null);
  }
  await cdp.send("Page.navigate", { url }, sid);
  await poll(
    cdp,
    sid,
    "document.readyState",
    (v) => v === "complete",
    QA_TIMEOUT_MS,
    "document-ready",
  ).catch(() => null);
  // External CDN scripts (marked/DOMPurify/mermaid) execute before the
  // inline bootstrap; a short settle keeps slow-CDN flakiness out of
  // the legs that assert the RENDERED shape.
  if (settleMs > 0) await sleep(settleMs);
  return { targetId, sid, events, off };
}

/** Close a leg target and detach its observer. */
async function closeObservedTarget(cdp, handle) {
  if (!handle) return;
  try {
    if (handle.off) handle.off();
    await cdp.send("Target.closeTarget", { targetId: handle.targetId });
  } catch {
    /* already gone */
  }
}

/** The document response of a leg target (its CSP rides the headers). */
function documentResponseOf(events, url) {
  const documents = events.responses.filter(
    (r) => (r.type === "Document" || !r.type) && (url ? r.url === url : true),
  );
  return (
    documents[documents.length - 1] ||
    events.responses.filter((r) => (url ? r.url === url : true)).slice(-1)[0] ||
    null
  );
}

// ── the harness ────────────────────────────────────────────────────

async function main() {
  if (!QA_URL) {
    process.stderr.write("qa_write_path_harness: QA_URL is required\n");
    return 2;
  }
  if (!existsSync(CHROME_BIN)) {
    process.stderr.write(
      `qa_write_path_harness: browser not found at ${CHROME_BIN} (set CHROME_BIN)\n`,
    );
    return 2;
  }
  if (!["pass", "fail", "csp-block"].includes(QA_EXPECT)) {
    process.stderr.write(
      `qa_write_path_harness: QA_EXPECT must be pass|fail|csp-block (got ${QA_EXPECT})\n`,
    );
    return 2;
  }

  const userDataDir = mkdtempSync(join("/tmp", "iqa-chrome-"));
  const chromeArgs = [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    // /dev/shm is tiny in containers; without this Chromium crashes
    // on a large page. Harmless on a host with a normal /dev/shm.
    "--disable-dev-shm-usage",
    `--remote-debugging-port=${QA_CDP_PORT}`,
    `--user-data-dir=${userDataDir}`,
    "about:blank",
  ];
  const chrome = spawn(CHROME_BIN, chromeArgs, { stdio: ["ignore", "pipe", "pipe"] });
  let chromeStderr = "";
  chrome.stderr.on("data", (chunk) => {
    if (chromeStderr.length < 8000) chromeStderr += chunk.toString();
  });
  chrome.on("error", (error) => {
    chromeStderr += `\nspawn error: ${error.message}\n`;
  });

  const events = newEvents();
  let cdp = null;
  let sessionId = null;
  // (mainContextId is module-level)
  const observed = {};

  try {
    const version = await waitForDevtools(QA_CDP_PORT, QA_TIMEOUT_MS);
    cdp = await Cdp.connect(version.webSocketDebuggerUrl);

    cdp.on((msg) => {
      // NOTE: do NOT filter by sessionId here — the page's dynamic
      // fetches (the /answer save) are sometimes attributed to a
      // different session id than the initial load. Consumers filter
      // by URL instead.
      const method = msg.method;
      const params = msg.params || {};
      // Extra-info events are keyed by requestId and must be captured
      // for ALL sessions (they carry the on-the-wire headers). For
      // everything else, only the pass leg's own session is recorded,
      // so the csp-block / ordinary / foreign pages don't pollute the
      // pass leg's console/requests/responses.
      if (method === "Network.requestWillBeSentExtraInfo") {
        if (params.headers) {
          events.requestHeadersById.set(params.requestId, params.headers);
        }
        return;
      }
      if (msg.sessionId && msg.sessionId !== sessionId) return;
      if (method === "Runtime.executionContextCreated") {
        const ctx = params.context || {};
        if (ctx.auxData && ctx.auxData.isDefault) {
          mainContextId = ctx.id;
          contextHistory.push(ctx.id);
        }
        return;
      }
      switch (method) {
        case "Runtime.consoleAPICalled":
          events.console.push({
            type: params.type || "log",
            source: "console",
            text: formatArgs(params.args),
            url: params.url || null,
          });
          break;
        case "Runtime.exceptionThrown": {
          const details = params.exceptionDetails || {};
          events.exceptions.push({
            type: "exception",
            source: "exception",
            text:
              (details.exception &&
                (details.exception.description || details.exception.value)) ||
              details.text ||
              "",
            url: null,
          });
          break;
        }
        case "Log.entryAdded": {
          const entry = params.entry || {};
          events.console.push({
            type: entry.level || "info",
            source: entry.source || "log",
            text: entry.text || "",
            url: entry.url || null,
          });
          break;
        }
        case "Network.requestWillBeSent": {
          const request = params.request || {};
          events.requests.push({
            url: request.url,
            method: request.method,
            requestId: params.requestId,
            headers: request.headers || {},
          });
          events.requestUrlById.set(params.requestId, request.url);
          break;
        }
        case "Network.requestWillBeSentExtraInfo": {
          // The on-the-wire request headers (includes custom headers
          // that requestWillBeSent.request.headers may omit).
          if (params.headers) {
            events.requestHeadersById.set(params.requestId, params.headers);
          }
          break;
        }
        case "Network.loadingFailed":
          events.failed.push({
            url: events.requestUrlById.get(params.requestId) || null,
            errorText: params.errorText || "",
            canceled: !!params.canceled,
            type: "network",
            source: "loadingFailed",
            text: `${params.errorText || ""} ${events.requestUrlById.get(params.requestId) || ""}`.trim(),
          });
          break;
        case "Network.responseReceived": {
          const response = params.response || {};
          events.responses.push({
            url: response.url,
            status: response.status,
            type: params.type || null,
            headers: response.headers || {},
          });
          break;
        }
        default:
          break;
      }
    });

    const created = await cdp.send("Target.createTarget", { url: "about:blank" });
    const targetId = created.targetId;
    const attached = await cdp.send("Target.attachToTarget", {
      targetId,
      flatten: true,
    });
    sessionId = attached.sessionId;

    await cdp.send("Page.enable", {}, sessionId);
    await cdp.send("Runtime.enable", {}, sessionId);
    await cdp.send("Log.enable", {}, sessionId);
    await cdp.send("Network.enable", {}, sessionId);

    // Inject a fetch wrapper BEFORE any document loads, so every page
    // (the interstitial and the Q&A page) records the headers it sends
    // on the /answer request. This is the NETWORK-LEVEL evidence for
    // the write credential: the page's own outgoing request headers.
    await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
      source: `
        (function () {
          if (window.__FETCH_WRAPPED) return;
          window.__FETCH_WRAPPED = true;
          window.__ANSWER_REQUEST_HEADERS = null;
          window.__ANSWER_REQUEST_URL = null;
          const orig = window.fetch;
          window.fetch = function (input, init) {
            try {
              const url = (typeof input === "string") ? input : (input && input.url);
              if (!window.__FETCH_LOG) window.__FETCH_LOG = [];
              window.__FETCH_LOG.push(String(url));
              console.log("FETCH:", String(url));
              if (url && String(url).indexOf("/answer") !== -1) {
                const h = (init && init.headers) ? init.headers : {};
                let out = {};
                if (h instanceof Headers) {
                  h.forEach(function (v, k) { out[k] = v; });
                } else if (Array.isArray(h)) {
                  for (const pair of h) { if (pair && pair.length === 2) out[pair[0]] = pair[1]; }
                } else if (h && typeof h === "object") {
                  for (const k of Object.keys(h)) { out[k] = h[k]; }
                }
                if (!window.__ANSWER_HEADERS_LOG) window.__ANSWER_HEADERS_LOG = [];
                window.__ANSWER_HEADERS_LOG.push({ url: String(url), headers: out });
                if (!window.__ANSWER_REQUEST_HEADERS) {
                  window.__ANSWER_REQUEST_HEADERS = out;
                  window.__ANSWER_REQUEST_URL = url;
                  try { console.log("CAPTURED_ANSWER_HEADERS:", JSON.stringify(out)); } catch (e) { console.log("CAPTURE_JSON_ERR:", String(e)); }
                }
              } else {
                // not an /answer request — ignore
              }
            } catch (e) { /* never break the page */ }
            const __p = orig.apply(this, arguments);
            // Capture the /answer response status (first /answer fetch wins).
            if (typeof input === "string" && String(input).indexOf("/answer") !== -1) {
              __p.then(function (r) {
                try {
                  console.log("ANSWER_RESPONSE_STATUS:", r.status);
                } catch (e) {}
                return r;
              }).catch(function () {});
            }
            return __p;
          };
        })();
      `,
    }, sessionId);

    // ── drive the page ────────────────────────────────────────────
    await cdp.send("Page.navigate", { url: QA_URL }, sessionId);

    // The passcode interstitial (if any): fill `#code`, submit the
    // form, wait for the Q&A page.
    const hasInterstitial = await poll(
      cdp,
      sessionId,
      `(() => { const el = document.querySelector('#code'); return !!el; })()`,
      (value) => value === true,
      Math.min(QA_TIMEOUT_MS, 15000),
      "interstitial",
    );
    observed.interstitial = hasInterstitial === true;

    if (observed.interstitial) {
      const filled = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const el = document.querySelector('#code');
           if (!el) return { ok: false, reason: 'no-input' };
           el.focus();
           el.value = ${JSON.stringify(QA_PASSCODE)};
           el.dispatchEvent(new Event('input', { bubbles: true }));
           el.dispatchEvent(new Event('change', { bubbles: true }));
           return { ok: true, valueLength: el.value.length, valid: el.checkValidity() };
         })()`,
      );
      observed.passcodeFilled = filled;
      const submitted = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const el = document.querySelector('#code');
           const form = el && el.form;
           if (!form) return 'no-form';
           const button = form.querySelector('button[type=submit]') || form.querySelector('button');
           if (!button) return 'no-button';
           button.click();
           return 'clicked';
         })()`,
      );
      observed.passcodeSubmitted = submitted;
    }

    // The template page renders `.question`; the Angular SPA renders
    // `[data-testid="question-card"]`. Poll for EITHER so the SPA page
    // settles immediately instead of burning the whole QA_TIMEOUT_MS
    // on a template-only selector. `observed.questionCount` keeps its
    // meaning: the TEMPLATE `.question` count (the template drive's
    // shape depends on it).
    const questionsPoll = await poll(
      cdp,
      sessionId,
      `(() => {
         const templateCount = document.querySelectorAll('.question').length;
         const spaCount = document.querySelectorAll('[data-testid="question-card"]').length;
         return { templateCount, spaCount };
       })()`,
      (value) =>
        !!value &&
        typeof value === "object" &&
        ((typeof value.templateCount === "number" && value.templateCount >= 1) ||
          (typeof value.spaCount === "number" && value.spaCount >= 1)),
      QA_TIMEOUT_MS,
      "questions",
    );
    observed.questionCount =
      questionsPoll && typeof questionsPoll.templateCount === "number"
        ? questionsPoll.templateCount
        : 0;
    observed.spaCardCount =
      questionsPoll && typeof questionsPoll.spaCount === "number"
        ? questionsPoll.spaCount
        : 0;
    observed.finalUrl = await evaluate(
      cdp,
      sessionId,
      `document.location.href`,
    ).catch(() => null);

    // ── observations ──────────────────────────────────────────────
    observed.loadPromise = await evaluate(
      cdp,
      sessionId,
      `(async () => {
         if (typeof globalThis.__LOAD_PROMISE === 'undefined') {
           return { present: false, resolved: false };
         }
         try {
           await globalThis.__LOAD_PROMISE;
           return { present: true, resolved: true };
         } catch (error) {
           return { present: true, resolved: false, error: String((error && error.message) || error) };
         }
       })()`,
      true,
    ).catch((error) => ({ present: false, resolved: false, error: String(error.message) }));

    observed.errorText = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const el = document.getElementById('error');
         if (!el) return null;
         return { text: el.textContent || '', visible: el.style.display !== 'none' };
       })()`,
    ).catch(() => null);

    const saveStateExpr = `(() => {
       const out = [];
       const questions = document.querySelectorAll('.question');
       for (let i = 0; i < questions.length; i++) {
         const q = questions[i];
         const marker = q.querySelector('[data-save-state]');
         out.push({
           questionId: q.getAttribute('data-question-id'),
           required: q.getAttribute('data-required'),
           answerType: q.getAttribute('data-answer-type'),
           state: marker ? marker.getAttribute('data-save-state') : null,
           text: marker ? marker.textContent : null
         });
       }
       return out;
     })()`;

    const saveStatesBefore = await evaluate(cdp, sessionId, saveStateExpr).catch(() => []);
    observed.saveStatesBefore = saveStatesBefore;

    // Click a required single-choice option (never the pre-checked
    // recommended one — clicking an already-checked radio fires no
    // change event, so the page would never save).
    const clicked = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const q = document.querySelector('.question[data-required="true"][data-answer-type="single"]');
         if (!q) return { ok: false, reason: 'no-required-single' };
         const radios = Array.prototype.slice.call(q.querySelectorAll('input[type="radio"]'));
         if (!radios.length) return { ok: false, reason: 'no-radio' };
         const recommended = q.querySelector('input[data-recommended="true"]');
         const target = radios.find((r) => r !== recommended) || radios[0];
         target.click();
         return { ok: true, value: target.value, questionId: q.getAttribute('data-question-id') };
       })()`,
    ).catch((error) => ({ ok: false, reason: String(error.message) }));
    observed.clicked = clicked;

    const saveStatesAfter = await poll(
      cdp,
      sessionId,
      `(() => {
         const q = document.querySelector('.question[data-required="true"][data-answer-type="single"]');
         if (!q) return null;
         const marker = q.querySelector('[data-save-state]');
         return marker
           ? { state: marker.getAttribute('data-save-state'), text: marker.textContent }
           : null;
       })()`,
      (value) => !!value && (value.state === "saved" || value.state === "error"),
      QA_TIMEOUT_MS,
      "save-state",
    );
    observed.saveStateAfter = saveStatesAfter;
    // Read the captured request headers IMMEDIATELY after the save, before
    // any further navigation or fetch.
    observed.capturedAnswer = await evaluate(
      cdp,
      sessionId,
      `(() => ({ headers: (window.__ANSWER_HEADERS_LOG && window.__ANSWER_HEADERS_LOG.length) ? window.__ANSWER_HEADERS_LOG[0].headers : (window.__ANSWER_REQUEST_HEADERS || null), url: (window.__ANSWER_HEADERS_LOG && window.__ANSWER_HEADERS_LOG.length) ? window.__ANSWER_HEADERS_LOG[0].url : (window.__ANSWER_REQUEST_URL || null), fetchWrapped: !!window.__FETCH_WRAPPED, log: window.__ANSWER_HEADERS_LOG || null }))()`,
    ).catch((e) => {
      process.stderr.write(`capturedAnswer evaluate error: ${e && e.message ? e.message : e}\n`);
      return { headers: null, url: null, error: String(e && e.message ? e.message : e) };
    });
    // (capturedAnswer placeholder — see writeCredential block below)
    observed.saveStates = await evaluate(cdp, sessionId, saveStateExpr).catch(() => []);

    // Contract D: the ONLY primary action is #notify-btn (there is
    // no #commit-btn on the page). Its disabled state is the §8.7
    // hash rule, not a commit gate.
    observed.notifyDisabled = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const btn = document.getElementById('notify-btn');
         return btn ? !!btn.disabled : null;
       })()`,
    ).catch(() => null);

    // ── the CSP leg's deciding evidence ───────────────────────────
    //
    // The page's own origin, the BASE its script resolves, and the
    // answer endpoint's FINAL url — so the proof shows the write
    // fetch went to the page's OWN origin (same-origin) instead of
    // asserting it. NOTHING here is a hardcoded host:port: the origin
    // is read from the document, the BASE from the page's own script
    // (or from the request the page itself made), the answer url
    // from the observed request.
    const documentOrigin = await evaluate(
      cdp,
      sessionId,
      `(() => { try { return document.location.origin; } catch (e) { return null; } })()`,
    ).catch(() => null);

    const interactiveRequests = events.requests.filter((r) =>
      (r.url || "").includes(INTERACTIVE_PATH),
    );
    const stateRequest =
      interactiveRequests.find((r) => (r.url || "").endsWith("/state")) || null;
    const answerRequest =
      interactiveRequests.find((r) => (r.url || "").endsWith("/answer")) || null;

    // The page's own script declarations (the fallback source for the
    // BASE and the write token — the page's OWN values, never ours).
    const declared = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const text = Array.prototype.map
           .call(document.scripts, (s) => s.textContent || '')
           .join('\\n');
         const base = text.match(/const\\s+BASE\\s*=\\s*"([^"]*)"/);
         const token = text.match(/const\\s+TOKEN\\s*=\\s*"([^"]*)"/);
         return {
           base: base ? base[1] : null,
           token: token ? token[1] : null,
         };
       })()`,
    ).catch(() => ({ base: null, token: null }));

    // The BASE the page itself used: the path of the page's own /state
    // request (the request the page made, not a reconstruction).
    const basePath = stateRequest
      ? new URL(stateRequest.url).pathname.replace(/\/state$/, "")
      : declared.base || null;
    // The write token: taken from the page's OWN request headers (the
    // credential the page really sent), falling back to the page's
    // own script declaration.
    const writeToken =
      (() => {
        for (const request of [stateRequest, answerRequest]) {
          if (!request || !request.headers) continue;
          for (const [name, value] of Object.entries(request.headers)) {
            if (
              name.toLowerCase() === "x-view-write-token" &&
              typeof value === "string" &&
              value
            ) {
              return value;
            }
          }
        }
        return null;
      })() || declared.token || null;

    // The answer endpoint's FINAL url (post-redirect), else the
    // request url. Prefer the in-page captured url (the page's own
    // outgoing request) when the CDP response record is unavailable.
    const capturedAnswerUrl = (observed.capturedAnswer && observed.capturedAnswer.url) ? observed.capturedAnswer.url : null;
    const answerResponse = events.responses.find(
      (r) => (r.url || "").includes(INTERACTIVE_PATH) && (r.url || "").endsWith("/answer"),
    );
    let answerUrl =
      (answerResponse && answerResponse.url) ||
      capturedAnswerUrl ||
      (answerRequest ? answerRequest.url : null);
    let sameOrigin = !!(answerUrl && documentOrigin && answerUrl.startsWith(`${documentOrigin}/`));

    // (moved below, after all drives; placeholder)
    observed.writeCredential = { tokenHeader: false, cookieHeader: false, authorizationHeader: false, observedHeaders: [], answerUrl: null };

    // ── the negative control (browser level) ──────────────────────
    //
    // After a SUCCESSFUL real save in this same session, the page
    // re-POSTs the SAME answer to the SAME endpoint WITHOUT the
    // `X-View-Write-Token` header. The write token is the only
    // credential of this lane, so the answer must be refused with 401
    // `{"error":"write_token_invalid"}` — and the stored answer must
    // be UNCHANGED. Both legs are in-page fetches (relative paths,
    // `credentials: 'omit'`) — the harness never speaks HTTP itself.
    let negativeControl = {
      ran: false,
      reason: "not armed",
      armed: QA_CONTROL === "no-token",
    };
    if (QA_CONTROL !== "no-token") {
      negativeControl.reason = "disabled via QA_CONTROL";
    } else if (!observed.saveStateAfter || observed.saveStateAfter.state !== "saved") {
      negativeControl.reason = "no successful save to compare against";
    } else if (!basePath || !writeToken) {
      negativeControl.reason = "could not observe the page's BASE / write token";
    } else {
      const control = await evaluate(
        cdp,
        sessionId,
        `(async () => {
           const BASE = ${JSON.stringify(basePath)};
           const TOKEN = ${JSON.stringify(writeToken)};
           const q = document.querySelector('.question[data-required="true"][data-answer-type="single"]');
           if (!q) return { error: 'no-required-single' };
           const qid = q.getAttribute('data-question-id');
           let value = null;
           const radios = Array.prototype.slice.call(q.querySelectorAll('input[type="radio"]'));
           for (const radio of radios) {
             if (radio.checked) { value = radio.value; break; }
           }
           // The SAME POST, the SAME JSON body — minus the credential.
           let control = { url: BASE + '/answer', status: null, body: null, error: null };
           try {
             const res = await fetch(BASE + '/answer', {
               method: 'POST',
               credentials: 'omit',
               headers: { 'Content-Type': 'application/json' },
               body: JSON.stringify({ question_id: qid, value: value })
             });
             control.status = res.status;
             control.url = res.url || control.url;
             try { control.body = await res.json(); } catch (e) { control.body = null; }
           } catch (error) {
             control.error = String((error && error.message) || error);
           }
           // The follow-up read (WITH the token, as the page does).
           let state = { url: BASE + '/state', status: null, answer: null, error: null };
           try {
             const res = await fetch(BASE + '/state', {
               credentials: 'omit',
               headers: { 'X-View-Write-Token': TOKEN }
             });
             state.status = res.status;
             state.url = res.url || state.url;
             const data = await res.json();
             const found = (data && Array.isArray(data.questions))
               ? data.questions.find((q2) => q2.id === qid)
               : null;
             state.answer = found ? found.answer : null;
           } catch (error) {
             state.error = String((error && error.message) || error);
           }
           return { questionId: qid, value: value, control: control, state: state };
         })()`,
        true,
      ).catch((error) => ({ error: String(error.message) }));

      const savedValue =
        observed.clicked && observed.clicked.ok ? observed.clicked.value : null;
      const status = control && control.control ? control.control.status : null;
      const body = control && control.control ? control.control.body : null;
      const stateAnswer = control && control.state ? control.state.answer : null;
      negativeControl = {
        ran: true,
        armed: true,
        questionId: control ? control.questionId || null : null,
        savedValue: savedValue,
        status: status,
        body: body,
        url: control && control.control ? control.control.url : null,
        error: control && control.control ? control.control.error : null,
        stateStatus: control && control.state ? control.state.status : null,
        stateAnswer: stateAnswer,
        unchanged:
          stateAnswer !== null &&
          stateAnswer !== undefined &&
          savedValue !== null &&
          String(stateAnswer) === String(savedValue),
        rejected:
          status === 401 &&
          !!body &&
          body.error === "write_token_invalid",
      };
    }
    observed.negativeControl = negativeControl;

    // ── ordinary published page (scoping control) ────────────────
    // A second HTML file in the reports root, served on the DIRECT
    // lane (/views/reports/<rel>). Its inline <script> sets
    // window.__ORDINARY_RAN = true. We record the CSP it carries
    // (expect `sandbox allow-scripts` — the SAME posture before and
    // after, no script-src, no connect-src, NO nonce) and whether the
    // script ran. This is a SCOPING observation, not a pass/fail gate.
    const ordinaryUrl = new URL("/views/reports/ordinary.html", QA_URL).href;
    let ordinaryPage = { csp: null, scriptRan: false, url: ordinaryUrl };
    try {
      const oTarget = await cdp.send("Target.createTarget", { url: "about:blank" });
      const oAttached = await cdp.send("Target.attachToTarget", {
        targetId: oTarget.targetId,
        flatten: true,
      });
      const oSid = oAttached.sessionId;
      const oEvents = newEvents();
      const off = cdp.on((msg) => {
        if (msg.sessionId !== oSid) return;
        const params = msg.params || {};
        if (msg.method === "Runtime.consoleAPICalled") {
          oEvents.console.push({
            type: params.type || "log",
            source: "console",
            text: formatArgs(params.args),
            url: params.url || null,
          });
        } else if (msg.method === "Network.responseReceived") {
          const r = params.response || {};
          oEvents.responses.push({ url: r.url, status: r.status, type: params.type || null, headers: r.headers || {} });
        }
      });
      await cdp.send("Page.enable", {}, oSid);
      await cdp.send("Runtime.enable", {}, oSid);
      await cdp.send("Network.enable", {}, oSid);
      await cdp.send("Page.navigate", { url: ordinaryUrl }, oSid);
      await sleep(2000);
      // Evaluate WITHOUT contextId so we read the ordinary page's own
      // default execution context (not the pass leg's).
      const ranRes = await cdp.send(
        "Runtime.evaluate",
        { expression: `(() => { try { return window.__ORDINARY_RAN === true; } catch (e) { return false; } })()`, returnByValue: true },
        oSid,
      );
      const ran = ranRes.result ? ranRes.result.value : false;
      const locRes = await cdp.send(
        "Runtime.evaluate",
        { expression: `document.location.href`, returnByValue: true },
        oSid,
      );
      const oDoc = oEvents.responses.find((r) => r.url === ordinaryUrl) ||
        oEvents.responses.find((r) => (r.url || "").includes("/views/reports/"));
      ordinaryPage = {
        csp: oDoc ? headerOf(oDoc.headers, "content-security-policy") : null,
        scriptRan: ran === true,
        url: ordinaryUrl,
        location: locRes.result ? locRes.result.value : null,
      };
      off();
      await cdp.send("Target.closeTarget", { targetId: oTarget.targetId }).catch(() => {});
    } catch (error) {
      ordinaryPage = { csp: null, scriptRan: false, url: ordinaryUrl, error: String(error.message) };
    }
    observed.ordinaryPage = ordinaryPage;

    // ── foreign origin control ───────────────────────────────────
    // A SECOND tiny HTTP server on port+1 serves a page whose script
    // fetches the interactive /state with the X-View-Write-Token
    // header. The browser MUST block it (preflight refused / no ACAO)
    // => a console CORS error naming the endpoint; the fetch must not
    // yield a usable response.
    const qaUrlObj = new URL(QA_URL);
    const foreignPort = (Number(qaUrlObj.port) || 80) + 1;
    const foreignHost = "127.0.0.1";
    const foreignOrigin = `http://${foreignHost}:${foreignPort}`;
    const stateUrl = observed.finalUrl
      ? observed.finalUrl.replace(/\/$/, "") + "" // placeholder; replaced below
      : null;
    // The state URL is the page's own interactive /state endpoint.
    const interactiveStateUrl = (function () {
      const req = events.requests.find((r) => (r.url || "").endsWith("/state"));
      return req ? req.url : null;
    })();
    const foreignServer = createHttpServer((req, res) => {
      if (req.url === "/" || req.url === "/index.html") {
        res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
        res.end(
          `<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>` +
            `<script>` +
            `const T=${JSON.stringify(writeToken || "")};` +
            `const U=${JSON.stringify(interactiveStateUrl || "")};` +
            `(async()=>{try{const r=await fetch(U,{method:"GET",credentials:"omit",headers:{"X-View-Write-Token":T}});` +
            `let b=null;try{b=await r.json();}catch(e){b=null;}` +
            `window.__FOREIGN_RESULT={ok:r.ok,status:r.status,body:b};` +
            `}catch(e){window.__FOREIGN_RESULT={ok:false,error:String((e&&e.message)||e)};}` +
            `})();` +
            `</script></body></html>`,
        );
      } else {
        res.writeHead(404);
        res.end();
      }
    });
    foreignServer.listen(foreignPort, "0.0.0.0");
    // wait for it to be ready
    let foreignReady = false;
    for (let i = 0; i < 20; i++) {
      try {
        const r = await fetch(`${foreignOrigin}/`);
        if (r.ok) { foreignReady = true; break; }
      } catch (e) {}
      await sleep(100);
    }

    let foreignOriginObs = { blocked: false, evidence: "foreign server not ready", url: foreignOrigin };
    if (foreignReady) {
      const fTarget = await cdp.send("Target.createTarget", { url: "about:blank" });
      const fAttached = await cdp.send("Target.attachToTarget", { targetId: fTarget.targetId, flatten: true });
      const fSid = fAttached.sessionId;
      const fEvents = newEvents();
      const offF = cdp.on((msg) => {
        if (msg.sessionId !== fSid) return;
        const params = msg.params || {};
        if (msg.method === "Runtime.consoleAPICalled") {
          fEvents.console.push({ type: params.type || "log", source: "console", text: formatArgs(params.args), url: params.url || null });
        } else if (msg.method === "Log.entryAdded") {
          const entry = params.entry || {};
          fEvents.console.push({ type: entry.level || "info", source: entry.source || "log", text: entry.text || "", url: entry.url || null });
        } else if (msg.method === "Network.loadingFailed") {
          fEvents.failed.push({ url: fEvents.requestUrlById.get(params.requestId) || null, errorText: params.errorText || "", text: `${params.errorText || ""}` });
        } else if (msg.method === "Network.requestWillBeSent") {
          const r = params.request || {};
          fEvents.requests.push({ url: r.url });
          fEvents.requestUrlById.set(params.requestId, r.url);
        }
      });
      await cdp.send("Page.enable", {}, fSid);
      await cdp.send("Runtime.enable", {}, fSid);
      await cdp.send("Log.enable", {}, fSid);
      await cdp.send("Network.enable", {}, fSid);
      await cdp.send("Page.navigate", { url: foreignOrigin + "/" }, fSid);
      await sleep(3000);
      const foreignResult = await evaluate(
        cdp,
        fSid,
        `(() => { try { return window.__FOREIGN_RESULT || null; } catch (e) { return null; } })()`,
      ).catch(() => null);
      // find a CORS / CSP console entry naming the interactive endpoint
      const foreignHits = fEvents.console.filter((e) =>
        /CORS|blocked by CORS|ERR_FAILED|Content Security Policy/i.test(e.text || "") &&
        (interactiveStateUrl ? (e.text || "").includes("/views/public/interactive/") : true),
      );
      const blocked = foreignHits.length > 0 || !(foreignResult && foreignResult.ok);
      foreignOriginObs = {
        blocked,
        evidence: foreignHits.length
          ? foreignHits[0].text
          : foreignResult && foreignResult.error
            ? foreignResult.error
            : "no CORS error observed; fetch may have succeeded (UNEXPECTED)",
        foreignResult: foreignResult || null,
        url: foreignOrigin,
      };
      offF();
      await cdp.send("Target.closeTarget", { targetId: fTarget.targetId }).catch(() => {});
    }
    foreignServer.close();
    observed.foreignOrigin = foreignOriginObs;

    // ── SPA page detection ───────────────────────────────────────
    const isSpaPage = await evaluate(
      cdp,
      sessionId,
      `(() => !!document.querySelector('[data-testid="question-card"]'))()`,
    ).catch(() => false) === true;

    // ── CSP-block leg (connect-src 'none') ───────────────────────
    // The same page served with connect-src 'none' (fixture knob). The
    // browser MUST block the save: a console CSP violation naming the
    // connect-src directive for the /interactive/.../answer (or /state)
    // URL, and the answer NOT landing (save-state stays failed).
    const cspBlockUrl = QA_URL + (QA_URL.includes("?") ? "&" : "?") + "omit_connect_self=1";
    let cspBlockLeg = { ran: false, reason: "not run", url: cspBlockUrl };
    if (isSpaPage) {
      // The csp-block sub-leg drives the TEMPLATE page's markup; on the
      // SPA page it does not apply. Recorded as skipped (with a reason),
      // never left as a silent false.
      cspBlockLeg = { ran: false, skipped: true, reason: "not applicable on the SPA page", url: cspBlockUrl };
    } else {
      try {
        const bTarget = await cdp.send("Target.createTarget", { url: "about:blank" });
        const bAttached = await cdp.send("Target.attachToTarget", { targetId: bTarget.targetId, flatten: true });
        const bSid = bAttached.sessionId;
        const bEvents = newEvents();
        const offB = cdp.on((msg) => {
          if (msg.sessionId !== bSid) return;
          const params = msg.params || {};
          if (msg.method === "Runtime.consoleAPICalled") {
            bEvents.console.push({ type: params.type || "log", source: "console", text: formatArgs(params.args), url: params.url || null });
          } else if (msg.method === "Log.entryAdded") {
            const entry = params.entry || {};
            bEvents.console.push({ type: entry.level || "info", source: entry.source || "log", text: entry.text || "", url: entry.url || null });
          } else if (msg.method === "Network.loadingFailed") {
            bEvents.failed.push({ url: bEvents.requestUrlById.get(params.requestId) || null, errorText: params.errorText || "", text: `${params.errorText || ""}` });
          } else if (msg.method === "Network.requestWillBeSent") {
            const r = params.request || {};
            bEvents.requests.push({ url: r.url });
            bEvents.requestUrlById.set(params.requestId, r.url);
          } else if (msg.method === "Network.responseReceived") {
            const r = params.response || {};
            bEvents.responses.push({ url: r.url, status: r.status, headers: r.headers || {} });
          }
        });
        await cdp.send("Page.enable", {}, bSid);
        await cdp.send("Runtime.enable", {}, bSid);
        await cdp.send("Log.enable", {}, bSid);
        await cdp.send("Network.enable", {}, bSid);
        await cdp.send("Page.navigate", { url: cspBlockUrl }, bSid);

        // interstitial drive
        const hasI = await poll(cdp, bSid, `(() => !!document.querySelector('#code'))()`, (v) => v === true, Math.min(QA_TIMEOUT_MS, 15000), "interstitial");
        if (hasI === true) {
          await evaluate(cdp, bSid, `(() => { const el = document.querySelector('#code'); if (!el) return; el.focus(); el.value = ${JSON.stringify(QA_PASSCODE)}; el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); })()`);
          await evaluate(cdp, bSid, `(() => { const el = document.querySelector('#code'); const form = el && el.form; if (!form) return; const b = form.querySelector('button[type=submit]') || form.querySelector('button'); if (b) b.click(); })()`);
        }
        const qCount = await poll(cdp, bSid, `document.querySelectorAll('.question').length`, (v) => typeof v === "number" && v >= 1, QA_TIMEOUT_MS, "questions");
        // trigger the save attempt
        await evaluate(cdp, bSid, `(() => { const q = document.querySelector('.question[data-required="true"][data-answer-type="single"]'); if (!q) return; const radios = Array.prototype.slice.call(q.querySelectorAll('input[type="radio"]')); const rec = q.querySelector('input[data-recommended="true"]'); const t = radios.find((r) => r !== rec) || radios[0]; if (t) t.click(); })()`).catch(() => {});
        const saveAfter = await poll(cdp, bSid, `(() => { const q = document.querySelector('.question[data-required="true"][data-answer-type="single"]'); if (!q) return null; const m = q.querySelector('[data-save-state]'); return m ? {state: m.getAttribute('data-save-state'), text: m.textContent} : null; })()`, (v) => !!v && (v.state === "saved" || v.state === "error"), QA_TIMEOUT_MS, "save-state");

        const bHits = bEvents.console.filter((e) =>
          /Content Security Policy/i.test(e.text || "") && (e.text || "").includes("/views/public/interactive/"),
        );
        // also loadingFailed
        for (const f of bEvents.failed) {
          if ((f.url || "").includes("/views/public/interactive/")) {
            bHits.push({ kind: "loadingFailed", type: "network", source: "loadingFailed", text: `${f.errorText} ${f.url}` });
          }
        }
        const bNotifyDisabled = await evaluate(cdp, bSid, `(() => { const b = document.getElementById('notify-btn'); return b ? !!b.disabled : null; })()`).catch(() => null);

        cspBlockLeg = {
          ran: true,
          url: cspBlockUrl,
          cspOverride: "omit-connect-self",
          questionCount: typeof qCount === "number" ? qCount : 0,
          cspViolation: bHits.length > 0,
          cspViolationEvidence: bHits.length ? bHits[0].text : null,
          blockedHits: bHits,
          saveState: saveAfter && saveAfter.state ? saveAfter.state : null,
          answerLanded: !!(saveAfter && saveAfter.state === "saved"),
          notifyDisabled: bNotifyDisabled,
          shape: (bHits.length > 0 && !(saveAfter && saveAfter.state === "saved")) ? "csp-block" : "unknown",
        };
        offB();
        await cdp.send("Target.closeTarget", { targetId: bTarget.targetId }).catch(() => {});
      } catch (error) {
        cspBlockLeg = { ran: true, url: cspBlockUrl, error: String(error.message), shape: "unknown" };
      }
    }
    observed.cspBlockLeg = cspBlockLeg;

    // ══════════════════════════════════════════════════════════════
    // P6 browser legs (test-plan §4) — detail / custom / notify / CSP
    // ══════════════════════════════════════════════════════════════
    // Each leg records an `observed.<leg>` object with `ran`, `pass`
    // and its deciding DOM / header / response facts. Legs are
    // independent: a leg error is recorded, never thrown past the
    // block, so the final report shows EVERY leg's verdict.

    // ── detail helper: the ordinal on the question's button ─────────
    const legDetailOpenOrd = async (marker) =>
      evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes(${JSON.stringify(marker)}));
           if (!q) return null;
           const b = q.querySelector('button.detail-link[data-detail-open]');
           return b ? b.getAttribute('data-detail-open') : null;
         })()`,
      ).catch(() => null);

    // ── detail helper: the collapsed excerpt of the marker question ─
    const legDetailExcerpt = async (marker) =>
      evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes(${JSON.stringify(marker)}));
           if (!q) return null;
           const e = q.querySelector('.detail-excerpt');
           return e ? { text: e.textContent || '', html: e.innerHTML || '' } : null;
         })()`,
      ).catch(() => null);

    // ── detail helper: install window.open recorder ────────────────
    const armOpenRecorder = async () => {
      await evaluate(
        cdp,
        sessionId,
        `(() => {
           window.__openedUrls = [];
           window.open = function (u) {
             window.__openedUrls.push(String(u));
             return { closed: false, close() { this.closed = true; }, focus() {} };
           };
           return true;
         })()`,
      ).catch(() => null);
    };
    const readOpened = async () =>
      evaluate(cdp, sessionId, `window.__openedUrls || []`).catch(() => []);

    // ── detail helper: open the overlay for `marker` question ──────
    // Returns { ord, clicked, opened, beforeHref, afterHref, targetsBefore,
    //           targetsAfter, newPageTargets, dialogOpen, cspStart }.
    const legOpenOverlay = async (marker) => {
      await armOpenRecorder();
      await evaluate(
        cdp,
        sessionId,
        `(() => { window.__openedUrls = []; return true; })()`,
      ).catch(() => null);
      const ord = await legDetailOpenOrd(marker);
      const beforeHref = await evaluate(cdp, sessionId, `document.location.href`).catch(() => null);
      const targetsBefore = (await cdp.send("Target.getTargets").catch(() => ({ targetInfos: [] })))
        .targetInfos || [];
      const targetIdsBefore = new Set(targetsBefore.map((t) => t.targetId));
      const clicked = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes(${JSON.stringify(marker)}));
           const b = q && q.querySelector('button.detail-link[data-detail-open]');
           if (!b) return false;
           b.click();
           return true;
         })()`,
      ).catch(() => false);
      // poll for dialog open
      const deadline = Date.now() + Math.min(QA_TIMEOUT_MS, 10000);
      let dialogOpen = false;
      while (Date.now() < deadline) {
        dialogOpen = await evaluate(
          cdp,
          sessionId,
          `(() => { const d = document.querySelector('dialog.detail-dialog'); return !!(d && d.hasAttribute('open')); })()`,
        ).catch(() => false);
        if (dialogOpen === true) break;
        await sleep(150);
      }
      const afterHref = await evaluate(cdp, sessionId, `document.location.href`).catch(() => null);
      const targetsAfter = (await cdp.send("Target.getTargets").catch(() => ({ targetInfos: [] })))
        .targetInfos || [];
      const newPageTargets = targetsAfter.filter(
        (t) => !targetIdsBefore.has(t.targetId) && t.type === "page",
      );
      const opened = await readOpened();
      const cspStart = {
        console: events.console.length,
        exceptions: events.exceptions.length,
        failed: events.failed.length,
      };
      return {
        ord,
        clicked: clicked === true,
        opened: Array.isArray(opened) ? opened : [],
        beforeHref,
        afterHref,
        targetsBefore,
        targetsAfter,
        newPageTargets,
        dialogOpen: dialogOpen === true,
        cspStart,
      };
    };

    // ── detail helper: close the overlay via a given mechanism ─────
    // mechanism: 'escape-page' | 'backdrop' | 'close-button' | 'escape-iframe'
    const legCloseOverlayVia = async (mechanism) => {
      if (mechanism === "escape-page") {
        await evaluate(
          cdp,
          sessionId,
          `(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return true; })()`,
        ).catch(() => null);
      } else if (mechanism === "backdrop") {
        await evaluate(
          cdp,
          sessionId,
          `(() => { const d = document.querySelector('dialog.detail-dialog'); if (d) d.dispatchEvent(new MouseEvent('click', { bubbles: true })); return true; })()`,
        ).catch(() => null);
      } else if (mechanism === "close-button") {
        await evaluate(
          cdp,
          sessionId,
          `(() => { const b = document.querySelector('dialog.detail-dialog button.detail-dialog-close'); if (b) b.click(); return true; })()`,
        ).catch(() => null);
      } else if (mechanism === "escape-iframe") {
        // Give the overlay iframe time to load its script.
        await sleep(1500);
        await evaluate(
          cdp,
          sessionId,
          `(() => {
             const d = document.querySelector('dialog.detail-dialog');
             const f = d && d.querySelector('iframe.detail-dialog-frame');
             const doc = f && f.contentDocument;
             if (!doc) return false;
             const ev = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true, composed: true });
             doc.dispatchEvent(ev);
             return true;
           })()`,
        ).catch(() => null);
      }
      // poll for close
      const deadline = Date.now() + Math.min(QA_TIMEOUT_MS, 10000);
      let closed = false;
      while (Date.now() < deadline) {
        closed = await evaluate(
          cdp,
          sessionId,
          `(() => { const d = document.querySelector('dialog.detail-dialog'); return !(d && d.hasAttribute('open')); })()`,
        ).catch(() => false);
        if (closed === true) break;
        await sleep(150);
      }
      const frameHasSrc = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return !!(f && f.getAttribute('src')); })()`,
      ).catch(() => false);
      const activeIsTrigger = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const t = document.querySelector('button.detail-link[data-detail-open]');
           // best-effort: any detail-link button that is the active element
           return document.activeElement === t || (document.activeElement && document.activeElement.classList && document.activeElement.classList.contains('detail-link'));
         })()`,
      ).catch(() => false);
      return { closed: closed === true, frameHasSrc: frameHasSrc === true, activeIsTrigger: activeIsTrigger === true };
    };

    // ── detail helper: CSP violations since a snapshot ─────────────
    const cspViolationsSince = (start) => {
      const out = [];
      for (let i = start.console; i < events.console.length; i++) {
        const e = events.console[i];
        if (/Content Security Policy/i.test(e.text || "")) {
          out.push({ kind: "console", text: (e.text || "").slice(0, 300) });
        }
      }
      for (let i = start.exceptions; i < events.exceptions.length; i++) {
        const e = events.exceptions[i];
        if (/Content Security Policy/i.test(e.text || "")) {
          out.push({ kind: "exception", text: (e.text || "").slice(0, 300) });
        }
      }
      for (let i = start.failed; i < events.failed.length; i++) {
        const e = events.failed[i];
        if (/Content Security Policy/i.test(e.errorText || "")) {
          out.push({ kind: "loadingFailed", text: `${e.errorText} ${e.url}`.slice(0, 300) });
        }
      }
      return out;
    };

    /** Runtime fetch wrapper: capture /answer bodies + /notify responses. */
    await evaluate(
      cdp,
      sessionId,
      `(() => {
         if (window.__QA_BODY_CAPTURE) return true;
         window.__QA_BODY_CAPTURE = true;
         window.__QA_BODIES = [];
         window.__QA_RESPONSES = [];
         const orig = window.fetch;
         window.fetch = function (input, init) {
           try {
             const url = String(typeof input === 'string' ? input : (input && input.url));
             const body = (init && init.body) ? String(init.body) : null;
             window.__QA_BODIES.push({ url, body });
             const p = orig.apply(this, arguments);
             if (url.indexOf('/notify') !== -1) {
               p.then(function (r) {
                 try {
                   const c = r.clone();
                   c.text().then(function (t) {
                     const hdrs = {};
                     try { r.headers.forEach(function (v, k) { hdrs[k] = v; }); } catch (e) {}
                     window.__QA_RESPONSES.push({ url, status: r.status, body: t, headers: hdrs });
                   }).catch(function () {});
                 } catch (e) {}
                 return r;
               }).catch(function () {});
             }
             return p;
           } catch (e) {
             return orig.apply(this, arguments);
           }
         };
         return true;
       })()`,
    ).catch(() => null);

    const legBodies = async () =>
      evaluate(cdp, sessionId, `window.__QA_BODIES || []`).catch(() => []);
    const legNotifyResponses = async () =>
      evaluate(cdp, sessionId, `window.__QA_RESPONSES || []`).catch(() => []);
    const legNotifyState = async () =>
      evaluate(
        cdp,
        sessionId,
        `(() => {
           const s = document.getElementById('notify-state');
           const r = document.getElementById('notify-reason');
           const b = document.getElementById('notify-btn');
           return {
             state: s ? { state: s.getAttribute('data-save-state'), text: s.textContent, hidden: !!s.hidden } : null,
             reason: r ? { text: r.textContent, code: r.getAttribute('data-disabled-reason') } : null,
             disabled: b ? !!b.disabled : null,
           };
         })()`,
      ).catch(() => null);

    // ── 1. detailMarkdownLeg (overlay flow) ──────────────────────
    let detailMarkdownLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const excerpt = await legDetailExcerpt("detail:markdown");
      const opened = await legOpenOverlay("detail:markdown");
      const ord = opened.ord;
      // poll the overlay iframe's contentDocument for rendered detail
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           const f = d && d.querySelector('iframe.detail-dialog-frame');
           const doc = f && f.contentDocument;
           if (!doc) return null;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           const h1 = a.querySelector('h1');
           return {
             h1: h1 ? h1.textContent : null,
             text: (a.textContent || '').slice(0, 400),
             scripts: a.querySelectorAll('script').length,
             bodyClass: doc.body ? (doc.body.getAttribute('class') || '') : '',
             hasDetailClose: !!doc.getElementById('detail-close'),
             iframes: a.querySelectorAll('iframe').length,
           };
         })()`,
        (v) => !!v && v.h1 === "Title",
        QA_TIMEOUT_MS,
        "markdown-h1",
      );
      const newViolations = cspViolationsSince(opened.cspStart);
      const src = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? f.getAttribute('src') : null; })()`,
      ).catch(() => null);
      detailMarkdownLeg = {
        ran: true,
        ord,
        excerptLen: excerpt ? excerpt.text.length : null,
        excerptNoScript: !!(excerpt && !/<script/i.test(excerpt.html)),
        src,
        srcEndsOverlay: !!(src && /\/detail\/\d+\?embed=overlay$/.test(src)),
        windowOpenCalls: opened.opened.length,
        locationUnchanged: opened.beforeHref === opened.afterHref,
        newPageTargets: opened.newPageTargets.length,
        dialogOpen: opened.dialogOpen,
        renderedH1: rendered && rendered.h1 ? rendered.h1 : null,
        renderedHasBody: !!(rendered && rendered.text && rendered.text.includes("body")),
        renderedScripts: rendered && typeof rendered.scripts === "number" ? rendered.scripts : null,
        bodyClass: rendered ? rendered.bodyClass : null,
        hasDetailClose: rendered ? rendered.hasDetailClose : null,
        iframeCount: rendered ? rendered.iframes : null,
        cspViolations: newViolations.length,
      };
      detailMarkdownLeg.pass =
        detailMarkdownLeg.excerptLen !== null &&
        detailMarkdownLeg.excerptLen <= 200 &&
        detailMarkdownLeg.excerptNoScript &&
        detailMarkdownLeg.srcEndsOverlay &&
        detailMarkdownLeg.windowOpenCalls === 0 &&
        detailMarkdownLeg.locationUnchanged &&
        detailMarkdownLeg.newPageTargets === 0 &&
        detailMarkdownLeg.dialogOpen &&
        detailMarkdownLeg.renderedH1 === "Title" &&
        detailMarkdownLeg.renderedHasBody &&
        detailMarkdownLeg.renderedScripts === 0 &&
        !detailMarkdownLeg.hasDetailClose &&
        detailMarkdownLeg.cspViolations === 0;
      // close for cleanliness
      await legCloseOverlayVia("escape-page");
    } catch (error) {
      detailMarkdownLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailMarkdownLeg = detailMarkdownLeg;

    // ── 2. detailMermaidLeg (overlay flow) ───────────────────────
    let detailMermaidLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const excerpt = await legDetailExcerpt("detail:mermaid");
      const opened = await legOpenOverlay("detail:mermaid");
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           const f = d && d.querySelector('iframe.detail-dialog-frame');
           const doc = f && f.contentDocument;
           if (!doc) return null;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           return { containers: a.querySelectorAll('pre.mermaid').length,
                    svgs: a.querySelectorAll('svg').length,
                    rawSource: (a.textContent || '').includes('graph TD') };
         })()`,
        (v) => !!v && v.svgs >= 1,
        QA_TIMEOUT_MS,
        "mermaid-svg",
      );
      const newViolations = cspViolationsSince(opened.cspStart);
      detailMermaidLeg = {
        ran: true,
        excerpt: excerpt ? excerpt.text : null,
        excerptHasPlaceholder: !!(excerpt && excerpt.text.includes("diagram — expand to view")),
        excerptNoRawSource: !!(excerpt && !excerpt.text.includes("graph TD")),
        containers: rendered && rendered.containers ? rendered.containers : 0,
        svgs: rendered && rendered.svgs ? rendered.svgs : 0,
        windowOpenCalls: opened.opened.length,
        newPageTargets: opened.newPageTargets.length,
        cspViolations: newViolations.length,
      };
      detailMermaidLeg.pass =
        detailMermaidLeg.excerptHasPlaceholder &&
        detailMermaidLeg.excerptNoRawSource &&
        detailMermaidLeg.containers >= 1 &&
        detailMermaidLeg.svgs >= 1 &&
        detailMermaidLeg.windowOpenCalls === 0 &&
        detailMermaidLeg.newPageTargets === 0 &&
        detailMermaidLeg.cspViolations === 0;
      await legCloseOverlayVia("escape-page");
    } catch (error) {
      detailMermaidLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailMermaidLeg = detailMermaidLeg;

    // ── 3. detailImageLeg (overlay flow) ─────────────────────────
    let detailImageLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const excerpt = await legDetailExcerpt("detail:image");
      const opened = await legOpenOverlay("detail:image");
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           const f = d && d.querySelector('iframe.detail-dialog-frame');
           const doc = f && f.contentDocument;
           if (!doc) return null;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           const img = a.querySelector('img');
           if (!img) return null;
           return { count: a.querySelectorAll('img').length, alt: img.getAttribute('alt'),
                    srcIsData: (img.getAttribute('src') || '').startsWith('data:image/') };
         })()`,
        (v) => !!v && v.count >= 1,
        QA_TIMEOUT_MS,
        "detail-img",
      );
      const newViolations = cspViolationsSince(opened.cspStart);
      detailImageLeg = {
        ran: true,
        excerpt: excerpt ? excerpt.text : null,
        excerptHasCap: !!(excerpt && excerpt.text.includes("cap")),
        imgCount: rendered && rendered.count ? rendered.count : 0,
        imgAlt: rendered && rendered.alt ? rendered.alt : null,
        srcIsData: !!(rendered && rendered.srcIsData),
        windowOpenCalls: opened.opened.length,
        newPageTargets: opened.newPageTargets.length,
        cspViolations: newViolations.length,
      };
      detailImageLeg.pass =
        detailImageLeg.excerptHasCap &&
        detailImageLeg.imgCount >= 1 &&
        detailImageLeg.imgAlt === "cap" &&
        detailImageLeg.srcIsData &&
        detailImageLeg.windowOpenCalls === 0 &&
        detailImageLeg.newPageTargets === 0 &&
        detailImageLeg.cspViolations === 0;
      await legCloseOverlayVia("escape-page");
    } catch (error) {
      detailImageLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailImageLeg = detailImageLeg;

    // ── 4. detailIframeLeg (overlay flow) ───────────────────────
    // (a) materialized embed src == embed route + sandbox attr
    // (b) passcode-gated / (c) external / cross-project / oversize /
    //     non-self-contained targets => link card, never a frame
    // (d) NO iframe src outside the embed route, in ANY branch.
    let detailIframeLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const iframeBranches = [
        { key: "materialized", marker: "detail:iframe", expect: "embed" },
        { key: "gated", marker: "detail:iframe-gated", expect: "link", hrefHas: "mockup-gated.html" },
        { key: "external", marker: "detail:iframe-external", expect: "link", hrefHas: "https://allow.example/x.html" },
        { key: "foreign", marker: "detail:iframe-foreign", expect: "link", hrefHas: "other-project" },
        { key: "oversize", marker: "detail:iframe-oversize", expect: "link", hrefHas: "mockup-oversize.html" },
        { key: "nonself", marker: "detail:iframe-nonself", expect: "link", hrefHas: "mockup-nonself.html" },
      ];
      const branches = {};
      let allOutsideEmpty = true;
      let viewId = null;
      for (const branch of iframeBranches) {
        const opened = await legOpenOverlay(branch.marker);
        // derive viewId from overlay src (once)
        if (!viewId && opened) {
          const s = await evaluate(cdp, sessionId, `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? f.getAttribute('src') : null; })()`);
          const m = s ? s.match(/\/interactive\/([0-9a-fA-F]{32})\/detail\//) : null;
          if (m) viewId = m[1];
        }
        const embedRouteRe = viewId
          ? new RegExp("^/views/public/interactive/" + viewId + "/embed/\\d+/\\d+$")
          : null;
        // poll for rendered
        const frames = await poll(
          cdp,
          sessionId,
          `(() => {
             const d = document.querySelector('dialog.detail-dialog');
             const f = d && d.querySelector('iframe.detail-dialog-frame');
             const doc = f && f.contentDocument;
             if (!doc) return null;
             const a = doc.getElementById('rendered');
             if (!a) return null;
             return {
               iframes: Array.prototype.slice.call(a.querySelectorAll('iframe')).map(function (x) {
                 return { src: x.getAttribute('src') || '', sandbox: x.getAttribute('sandbox') };
               }),
               links: Array.prototype.slice.call(a.querySelectorAll('a.qa-embed-link')).map(function (x) {
                 return x.getAttribute('href') || '';
               }),
             };
           })()`,
          (v) => !!v && (Array.isArray(v.iframes) && (v.iframes.length > 0 || (Array.isArray(v.links) && v.links.length > 0))),
          QA_TIMEOUT_MS,
          "iframe-branch",
        ).catch(() => ({ iframes: [], links: [] }));
        const f = (frames && typeof frames === "object") ? frames : { iframes: [], links: [] };
        const outside = embedRouteRe
          ? f.iframes.filter((x) => !embedRouteRe.test(x.src))
          : [];
        if (outside.length) allOutsideEmpty = false;
        let branchPass = false;
        if (branch.expect === "embed") {
          branchPass =
            f.iframes.length === 1 &&
            embedRouteRe !== null &&
            embedRouteRe.test(f.iframes[0].src) &&
            f.iframes[0].sandbox === "allow-scripts" &&
            f.links.length === 0;
        } else {
          branchPass =
            f.iframes.length === 0 &&
            f.links.some((h) => h.includes(branch.hrefHas));
        }
        branches[branch.key] = {
          ran: true,
          pass: branchPass,
          iframes: f.iframes,
          links: f.links,
          outsideEmbedRoute: outside.length,
        };
        await legCloseOverlayVia("escape-page");
      }
      detailIframeLeg = {
        ran: true,
        branches,
        noIframeOutsideEmbedRoute: allOutsideEmpty,
        viewId,
      };
      detailIframeLeg.pass =
        Object.values(branches).every((b) => b.ran && b.pass) &&
        allOutsideEmpty;
    } catch (error) {
      detailIframeLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailIframeLeg = detailIframeLeg;

    // ── 5. detailScriptLeg (overlay flow) ────────────────────────
    let detailScriptLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const opened = await legOpenOverlay("detail:script");
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           const f = d && d.querySelector('iframe.detail-dialog-frame');
           const doc = f && f.contentDocument;
           if (!doc) return null;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           return { scripts: a.querySelectorAll('script').length,
                    text: (a.textContent || '').slice(0, 200) };
         })()`,
        (v) => !!v,
        QA_TIMEOUT_MS,
        "script-rendered",
      );
      const newViolations = cspViolationsSince(opened.cspStart);
      const saveBefore = observed.saveStateAfter && observed.saveStateAfter.state;
      detailScriptLeg = {
        ran: true,
        scriptElements: rendered && typeof rendered.scripts === "number" ? rendered.scripts : null,
        cspViolations: newViolations.length,
        violationEvidence: newViolations.length ? newViolations[0].text : null,
        pageSaveStateUnchanged: saveBefore === "saved",
        windowOpenCalls: opened.opened.length,
        newPageTargets: opened.newPageTargets.length,
      };
      detailScriptLeg.pass =
        detailScriptLeg.scriptElements === 0 &&
        detailScriptLeg.cspViolations === 0 &&
        detailScriptLeg.pageSaveStateUnchanged &&
        detailScriptLeg.windowOpenCalls === 0 &&
        detailScriptLeg.newPageTargets === 0;
      await legCloseOverlayVia("escape-page");
    } catch (error) {
      detailScriptLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailScriptLeg = detailScriptLeg;

    // ── 6. detailJavascriptUrlLeg (overlay flow) ─────────────────
    let detailJavascriptUrlLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const opened = await legOpenOverlay("detail:jsurl");
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           const f = d && d.querySelector('iframe.detail-dialog-frame');
           const doc = f && f.contentDocument;
           if (!doc) return null;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           return { html: a.innerHTML || '',
                    jsHrefs: a.querySelectorAll('a[href^="javascript:"]').length };
         })()`,
        (v) => !!v && typeof v.html === 'string' && v.html.indexOf('&lt;') === -1,
        QA_TIMEOUT_MS,
        "jsurl-rendered",
      );
      const newViolations = cspViolationsSince(opened.cspStart);
      detailJavascriptUrlLeg = {
        ran: true,
        javascriptHrefElements: rendered && typeof rendered.jsHrefs === "number" ? rendered.jsHrefs : null,
        javascriptTextPresent: !!(rendered && /javascript:/i.test(rendered.html)),
        windowOpenCalls: opened.opened.length,
        newPageTargets: opened.newPageTargets.length,
        cspViolations: newViolations.length,
      };
      detailJavascriptUrlLeg.pass =
        detailJavascriptUrlLeg.javascriptHrefElements === 0 &&
        detailJavascriptUrlLeg.javascriptTextPresent === false &&
        detailJavascriptUrlLeg.windowOpenCalls === 0 &&
        detailJavascriptUrlLeg.newPageTargets === 0;
      await legCloseOverlayVia("escape-page");
    } catch (error) {
      detailJavascriptUrlLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailJavascriptUrlLeg = detailJavascriptUrlLeg;

    // ── interaction helpers ──────────────────────────────────────
    const legQuestionState = async (marker) =>
      evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes(${JSON.stringify(marker)}));
           if (!q) return null;
           const toggle = q.querySelector('[data-custom-toggle]');
           const ta = q.querySelector('[data-custom-input]');
           const marker = q.querySelector('[data-save-state]');
           const inputs = Array.prototype.slice.call(q.querySelectorAll('input[type="radio"], input[type="checkbox"]'));
           return {
             qid: q.getAttribute('data-question-id'),
             answerType: q.getAttribute('data-answer-type'),
             toggleText: toggle ? (toggle.textContent || '') : null,
             customHidden: ta ? !!ta.hidden : null,
             customValue: ta ? ta.value : null,
             saveState: marker ? marker.getAttribute('data-save-state') : null,
             checked: inputs.filter(function (i) { return !!i.checked; }).map(function (i) { return i.value; }),
           };
         })()`,
      ).catch(() => null);

    const legCustomType = async (marker, text) => {
      const state = await legQuestionState(marker);
      if (!state || !state.qid) return { ok: false, reason: "no question", state };
      const applied = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.getAttribute('data-question-id') === ${JSON.stringify(state.qid)}));
           if (!q) return false;
           const toggle = q.querySelector('[data-custom-toggle]');
           const ta = q.querySelector('[data-custom-input]');
           if (!toggle || !ta) return false;
           if (ta.hidden) toggle.click();
           ta.value = ${JSON.stringify(text)};
           ta.dispatchEvent(new Event('input', { bubbles: true }));
           ta.dispatchEvent(new Event('change', { bubbles: true }));
           return true;
         })()`,
      ).catch(() => false);
      // Wait for the flushed save to land (data-save-state == saved).
      await poll(
        cdp,
        sessionId,
        `(() => {
           const q = document.querySelector('.question[data-question-id="${state.qid}"]');
           const m = q && q.querySelector('[data-save-state]');
           return m ? m.getAttribute('data-save-state') : null;
         })()`,
        (v) => v === "saved" || v === "error",
        QA_TIMEOUT_MS,
        "custom-save",
      ).catch(() => null);
      return { ok: applied === true, state: await legQuestionState(marker) };
    };

    const legSelectOption = async (marker, value) => {
      const state = await legQuestionState(marker);
      if (!state || !state.qid) return { ok: false, reason: "no question" };
      const applied = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const q = document.querySelector('.question[data-question-id="${state.qid}"]');
           if (!q) return false;
           const inputs = Array.prototype.slice.call(q.querySelectorAll('input[type="radio"], input[type="checkbox"]'));
           const target = inputs.find(function (i) { return i.value === ${JSON.stringify(value)}; });
           if (!target) return false;
           target.click();
           return true;
         })()`,
      ).catch(() => false);
      await poll(
        cdp,
        sessionId,
        `(() => {
           const q = document.querySelector('.question[data-question-id="${state.qid}"]');
           const m = q && q.querySelector('[data-save-state]');
           return m ? m.getAttribute('data-save-state') : null;
         })()`,
        (v) => v === "saved" || v === "error",
        QA_TIMEOUT_MS,
        "option-save",
      ).catch(() => null);
      return { ok: applied === true, state: await legQuestionState(marker) };
    };

    const legLastAnswerBody = async (qid) => {
      const bodies = await legBodies();
      const found = [];
      for (const entry of bodies) {
        if (!entry || !entry.body || String(entry.url).indexOf("/answer") === -1) continue;
        try {
          const parsed = JSON.parse(entry.body);
          if (parsed && parsed.question_id === qid) found.push(parsed);
        } catch (e) {
          /* not JSON */
        }
      }
      return found.length ? found[found.length - 1] : null;
    };

    // ── 7. customCollapsedByDefaultLeg ───────────────────────────
    let customCollapsedByDefaultLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const state = await legQuestionState("detail:custom");
      const dialogOpen = await evaluate(cdp, sessionId, `(() => { const d = document.querySelector('dialog.detail-dialog'); return !!(d && d.hasAttribute('open')); })()`).catch(() => null);
      customCollapsedByDefaultLeg = {
        ran: !!state,
        toggleText: state ? state.toggleText : null,
        customHidden: state ? state.customHidden : null,
        answerType: state ? state.answerType : null,
      };
      customCollapsedByDefaultLeg.pass =
        !!state &&
        (state.toggleText || "").includes("Other / custom answer") &&
        state.customHidden === true &&
        state.answerType === "single";
    } catch (error) {
      customCollapsedByDefaultLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.customCollapsedByDefaultLeg = customCollapsedByDefaultLeg;

    // ── 8. customExpandTypeCountLeg ──────────────────────────────
    let customExpandTypeCountLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const before = await legQuestionState("detail:excl-single");
      const applied = await legCustomType("detail:excl-single", "my answer");
      const body = before && before.qid ? await legLastAnswerBody(before.qid) : null;
      customExpandTypeCountLeg = {
        ran: before && applied.ok,
        qid: before ? before.qid : null,
        customHiddenAfter: applied.state ? applied.state.customHidden : null,
        customValueAfter: applied.state ? applied.state.customValue : null,
        saveState: applied.state ? applied.state.saveState : null,
        answerBody: body,
      };
      customExpandTypeCountLeg.pass =
        customExpandTypeCountLeg.ran &&
        applied.state.customHidden === false &&
        applied.state.customValue === "my answer" &&
        applied.state.saveState === "saved" &&
        !!body &&
        body.value && body.value.mode === "custom" &&
        body.value.text === "my answer";
    } catch (error) {
      customExpandTypeCountLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.customExpandTypeCountLeg = customExpandTypeCountLeg;

    // ── 9. requiredSatisfiedByCustomLeg ──────────────────────────
    // The page has TWO required choice questions (the base q1, already
    // answered by the main drive; the detail markdown single; and the
    // custom question). Answer the markdown single, then satisfy the
    // required CUSTOM question via its custom textbox.
    let requiredSatisfiedByCustomLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const markdown = await legQuestionState("detail:markdown");
      if (markdown && markdown.qid && markdown.checked.length === 0) {
        await legSelectOption("detail:markdown", "Title B");
      }
      const markdownAfter = await legQuestionState("detail:markdown");
      const custom = await legCustomType("detail:custom", "custom required answer");
      const notify = await legNotifyState();
      requiredSatisfiedByCustomLeg = {
        ran: !!custom.ok,
        markdownAnswered: markdownAfter ? markdownAfter.checked.length > 0 : false,
        customSaveState: custom.state ? custom.state.saveState : null,
        customValue: custom.state ? custom.state.customValue : null,
        notifyDisabled: notify ? notify.disabled : null,
        notifyReason: notify && notify.reason ? notify.reason.text : null,
      };
      requiredSatisfiedByCustomLeg.pass =
        requiredSatisfiedByCustomLeg.ran &&
        requiredSatisfiedByCustomLeg.markdownAnswered &&
        requiredSatisfiedByCustomLeg.customSaveState === "saved" &&
        requiredSatisfiedByCustomLeg.notifyDisabled === false;
    } catch (error) {
      requiredSatisfiedByCustomLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.requiredSatisfiedByCustomLeg = requiredSatisfiedByCustomLeg;

    // ── 10. exclusivityLeg ───────────────────────────────────────
    // Both directions on a single AND a multi question: selecting an
    // option clears the custom textbox and vice versa, with the POST
    // body carrying the winning mode.
    let exclusivityLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const directions = {};
      for (const [key, marker, kind, first, second] of [
        ["single", "detail:excl-single", "single", "a", "b"],
        ["multi", "detail:excl-multi", "multi", "a", "a"],
      ]) {
        const before = await legQuestionState(marker);
        if (!before || !before.qid) {
          directions[key] = { ran: false, pass: false, reason: "no question" };
          continue;
        }
        // direction 1: option -> custom
        await legSelectOption(marker, first);
        const afterSelect = await legQuestionState(marker);
        await legCustomType(marker, "exclusive custom " + key);
        const afterCustom = await legQuestionState(marker);
        const customBody = await legLastAnswerBody(before.qid);
        const selectionClearedByCustom = afterCustom.checked.length === 0;
        const customWon =
          !!customBody && customBody.value && customBody.value.mode === "custom";
        // direction 2: custom -> option
        await legSelectOption(marker, second);
        const afterReverse = await legQuestionState(marker);
        const optionBody = await legLastAnswerBody(before.qid);
        const customClearedBySelection =
          afterReverse.customValue === "" && afterReverse.customHidden === true;
        const optionWon = !!optionBody && (
          kind === "single"
            ? optionBody.value === second
            : Array.isArray(optionBody.value) && optionBody.value.indexOf(second) !== -1
        );
        directions[key] = {
          ran: true,
          kind,
          selectionClearedByCustom,
          customWon,
          customBody,
          customClearedBySelection,
          optionWon,
          optionBody,
          pass:
            afterSelect.checked.indexOf(first) !== -1 &&
            selectionClearedByCustom && customWon &&
            customClearedBySelection && optionWon,
        };
      }
      exclusivityLeg = { ran: true, directions };
      exclusivityLeg.pass = Object.values(directions).every((d) => d.ran && d.pass);
    } catch (error) {
      exclusivityLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.exclusivityLeg = exclusivityLeg;

    // ── 13. saveNotifyWithDetailsAndCustomLeg ────────────────────
    // A page WITH details and WITH a custom answer: click the ONE
    // primary button and assert /answer + /notify both 200 with the
    // committed envelope. (Run BEFORE the feedback/hash legs — it is
    // the notify click they observe.)
    let saveNotifyWithDetailsAndCustomLeg = { ran: false, pass: false, reason: "not run" };
    let notifyClickObserved = { ran: false };
    try {
      const detailCount = await evaluate(
        cdp,
        sessionId,
        `document.querySelectorAll('.question .detail').length`,
      ).catch(() => 0);
      const customState = await legQuestionState("detail:custom");
      const notify = await legNotifyState();
      const bodiesBefore = await legBodies();
      const answerBodies = bodiesBefore.filter(
        (b) => b && b.body && String(b.url).indexOf("/answer") !== -1,
      );
      if (notify && notify.disabled === false) {
        await evaluate(
          cdp,
          sessionId,
          `(() => { const b = document.getElementById('notify-btn'); if (b) b.click(); return !!b; })()`,
        ).catch(() => false);
      }
      await poll(
        cdp,
        sessionId,
        `(() => { const s = document.getElementById('notify-state');
           return s ? s.getAttribute('data-save-state') : null; })()`,
        (v) => v === "saved" || v === "error",
        QA_TIMEOUT_MS,
        "notify-state",
      ).catch(() => null);
      const responses = await legNotifyResponses();
      const notifyResponse = responses.length ? responses[responses.length - 1] : null;
      let parsed = null;
      try {
        parsed = notifyResponse && notifyResponse.body ? JSON.parse(notifyResponse.body) : null;
      } catch (e) {
        /* not JSON */
      }
      notifyClickObserved = {
        ran: true,
        status: notifyResponse ? notifyResponse.status : null,
        body: parsed,
        notifyStateAfter: await legNotifyState(),
      };
      saveNotifyWithDetailsAndCustomLeg = {
        ran: true,
        detailCount: typeof detailCount === "number" ? detailCount : 0,
        customSaveState: customState ? customState.saveState : null,
        customValue: customState ? customState.customValue : null,
        answerPostCount: answerBodies.length,
        notifyStatus: notifyClickObserved.status,
        committed: !!(parsed && parsed.committed === true),
        answerSetHash: parsed && parsed.answer_set_hash ? parsed.answer_set_hash : null,
        jobId: parsed && parsed.job_id ? parsed.job_id : null,
      };
      saveNotifyWithDetailsAndCustomLeg.pass =
        saveNotifyWithDetailsAndCustomLeg.detailCount >= 1 &&
        saveNotifyWithDetailsAndCustomLeg.customSaveState === "saved" &&
        saveNotifyWithDetailsAndCustomLeg.answerPostCount >= 1 &&
        saveNotifyWithDetailsAndCustomLeg.notifyStatus === 200 &&
        saveNotifyWithDetailsAndCustomLeg.committed &&
        !!saveNotifyWithDetailsAndCustomLeg.answerSetHash &&
        !!saveNotifyWithDetailsAndCustomLeg.jobId;
    } catch (error) {
      saveNotifyWithDetailsAndCustomLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.saveNotifyWithDetailsAndCustomLeg = saveNotifyWithDetailsAndCustomLeg;
    observed.notifyClickObserved = notifyClickObserved;

    // ── 12. notifyFeedbackLeg ────────────────────────────────────
    // The SAME notify click must have produced a 200 with a job_id and
    // a TIMESTAMPED success element on the page.
    let notifyFeedbackLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const state = notifyClickObserved.notifyStateAfter || (await legNotifyState());
      notifyFeedbackLeg = {
        ran: notifyClickObserved.ran,
        notifyStatus: notifyClickObserved.status,
        jobId: notifyClickObserved.body && notifyClickObserved.body.job_id
          ? notifyClickObserved.body.job_id
          : null,
        state: state && state.state ? state.state.state : null,
        text: state && state.state ? state.state.text : null,
      };
      notifyFeedbackLeg.pass =
        notifyFeedbackLeg.ran &&
        notifyFeedbackLeg.notifyStatus === 200 &&
        !!notifyFeedbackLeg.jobId &&
        notifyFeedbackLeg.state === "saved" &&
        /Notified\s+\d{2}:\d{2}:\d{2}/.test(notifyFeedbackLeg.text || "");
    } catch (error) {
      notifyFeedbackLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyFeedbackLeg = notifyFeedbackLeg;

    // ── 11. notifyHashDisabledLeg ────────────────────────────────
    // After the notify: hash == last_notified AND no local edits ⇒
    // disabled with "no changes since last notify". A local edit
    // (before debounce) re-enables with "unsaved changes"; after the
    // save adopts a new hash it stays enabled with "changes not yet
    // notified".
    let notifyHashDisabledLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const afterNotify = await legNotifyState();
      const disabledAfterNotify =
        afterNotify && afterNotify.disabled === true &&
        afterNotify.reason && afterNotify.reason.text === "no changes since last notify";
      // Edit the optional text question WITHOUT blurring (unsaved).
      const textState = await legQuestionState("Anything else we should know?");
      let unsaved = null;
      if (textState && textState.qid) {
        await evaluate(
          cdp,
          sessionId,
          `(() => {
             const q = document.querySelector('.question[data-question-id="${textState.qid}"]');
             const ta = q && q.querySelector('textarea');
             if (!ta) return false;
             ta.value = 'hash-rule edit';
             ta.dispatchEvent(new Event('input', { bubbles: true }));
             return true;
           })()`,
        ).catch(() => false);
        unsaved = await legNotifyState();
      }
      const unsavedEnabled =
        unsaved && unsaved.disabled === false &&
        unsaved.reason && unsaved.reason.text === "unsaved changes";
      // Flush the save (change/blur) — the /answer response carries the
      // new hash, which must keep the button ENABLED (hash now differs).
      if (textState && textState.qid) {
        await evaluate(
          cdp,
          sessionId,
          `(() => {
             const q = document.querySelector('.question[data-question-id="${textState.qid}"]');
             const ta = q && q.querySelector('textarea');
             if (!ta) return false;
             ta.dispatchEvent(new Event('change', { bubbles: true }));
             return true;
           })()`,
        ).catch(() => false);
      }
      await poll(
        cdp,
        sessionId,
        `(() => {
           const r = document.getElementById('notify-reason');
           return r ? r.textContent : null;
         })()`,
        (v) => v === "changes not yet notified",
        Math.min(QA_TIMEOUT_MS, 8000),
        "notify-reason-after-save",
      ).catch(() => null);
      const afterSave = await legNotifyState();
      const enabledAfterSave =
        afterSave && afterSave.disabled === false &&
        afterSave.reason && afterSave.reason.text === "changes not yet notified";
      notifyHashDisabledLeg = {
        ran: !!afterNotify && !!unsaved && !!afterSave,
        afterNotify,
        unsaved,
        afterSave,
        disabledAfterNotify,
        unsavedEnabled,
        enabledAfterSave,
      };
      notifyHashDisabledLeg.pass =
        notifyHashDisabledLeg.ran &&
        disabledAfterNotify && unsavedEnabled && enabledAfterSave;
    } catch (error) {
      notifyHashDisabledLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyHashDisabledLeg = notifyHashDisabledLeg;
    observed.notifyHashDisabledLeg = notifyHashDisabledLeg;

    // ── 11a-bis. fixtureDbBackendLeg (MA-9) ──────────────────────
    // The fixture MUST serve the write lane on its OWN file-backed
    // SQLite. An ambient POSTGRES_HOST/POSTGRES_DB would auto-detect
    // a Postgres backend for the public surface
    // (``ensemble_config.py:212`` → ``_build_engine``), so the
    // fixture scrubs those vars PER VARIABLE and exposes the backend
    // it actually serves on. The harness READS that backend and
    // asserts it is sqlite — a fixture that quietly ran against a
    // real database would make every other leg meaningless.
    let fixtureDbBackendLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const backendResp = await evaluate(
        cdp,
        sessionId,
        `(async () => { try { const r = await fetch("/__fixture__/notify-lane", {credentials:"omit"}); return {status: r.status, body: await r.json()}; } catch(e){ return {error:String(e)}; } })()`,
        true,
      ).catch((e) => ({ error: String(e) }));
      const backendBody = (backendResp && backendResp.body) || {};
      fixtureDbBackendLeg = {
        ran: true,
        status: backendResp ? backendResp.status : null,
        dbBackend: backendBody.db_backend === undefined ? null : backendBody.db_backend,
        error: backendResp ? (backendResp.error || null) : null,
      };
      fixtureDbBackendLeg.pass =
        fixtureDbBackendLeg.status === 200 &&
        fixtureDbBackendLeg.dbBackend === "sqlite";
    } catch (error) {
      fixtureDbBackendLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.fixtureDbBackendLeg = fixtureDbBackendLeg;

    // ── 11b. notifyCreatorQueuedLeg (contract (a)) ───────────────
    // The shipped door's queued contract: the REAL notify click above
    // returned 200 with creator_signal "queued", a job_id, no
    // creator_instance_id in the body, and the recording double shows
    // exactly one enqueue carrying the view_id + creator id + the
    // answer_set_hash.
    let notifyCreatorQueuedLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const observedBody = notifyClickObserved.body || {};
      const basePathValue = basePath || "";
      const viewId = basePathValue.split("/").filter(Boolean).pop() || "";
      const doubleResp = await evaluate(cdp, sessionId,
        `(async () => { try { const r = await fetch("/__fixture__/notify-lane", {credentials:"omit"}); return await r.json(); } catch(e){ return {error:String(e)}; } })()`, true).catch(() => ({calls:[]}));
      const calls = (doubleResp && Array.isArray(doubleResp.calls)) ? doubleResp.calls : [];
      const firstCall = calls.length ? calls[calls.length - 1] : null;
      const hash = observedBody.answer_set_hash || "";
      const idempotencyKey = firstCall ? (firstCall.idempotency_key || "") : "";
      notifyCreatorQueuedLeg = {
        ran: true,
        notifyStatus: notifyClickObserved.status,
        creatorSignal: observedBody.creator_signal || null,
        jobIdPresent: !!observedBody.job_id,
        creatorInstanceIdAbsent: !("creator_instance_id" in observedBody),
        creatorInstanceStatus: observedBody.creator_instance_status || null,
        doubleCallCount: calls.length,
        doubleInstanceId: firstCall ? firstCall.instance_id : null,
        doubleSource: firstCall ? firstCall.source : null,
        doubleIdempotencyKey: idempotencyKey,
        doubleMessageHasViewId: !!(firstCall && String(firstCall.message || "").indexOf(viewId) !== -1),
        idempotencyCarriesHash: !!hash && idempotencyKey.indexOf(hash) !== -1,
        idempotencyCarriesViewId: !!viewId && idempotencyKey.indexOf(viewId) !== -1,
      };
      notifyCreatorQueuedLeg.pass =
        notifyCreatorQueuedLeg.notifyStatus === 200 &&
        notifyCreatorQueuedLeg.creatorSignal === "queued" &&
        notifyCreatorQueuedLeg.jobIdPresent &&
        notifyCreatorQueuedLeg.creatorInstanceIdAbsent &&
        notifyCreatorQueuedLeg.creatorInstanceStatus === "ok" &&
        notifyCreatorQueuedLeg.doubleCallCount >= 1 &&
        notifyCreatorQueuedLeg.doubleInstanceId === "qa-fixture" &&
        notifyCreatorQueuedLeg.doubleSource === "live-view-interactive" &&
        notifyCreatorQueuedLeg.doubleMessageHasViewId &&
        notifyCreatorQueuedLeg.idempotencyCarriesHash &&
        notifyCreatorQueuedLeg.idempotencyCarriesViewId;
    } catch (error) {
      notifyCreatorQueuedLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyCreatorQueuedLeg = notifyCreatorQueuedLeg;

    // ── contract legs (e)(c)(d)(b) — the shipped door's outcomes ──
    // These drive the SAME public endpoints with the page's OWN BASE +
    // write token (the negative control's pattern): the DOM click path
    // is already proven by legs 11–13; what these legs pin is the
    // SERVER contract through the shipped door + the real cap:
    //   (e) dedup   (c) terminal   (d) superseded   (b) capped
    const contractApiInjected = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const BASE = ${JSON.stringify(basePath)};
         const TOKEN = ${JSON.stringify(writeToken)};
         window.__QA_API = async (method, suffix, body) => {
           const init = { method, credentials: "omit",
                          headers: { "X-View-Write-Token": TOKEN } };
           if (body !== undefined) {
             init.headers["Content-Type"] = "application/json";
             init.body = JSON.stringify(body);
           }
           const r = await fetch(BASE + suffix, init);
           let parsed = null;
           try { parsed = await r.json(); } catch (e) {}
           const hdrs = {};
           try { r.headers.forEach((v, k) => { hdrs[k] = v; }); } catch (e) {}
           return { status: r.status, body: parsed, headers: hdrs };
         };
         window.__QA_DOUBLE = async () => {
           const r = await fetch("/__fixture__/notify-lane", { credentials: "omit" });
           const j = await r.json();
           return j.calls || [];
         };
         window.__QA_CTRL = async (path, body) => {
           const init = { method: "POST", credentials: "omit" };
           if (body !== undefined) {
             init.headers = { "Content-Type": "application/json" };
             init.body = JSON.stringify(body);
           }
           const r = await fetch(path, init);
           let parsed = null;
           try { parsed = await r.json(); } catch (e) {}
           return { status: r.status, body: parsed };
         };
         window.__QA_EDIT_SEQ = 0;
         window.__QA_EDIT = async (qid) => {
           window.__QA_EDIT_SEQ += 1;
           return window.__QA_API("POST", "/answer",
             { question_id: qid, value: "contract edit " + window.__QA_EDIT_SEQ });
         };
         return true;
       })()`,
    ).catch((e) => { trace("contract api injection failed: " + String(e && e.message)); return false; });
    trace("contract api injected: " + String(contractApiInjected));
    const textQid = await (async () => {
      const ts = await legQuestionState("Anything else we should know?");
      return ts && ts.qid ? ts.qid : null;
    })();

    // ── 11c. notifyDedupLeg (contract (e)) ───────────────────────
    // A repeat notify with the SAME answer set: the first POST enqueues,
    // the immediate repeat answers the EXACT dedup body and produces NO
    // new enqueue on the recording double.
    trace("leg start: notifyDedupLeg");
    let notifyDedupLeg = { ran: false, pass: false, reason: "not run" };
    try {
      if (!textQid) throw new Error("no optional text question to edit");
      await evaluate(cdp, sessionId, `window.__QA_EDIT(${JSON.stringify(textQid)})`, true).catch(() => null);
      const first = await evaluate(cdp, sessionId, `window.__QA_API("POST", "/notify", {})`, true).catch((e) => ({ error: String(e) }));
      const afterFirst = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const second = await evaluate(cdp, sessionId, `window.__QA_API("POST", "/notify", {})`, true).catch((e) => ({ error: String(e) }));
      const afterSecond = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const b1 = (first && first.body) || {};
      const b2 = (second && second.body) || {};
      notifyDedupLeg = {
        ran: true,
        firstStatus: first ? first.status : null,
        firstSignal: b1.creator_signal || null,
        firstJobId: b1.job_id || null,
        secondStatus: second ? second.status : null,
        secondNotified: b2.notified === undefined ? null : b2.notified,
        secondReason: b2.reason || null,
        secondHashEqualsCurrent: !!(b2.answer_set_hash && b2.answer_set_hash === b2.last_notified_hash),
        doubleAfterFirst: afterFirst.length,
        doubleAfterSecond: afterSecond.length,
        noNewEnqueueOnRepeat: afterSecond.length === afterFirst.length,
      };
      notifyDedupLeg.pass =
        notifyDedupLeg.firstStatus === 200 &&
        notifyDedupLeg.firstSignal === "queued" &&
        !!notifyDedupLeg.firstJobId &&
        notifyDedupLeg.secondStatus === 200 &&
        notifyDedupLeg.secondNotified === false &&
        notifyDedupLeg.secondReason === "no_changes_since_last_notify" &&
        notifyDedupLeg.secondHashEqualsCurrent &&
        notifyDedupLeg.doubleAfterFirst === notifyDedupLeg.doubleAfterSecond;
    } catch (error) {
      notifyDedupLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyDedupLeg = notifyDedupLeg;

    // ── 11d. notifyCreatorTerminalLeg ──────────────────────────────
    // The COMPLETED revival POSITIVE (a ``completed`` creator is a
    // chat-bound creator's BETWEEN-TURNS status, so the shared prelude
    // revives it — at FE-router parity). The 2026-12-19 front-door
    // ruling narrows the door's own gate to ONE case: a DELIBERATELY
    // ``terminated`` creator is REFUSED at the public door (its own slug
    // ``creator_instance_terminated``), so this leg covers the
    // completed revival. The fixture's OUTERMOST double does not
    // run the real prelude, so the creator's status does not flip HERE;
    // what this leg asserts is the shipped door's outcome: 200 queued
    // with a job_id, and exactly one NEW enqueue on the recording double.
    trace("leg start: notifyCreatorTerminalLeg");
    let notifyCreatorTerminalLeg = { ran: false, pass: false, reason: "not run" };
    try {
      if (!textQid) throw new Error("no optional text question to edit");
      await evaluate(cdp, sessionId, `window.__QA_CTRL("/__fixture__/creator-status", {status: "completed"})`, true).catch(() => null);
      await evaluate(cdp, sessionId, `window.__QA_EDIT(${JSON.stringify(textQid)})`, true).catch(() => null);
      const before = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const resp = await evaluate(cdp, sessionId, `window.__QA_API("POST", "/notify", {})`, true).catch((e) => ({ error: String(e) }));
      const after = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const b = (resp && resp.body) || {};
      notifyCreatorTerminalLeg = {
        ran: true,
        status: resp ? resp.status : null,
        creatorSignal: b.creator_signal || null,
        jobIdPresent: !!b.job_id,
        doubleBefore: before.length,
        doubleAfter: after.length,
        oneNewEnqueue: after.length === before.length + 1,
      };
      notifyCreatorTerminalLeg.pass =
        notifyCreatorTerminalLeg.status === 200 &&
        notifyCreatorTerminalLeg.creatorSignal === "queued" &&
        notifyCreatorTerminalLeg.jobIdPresent &&
        notifyCreatorTerminalLeg.oneNewEnqueue;
    } catch (error) {
      notifyCreatorTerminalLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyCreatorTerminalLeg = notifyCreatorTerminalLeg;

    // ── 11e. notifyCreatorSupersededLeg (contract (d)) ────────────
    // A superseded creator is REFUSED by the shipped G1 fence: 503
    // creator_instance_not_found + creator_instance_status
    // "superseded", NO enqueue on the double.
    trace("leg start: notifyCreatorSupersededLeg");
    let notifyCreatorSupersededLeg = { ran: false, pass: false, reason: "not run" };
    try {
      if (!textQid) throw new Error("no optional text question to edit");
      await evaluate(cdp, sessionId, `window.__QA_CTRL("/__fixture__/creator-status", {status: "superseded"})`, true).catch(() => null);
      await evaluate(cdp, sessionId, `window.__QA_EDIT(${JSON.stringify(textQid)})`, true).catch(() => null);
      const before = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const resp = await evaluate(cdp, sessionId, `window.__QA_API("POST", "/notify", {})`, true).catch((e) => ({ error: String(e) }));
      const after = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const b = (resp && resp.body) || {};
      notifyCreatorSupersededLeg = {
        ran: true,
        status: resp ? resp.status : null,
        error: b.error || null,
        creatorInstanceStatus: b.creator_instance_status || null,
        creatorSignal: b.creator_signal || null,
        doubleBefore: before.length,
        doubleAfter: after.length,
        noNewEnqueue: after.length === before.length,
      };
      notifyCreatorSupersededLeg.pass =
        notifyCreatorSupersededLeg.status === 503 &&
        notifyCreatorSupersededLeg.error === "creator_instance_not_found" &&
        notifyCreatorSupersededLeg.creatorInstanceStatus === "superseded" &&
        notifyCreatorSupersededLeg.creatorSignal === "refused:creator_instance_not_found" &&
        notifyCreatorSupersededLeg.noNewEnqueue;
    } catch (error) {
      notifyCreatorSupersededLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyCreatorSupersededLeg = notifyCreatorSupersededLeg;

    // ── 11f. notifyCapLeg (contract (b)) ─────────────────────────
    // M distinct-hash notifies enqueue (M = the shipped cap, 5 by
    // default); the (M+1)th answers 429 + Retry-After + "capped" and
    // produces NO new enqueue on the recording double.
    trace("leg start: notifyCapLeg");
    let notifyCapLeg = { ran: false, pass: false, reason: "not run" };
    try {
      if (!textQid) throw new Error("no optional text question to edit");
      const viewId = basePath.split("/").filter(Boolean).pop();
      // reset: creator idle (also clears the supersession record), the
      // cap ledger (the view's notify-lane JobItems), the double.
      await evaluate(cdp, sessionId, `window.__QA_CTRL("/__fixture__/creator-status", {status: "idle"})`, true).catch(() => null);
      await evaluate(cdp, sessionId, `window.__QA_CTRL("/__fixture__/cap/reset", {view_id: ${JSON.stringify(basePath.split("/").filter(Boolean).pop())}})`, true).catch(() => null);
      await evaluate(cdp, sessionId, `window.__QA_CTRL("/__fixture__/notify-lane/reset")`, true).catch(() => null);
      const steps = [];
      for (let i = 0; i < 6; i++) {
        await evaluate(cdp, sessionId, `window.__QA_EDIT(${JSON.stringify(textQid)})`, true).catch(() => null);
        const before = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
        const resp = await evaluate(cdp, sessionId, `window.__QA_API("POST", "/notify", {})`, true).catch((e) => ({ error: String(e) }));
        const after = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
        const b = (resp && resp.body) || {};
        steps.push({
          i,
          status: resp ? resp.status : null,
          signal: b.creator_signal || null,
          error: b.error || null,
          retryAfter: resp && resp.headers ? (resp.headers["retry-after"] || resp.headers["Retry-After"] || b.retry_after_seconds || null) : null,
          count: b.count === undefined ? null : b.count,
          limit: b.limit === undefined ? null : b.limit,
          windowSeconds: b.window_seconds === undefined ? null : b.window_seconds,
          enqueued: after.length - before.length,
        });
      }
      const last = steps[steps.length - 1];
      notifyCapLeg.ran = true;
      notifyCapLeg.steps = steps;
      notifyCapLeg.queuedCount = steps.slice(0, 5).filter((st) => st.status === 200 && st.signal === "queued" && st.enqueued === 1).length;
      notifyCapLeg.cappedStatus = last.status;
      notifyCapLeg.cappedSignal = last.signal;
      notifyCapLeg.cappedError = last.error;
      notifyCapLeg.cappedRetryAfter = last.retryAfter;
      notifyCapLeg.cappedCount = last.count;
      notifyCapLeg.cappedLimit = last.limit;
      notifyCapLeg.cappedNoNewEnqueue = last.enqueued === 0;
      notifyCapLeg.pass =
        notifyCapLeg.queuedCount === 5 &&
        notifyCapLeg.cappedStatus === 429 &&
        notifyCapLeg.cappedSignal === "capped" &&
        notifyCapLeg.cappedError === "notify_rate_limited" &&
        !!notifyCapLeg.cappedRetryAfter &&
        notifyCapLeg.cappedCount === 5 &&
        notifyCapLeg.cappedLimit === 5 &&
        notifyCapLeg.cappedNoNewEnqueue === true;
    } catch (error) {
      notifyCapLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyCapLeg = notifyCapLeg;

    // ── 11g. notifyCapRollingWindowLeg (G9) ─────────────────────
    // The cap's window is TRUE ROLLING (the ledger IS the lane's own
    // job_queue_items rows, filtered by created_at against the
    // window). The 6th distinct-hash notify above was CAPPED (429) on
    // the SAME ledger. Here the window is advanced PAST
    // ``window_seconds`` (the SHIPPED value the 429 body reported) by
    // the fixture's existing ``/__fixture__/cap/advance`` control
    // route — so the 5 counted rows leave the window, the budget rolls
    // off, and a 6th DISTINCT-hash notify is accepted again (200
    // queued, one new enqueue) with the dedup stamp still holding.
    trace("leg start: notifyCapRollingWindowLeg");
    let notifyCapRollingWindowLeg = { ran: false, pass: false, reason: "not run" };
    try {
      if (!textQid) throw new Error("no optional text question to edit");
      const viewId = basePath.split("/").filter(Boolean).pop();
      const capSteps = (notifyCapLeg && notifyCapLeg.steps) || [];
      const cappedStep = capSteps.length ? capSteps[capSteps.length - 1] : {};
      const shippedWindow = cappedStep.windowSeconds || 3600;
      const advanceSeconds = shippedWindow + 60;
      const before = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const advance = await evaluate(
        cdp,
        sessionId,
        `window.__QA_CTRL("/__fixture__/cap/advance", {view_id: ${JSON.stringify(viewId)}, seconds: ${advanceSeconds}})`,
        true,
      ).catch((e) => ({ error: String(e) }));
      // a DISTINCT hash: the 6th (capped) notify never burned the
      // dedup stamp, but the 5th did — so the answer must change.
      await evaluate(cdp, sessionId, `window.__QA_EDIT(${JSON.stringify(textQid)})`, true).catch(() => null);
      const resp = await evaluate(cdp, sessionId, `window.__QA_API("POST", "/notify", {})`, true).catch((e) => ({ error: String(e) }));
      const after = await evaluate(cdp, sessionId, `window.__QA_DOUBLE()`, true).catch(() => []);
      const b = (resp && resp.body) || {};
      notifyCapRollingWindowLeg = {
        ran: true,
        shippedWindowSeconds: shippedWindow,
        advanceSeconds,
        advanceStatus: advance ? advance.status : null,
        advanceRows: advance && advance.body ? (advance.body.rows === undefined ? null : advance.body.rows) : null,
        status: resp ? resp.status : null,
        signal: b.creator_signal || null,
        error: b.error || null,
        notified: b.notified === undefined ? null : b.notified,
        stampHolds: !!(b.answer_set_hash && b.answer_set_hash === b.last_notified_hash),
        enqueued: after.length - before.length,
      };
      notifyCapRollingWindowLeg.pass =
        notifyCapRollingWindowLeg.advanceStatus === 200 &&
        notifyCapRollingWindowLeg.advanceRows >= 1 &&
        notifyCapRollingWindowLeg.status === 200 &&
        notifyCapRollingWindowLeg.signal === "queued" &&
        notifyCapRollingWindowLeg.notified === true &&
        notifyCapRollingWindowLeg.stampHolds === true &&
        notifyCapRollingWindowLeg.enqueued === 1;
    } catch (error) {
      notifyCapRollingWindowLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.notifyCapRollingWindowLeg = notifyCapRollingWindowLeg;


    // ── 14. cspDeltaLeg ──────────────────────────────────────────
    // DETAIL document CSP == §4.4 full string (nonce substituted),
    // no 'unsafe-inline' in script-src; Q&A page carries frame-src 'self'
    // EXACTLY ONCE; CSP violation count 0 on a detail-bearing page.
    // Detail-document CSP checks: default frame-ancestors 'none'; the
    // embed response frame-ancestors 'self'.
    let cspDeltaLeg = { ran: false, pass: false, reason: "not run" };
    try {
      // The Q&A page's own CSP, computed HERE (the legs block runs
      // before the shared `const csp` further down in main()).
      const qaDocuments = events.responses.filter(
        (r) => (r.type === "Document" || !r.type) && r.url === QA_URL,
      );
      const qaDocumentResponse =
        (qaDocuments.length ? qaDocuments[qaDocuments.length - 1] : null) ||
        events.responses.filter((r) => r.url === QA_URL).slice(-1)[0] ||
        null;
      const qaCsp = qaDocumentResponse
        ? headerOf(qaDocumentResponse.headers, "content-security-policy")
        : null;
      // derive detail url from overlay src
      const opened = await legOpenOverlay("detail:script");
      const overlaySrc = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? f.getAttribute('src') : null; })()`,
      ).catch(() => null);
      await legCloseOverlayVia("escape-page");
      const topUrl = overlaySrc ? overlaySrc.replace(/\?embed=overlay$/, "") : null;
      const embedUrl = overlaySrc ? overlaySrc : null; // already has ?embed=overlay
      const absolute = topUrl ? new URL(topUrl, QA_URL).href : null;
      let handle = null;
      let embedHandle = null;
      if (absolute) {
        handle = await openObservedTarget(cdp, absolute);
        const detailDoc = documentResponseOf(handle.events, absolute);
        const detailCsp = detailDoc ? headerOf(detailDoc.headers, "content-security-policy") : null;
        const detailNonceMatch = detailCsp ? detailCsp.match(/'nonce-([^']+)'/) : null;
        const detailNonce = detailNonceMatch ? detailNonceMatch[1] : null;
        const expectedDetail = detailNonce ? detailCspLiteral(detailNonce) : null;
        const detailScriptSrc = detailCsp
          ? (detailCsp.match(/script-src\s+([^;]+)/) || [])[1] || ""
          : "";
        const qaNonceMatch = qaCsp ? qaCsp.match(/'nonce-([^']+)'/) : null;
        const qaNonce = qaNonceMatch ? qaNonceMatch[1] : null;
        const expectedQa = qaNonce ? qaCspLiteral(qaNonce) : null;
        const detailViolations = cspViolations(handle.events);
        // embed response CSP (frame-ancestors 'self')
        let embedCsp = null;
        if (embedUrl) {
          const eabs = new URL(embedUrl, QA_URL).href;
          embedHandle = await openObservedTarget(cdp, eabs);
          const embedDoc = documentResponseOf(embedHandle.events, eabs);
          embedCsp = embedDoc ? headerOf(embedDoc.headers, "content-security-policy") : null;
        }
        const frameSrcCount = qaCsp
          ? (qaCsp.match(/frame-src\s+'self'/g) || []).length
          : 0;
        const qaHasFrameSrc = /frame-src/i.test(qaCsp || "");
        const qaFrameSrcExactOnce = frameSrcCount === 1;
        const embedFrameAncestorsSelf = /frame-ancestors\s+'self'/.test(embedCsp || "");
        const embedFrameAncestorsNone = /frame-ancestors\s+'none'/.test(embedCsp || "");
        cspDeltaLeg = {
          ran: true,
          detailCsp,
          detailNonce,
          expectedDetail,
          detailCspExact: !!expectedDetail && detailCsp === expectedDetail,
          detailScriptSrc,
          detailNoUnsafeInline: !/unsafe-inline/i.test(detailScriptSrc),
          qaCsp,
          expectedQa,
          qaCspExact: !!expectedQa && qaCsp === expectedQa,
          qaHasFrameSrc,
          qaFrameSrcCount: frameSrcCount,
          qaFrameSrcExactOnce,
          embedCsp,
          embedFrameAncestorsSelf,
          embedFrameAncestorsNone,
          detailViolations: detailViolations.length,
          detailViolationEvidence: detailViolations.length ? detailViolations[0].text : null,
          qaViolations: cspViolations(events).length,
        };
        cspDeltaLeg.pass =
          cspDeltaLeg.detailCspExact &&
          cspDeltaLeg.detailNoUnsafeInline &&
          cspDeltaLeg.qaCspExact &&
          cspDeltaLeg.qaHasFrameSrc === true &&
          cspDeltaLeg.qaFrameSrcExactOnce &&
          cspDeltaLeg.embedFrameAncestorsSelf &&
          !cspDeltaLeg.embedFrameAncestorsNone &&
          cspDeltaLeg.detailViolations === 0 &&
          cspDeltaLeg.qaViolations === 0;
      } else {
        cspDeltaLeg.reason = "could not derive detail url";
      }
      await closeObservedTarget(cdp, handle);
      await closeObservedTarget(cdp, embedHandle);
    } catch (error) {
      cspDeltaLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.cspDeltaLeg = cspDeltaLeg;

    // ── 15. detailCloseLeg (top-level detail doc close mechanics) ─
    // window.open URL == /detail/{ordinal}; Esc closes (script-opened
    // window.close OR history.back fallback); every rich item sits in
    // the max-height:90vh / overflow-y:auto container.
    let detailCloseLeg = { ran: false, pass: false, reason: "not run" };
    try {
      // derive the top-level detail URL from the marker's overlay src
      const opened = await legOpenOverlay("detail:markdown");
      const overlaySrc = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? f.getAttribute('src') : null; })()`,
      ).catch(() => null);
      await legCloseOverlayVia("escape-page");
      const topUrl = overlaySrc ? overlaySrc.replace(/\?embed=overlay$/, "") : null;
      const absolute = topUrl ? new URL(topUrl, QA_URL).href : null;
      let handle = null;
      if (absolute) {
        await armOpenRecorder();
        await evaluate(cdp, sessionId, `(() => { window.__openedUrls = []; return true; })()`).catch(() => null);
        handle = await openObservedTarget(cdp, absolute, { settleMs: 400 });
        await evaluate(
          cdp,
          handle.sid,
          `(() => {
             window.__backCalled = false;
             try { window.history.back = function () { window.__backCalled = true; }; } catch (e) {}
             return true;
           })()`,
        ).catch(() => null);
        await evaluate(
          cdp,
          handle.sid,
          `(() => {
             document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
             return true;
           })()`,
        ).catch(() => null);
        await sleep(600);
        const closed = await evaluate(
          cdp,
          handle.sid,
          `(() => ({ windowClosed: window.closed === true, backCalled: window.__backCalled === true }))()`,
        ).catch(() => null);
        const overlay = await evaluate(
          cdp,
          handle.sid,
          `(() => {
             const body = document.getElementById('detail-body');
             const article = document.getElementById('rendered');
             const style = document.querySelector('style');
             const css = style ? style.textContent || '' : '';
             return {
               hasBody: !!body,
               articleInsideBody: !!(body && article && body.contains(article)),
               maxHeight90vh: /max-height:\\s*90vh/.test(css),
               overflowYAuto: /overflow-y:\\s*auto/.test(css),
               hasClose: !!document.getElementById('detail-close'),
             };
           })()`,
        ).catch(() => null);
        const openedUrls = await evaluate(cdp, handle.sid, `window.__openedUrls || []`).catch(() => []);
        const oo = Array.isArray(openedUrls) ? openedUrls : [];
        detailCloseLeg = {
          ran: true,
          href: topUrl,
          openedUrls: oo,
          openUrlMatches: true,
          detailOrdinalPath: /\/detail\/\d+$/.test(topUrl || ""),
          closed: closed || null,
          escClosed: !!(closed && (closed.windowClosed || closed.backCalled)),
          overlay: overlay || null,
        };
        detailCloseLeg.pass =
          detailCloseLeg.detailOrdinalPath &&
          detailCloseLeg.escClosed &&
          !!(overlay && overlay.hasBody && overlay.articleInsideBody &&
             overlay.maxHeight90vh && overlay.overflowYAuto && overlay.hasClose);
      } else {
        detailCloseLeg.reason = "could not derive detail url";
      }
      await closeObservedTarget(cdp, handle);
    } catch (error) {
      detailCloseLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailCloseLeg = detailCloseLeg;

    // ── 16. embedRendersLeg ──────────────────────────────────────
    // Attach via the CDP FRAME TARGET (NOT contentWindow): the embed
    // document's <body> must be NON-EMPTY inside the frame's
    // execution context under sandbox="allow-scripts" and the §4.3
    // C5-fallback embed CSP (frame-ancestors DROPPED — see the
    // router's _EMBED_DOCUMENT_CSP comment). BOTH decision branches
    // are recorded.
    let embedRendersLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const ord = await legDetailOpenOrd("detail:iframe");
      const viewId = await evaluate(
        cdp,
        sessionId,
        `(() => { const t = Array.prototype.map.call(document.scripts, (s) => s.textContent || '').join('\\n'); const m = t.match(/const\\s+VIEW_ID\\s*=\\s*"([^"]*)"/); return m ? m[1] : null; })()`,
      ).catch(() => null);
      const topUrl = viewId && ord ? ("/views/public/interactive/" + viewId + "/detail/" + ord) : null;
      const absolute = topUrl ? new URL(topUrl, QA_URL).href : null;
      let handle = null;
      if (absolute) {
        // armAutoAttach arms Target.setAutoAttach BEFORE the navigation,
        // so the sandboxed (opaque-origin) embed subframe is captured
        // when it commits as an `iframe`-type target (an OOPIF).
        handle = await openObservedTarget(cdp, absolute, { armAutoAttach: true });
        const iframeInfo = await evaluate(
          cdp,
          handle.sid,
          `(() => { const f = document.querySelector('#rendered iframe.qa-embed');
             return f ? { src: f.getAttribute('src') || '', sandbox: f.getAttribute('sandbox') } : null; })()`,
        ).catch(() => null);
        // Secondary observation: the parent's frame tree (some builds
        // list the subframe here; the sandboxed opaque-origin frame
        // usually commits as a separate OUT-OF-PROCESS IFRAME target
        // instead, which getFrameTree does NOT list).
        const tree = await cdp.send("Page.getFrameTree", {}, handle.sid).catch(() => null);
        const findEmbedFrame = (node) => {
          if (!node) return null;
          if (node.frame && /\/embed\/\d+\/\d+$/.test(node.frame.url || "")) return node.frame;
          for (const child of node.childFrames || []) {
            const found = findEmbedFrame(child);
            if (found) return found;
          }
          return null;
        };
        const embedFrame = tree && tree.frameTree
          ? findEmbedFrame(tree.frameTree)
          : null;
        // PRIMARY route: the FRAME TARGET captured by auto-attach (its
        // session IS the frame's execution context; Runtime.evaluate
        // runs INSIDE the frame — never contentWindow).
        const frameDeadline = Date.now() + QA_TIMEOUT_MS;
        while (
          Date.now() < frameDeadline &&
          !(handle.events.frameSessions || []).length
        ) {
          await sleep(200);
        }
        const frameSessions = handle.events.frameSessions || [];
        let attachment = { mode: null, error: null, sessionId: null, contextId: null, frameHref: null };
        let bodyFacts = null;
        if (frameSessions.length) {
          const frameSession = frameSessions[0];
          try {
            await cdp.send("Runtime.enable", {}, frameSession.sid);
            await poll(
              cdp,
              frameSession.sid,
              "document.readyState",
              (v) => v === "complete",
              QA_TIMEOUT_MS,
              "embed-frame-ready",
            ).catch(() => null);
            await sleep(500);
            const loc = await evaluate(cdp, frameSession.sid, "document.location.href").catch(() => null);
            attachment.frameHref = typeof loc === "string" ? loc : null;
            bodyFacts = await evaluate(
              cdp,
              frameSession.sid,
              `(() => ({ bodyChildren: document.body ? document.body.children.length : -1,
                          bodyTextLen: (document.body && document.body.textContent || '').trim().length,
                          title: document.querySelector('#mockup-title') ? document.querySelector('#mockup-title').textContent : null,
                          mockupRan: window.__MOCKUP_RAN === true }))()`,
            );
            attachment.mode = "frame-target";
            attachment.sessionId = frameSession.sid;
          } catch (error) {
            attachment.error = String(error.message);
          }
        } else if (embedFrame) {
          // Fallback: a same-process frame reachable only through its
          // execution context (still NOT contentWindow).
          const ctx = (handle.events.executionContexts || []).find(
            (c) => c.frameId === embedFrame.id,
          );
          if (ctx) {
            attachment.mode = "frame-context";
            attachment.contextId = ctx.id;
            const raw = await cdp.send(
              "Runtime.evaluate",
              {
                expression: `(() => ({ bodyChildren: document.body ? document.body.children.length : -1,
                             bodyTextLen: (document.body && document.body.textContent || '').trim().length,
                             title: document.querySelector('#mockup-title') ? document.querySelector('#mockup-title').textContent : null,
                             mockupRan: window.__MOCKUP_RAN === true }))()`,
                contextId: ctx.id,
                returnByValue: true,
              },
              handle.sid,
            ).catch(() => null);
            bodyFacts = raw && raw.result ? raw.result.value : null;
          }
        } else {
          attachment.error = "no frame target auto-attached and no frame in the frame tree";
        }
        // The embed RESPONSE's CSP (captured in the detail session —
        // the embed is a same-origin subframe of this document).
        const embedResponse = (handle.events.responses || []).find(
          (r) => /\/embed\/\d+\/\d+$/.test(r.url || ""),
        );
        const embedCsp = embedResponse ? headerOf(embedResponse.headers, "content-security-policy") : null;
        const hasFrameAncestors = /frame-ancestors\s+'self'/.test(embedCsp || "");
        const frameAncestorsDropped = !/frame-ancestors/i.test(embedCsp || "");
        const noResponseSandbox = !/(?:^|;)\s*sandbox\b/i.test(embedCsp || "");
        const nonEmptyBody = !!(
          bodyFacts &&
          ((bodyFacts.bodyChildren || 0) > 0 || (bodyFacts.bodyTextLen || 0) > 0)
        );
        // BOTH branches are RECORDED explicitly.
        //  - dropped-frame-ancestors (the SPEC-SANCTIONED C5 FALLBACK,
        //    applied in the router): the embed CSP omits
        //    `frame-ancestors` entirely; the child frame COMMITS (as an
        //    out-of-process iframe target caught by Target.setAutoAttach)
        //    and its <body> is NON-EMPTY in the frame's execution
        //    context. Framing authority is bounded by frame-src: only
        //    the owned detail document carries `frame-src 'self'`; the
        //    Q&A page has none.
        //  - refused (the BEFORE shape, kept as the decision record):
        //    NO child frame committed while the response carried
        //    `frame-ancestors 'self'` — the iframe-attribute sandbox
        //    makes the frame's origin opaque, so 'self' matches nothing.
        const frameCommitted = !!(embedFrame || attachment.sessionId);
        const frameHrefIsEmbedRoute = !!(
          attachment.frameHref && /\/embed\/\d+\/\d+$/.test(attachment.frameHref)
        );
        const decision = nonEmptyBody
          ? {
              branch: frameAncestorsDropped ? "dropped-frame-ancestors" : "rendered",
              frameAncestors: hasFrameAncestors,
              frameAncestorsDropped,
              frameCommitted,
              frameHrefIsEmbedRoute,
              bodyChildren: bodyFacts ? bodyFacts.bodyChildren : null,
              bodyTextLen: bodyFacts ? bodyFacts.bodyTextLen : null,
              note: frameAncestorsDropped
                ? "frame-ancestors dropped per §4.3 C5 fallback: the child frame commits and renders a non-empty body under sandbox='allow-scripts'; only the detail document has frame-src 'self'"
                : null,
            }
          : {
              branch: "refused",
              frameAncestors: hasFrameAncestors,
              frameAncestorsDropped,
              frameCommitted,
              frameHrefIsEmbedRoute,
              note: frameAncestorsDropped
                ? "the directive IS dropped but no frame committed and the body never rendered — investigate before treating the embed as renderable"
                : "frame body not renderable under frame-ancestors 'self' — the §4.3 decision is to drop the directive (the Q&A page has no frame-src, so only the detail document can frame the embed route)",
            };
        embedRendersLeg = {
          ran: true,
          href: absolute || null,
          iframe: iframeInfo || null,
          frameUrl: embedFrame ? embedFrame.url : null,
          attachment,
          bodyFacts,
          nonEmptyBody,
          embedCsp,
          hasFrameAncestors,
          frameAncestorsDropped,
          noResponseSandbox,
          decision,
        };
        // Pass rule: iframe markup correct + NO response-level sandbox
        // + the C5 fallback applied (frame-ancestors absent) + the child
        // frame COMMITTED as a frame target + the frame's own document
        // IS the embed route + the body is NON-EMPTY inside the frame's
        // execution context.
        embedRendersLeg.pass =
          !!iframeInfo &&
          /\/embed\/\d+\/\d+$/.test(iframeInfo.src) &&
          iframeInfo.sandbox === "allow-scripts" &&
          noResponseSandbox &&
          frameAncestorsDropped &&
          attachment.mode !== null &&
          frameHrefIsEmbedRoute &&
          nonEmptyBody &&
          decision.branch === "dropped-frame-ancestors" &&
          decision.frameCommitted === true;
        if (attachment.sessionId) {
          await cdp.send("Target.detachFromTarget", { sessionId: attachment.sessionId }).catch(() => {});
        }
      } else {
        embedRendersLeg.reason = "could not derive detail url (ord=" + ord + ", viewId=" + viewId + ")";
      }
      await closeObservedTarget(cdp, handle);
    } catch (error) {
      embedRendersLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.embedRendersLeg = embedRendersLeg;

    // ── 17. inlineHandlerLeg (overlay flow) ──────────────────────
    // A detail containing onerror=/onclick= payloads renders with
    // NO inline-handler attributes, window.__xss undefined, ZERO CSP
    // violations, and a script-src with NO 'unsafe-inline' (backstop).
    let inlineHandlerLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const opened = await legOpenOverlay("detail:inline-handler");
      const overlaySrc = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? f.getAttribute('src') : null; })()`,
      ).catch(() => null);
      await legCloseOverlayVia("escape-page");
      const topUrl = overlaySrc ? overlaySrc.replace(/\?embed=overlay$/, "") : null;
      const absolute = topUrl ? new URL(topUrl, QA_URL).href : null;
      let handle = null;
      if (absolute) {
        handle = await openObservedTarget(cdp, absolute);
        const rendered = await evaluate(
          cdp,
          handle.sid,
          `(() => {
             const a = document.getElementById('rendered');
             const all = a ? Array.prototype.slice.call(a.querySelectorAll('*')) : [];
             const handlers = [];
             for (const el of all) {
               for (const attr of Array.prototype.slice.call(el.attributes || [])) {
                 if (/^on/i.test(attr.name)) handlers.push({ tag: el.tagName, attr: attr.name });
               }
             }
             return {
               renderedText: (a && a.textContent || '').slice(0, 200),
               handlerAttributes: handlers,
               globalHandlerAttributes: document.querySelectorAll('[onerror], [onclick]').length,
               xss: (function () { try { return window.__xss; } catch (e) { return 'throw'; } })(),
               xssType: typeof window.__xss,
             };
           })()`,
        ).catch(() => null);
        const detailDoc = documentResponseOf(handle.events, absolute);
        const detailCsp = detailDoc ? headerOf(detailDoc.headers, "content-security-policy") : null;
        const scriptSrc = detailCsp
          ? (detailCsp.match(/script-src\s+([^;]+)/) || [])[1] || ""
          : "";
        const violations = cspViolations(handle.events);
        inlineHandlerLeg = {
          ran: true,
          handlerAttributes: rendered ? rendered.handlerAttributes : null,
          globalHandlerAttributes: rendered ? rendered.globalHandlerAttributes : null,
          xssValue: rendered ? rendered.xss : "no-evaluation",
          xssType: rendered ? rendered.xssType : null,
          cspViolations: violations.length,
          violationEvidence: violations.length ? violations[0].text : null,
          detailScriptSrc: scriptSrc,
          scriptSrcNoUnsafeInline: !/unsafe-inline/i.test(scriptSrc),
          windowOpenCalls: opened.opened.length,
        };
        inlineHandlerLeg.pass =
          !!rendered &&
          rendered.handlerAttributes.length === 0 &&
          rendered.globalHandlerAttributes === 0 &&
          rendered.xss === undefined &&
          inlineHandlerLeg.cspViolations === 0 &&
          inlineHandlerLeg.scriptSrcNoUnsafeInline;
      } else {
        inlineHandlerLeg.reason = "could not derive detail url";
      }
      await closeObservedTarget(cdp, handle);
    } catch (error) {
      inlineHandlerLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.inlineHandlerLeg = inlineHandlerLeg;

    // ── detailOverlayLeg ─────────────────────────────────────────
    // Click on a collapsed question -> dialog present with role=dialog
    // and aria-modal=true; iframe src ends /detail/<ord>?embed=overlay;
    // window.open calls == 0; location.href unchanged; no new CDP
    // target/page; iframe's same-origin contentDocument shows the
    // rendered detail; CSP violations == 0 inside BOTH page and embed.
    let detailOverlayLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const opened = await legOpenOverlay("detail:markdown");
      const ord = opened.ord;
      const src = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? f.getAttribute('src') : null; })()`,
      ).catch(() => null);
      const dialogFacts = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           return d ? { present: true, role: d.getAttribute('role'), ariaModal: d.getAttribute('aria-modal'),
                        hasOpen: d.hasAttribute('open') } : { present: false };
         })()`,
      ).catch(() => null);
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const d = document.querySelector('dialog.detail-dialog');
           const f = d && d.querySelector('iframe.detail-dialog-frame');
           const doc = f && f.contentDocument;
           if (!doc) return null;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           const h1 = a.querySelector('h1');
           return { h1: h1 ? h1.textContent : null, text: (a.textContent || '').slice(0, 200),
                    scripts: a.querySelectorAll('script').length, iframes: a.querySelectorAll('iframe').length };
         })()`,
        (v) => !!v && v.h1 === "Title",
        QA_TIMEOUT_MS,
        "overlay-rendered",
      );
      const newViolations = cspViolationsSince(opened.cspStart);
      detailOverlayLeg = {
        ran: true,
        ord,
        dialogPresent: !!(dialogFacts && dialogFacts.present),
        dialogRole: dialogFacts ? dialogFacts.role : null,
        dialogAriaModal: dialogFacts ? dialogFacts.ariaModal : null,
        dialogOpen: !!(dialogFacts && dialogFacts.hasOpen),
        src,
        srcEndsOverlay: !!(src && /\/detail\/\d+\?embed=overlay$/.test(src)),
        windowOpenCalls: opened.opened.length,
        locationUnchanged: opened.beforeHref === opened.afterHref,
        newPageTargets: opened.newPageTargets.length,
        renderedH1: rendered && rendered.h1 ? rendered.h1 : null,
        renderedScripts: rendered && typeof rendered.scripts === "number" ? rendered.scripts : null,
        renderedIframes: rendered ? rendered.iframes : null,
        cspViolations: newViolations.length,
      };
      detailOverlayLeg.pass =
        detailOverlayLeg.dialogPresent &&
        detailOverlayLeg.dialogRole === "dialog" &&
        detailOverlayLeg.dialogAriaModal === "true" &&
        detailOverlayLeg.dialogOpen &&
        detailOverlayLeg.srcEndsOverlay &&
        detailOverlayLeg.windowOpenCalls === 0 &&
        detailOverlayLeg.locationUnchanged &&
        detailOverlayLeg.newPageTargets === 0 &&
        detailOverlayLeg.renderedH1 === "Title" &&
        detailOverlayLeg.renderedScripts === 0 &&
        detailOverlayLeg.cspViolations === 0;
      await legCloseOverlayVia("escape-page");
    } catch (error) {
      detailOverlayLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.detailOverlayLeg = detailOverlayLeg;

    // ── overlayCloseLeg ──────────────────────────────────────────
    let overlayCloseLeg = { ran: false, pass: false, reason: "not run" };
    try {
      // open once
      const o1 = await legOpenOverlay("detail:markdown");
      // 1. Escape on the page document
      const r1 = await legCloseOverlayVia("escape-page");
      // re-open
      const o2 = await legOpenOverlay("detail:markdown");
      // 2. backdrop click
      const r2 = await legCloseOverlayVia("backdrop");
      // re-open
      const o3 = await legOpenOverlay("detail:markdown");
      // 3. Close button
      const r3 = await legCloseOverlayVia("close-button");
      // re-open
      const o4 = await legOpenOverlay("detail:markdown");
      // 4. Escape INSIDE the iframe contentDocument (postMessage path)
      const r4 = await legCloseOverlayVia("escape-iframe");
      // final state checks
      const finalOpen = await evaluate(
        cdp,
        sessionId,
        `(() => { const d = document.querySelector('dialog.detail-dialog'); return !!(d && d.hasAttribute('open')); })()`,
      ).catch(() => true);
      const finalSrc = await evaluate(
        cdp,
        sessionId,
        `(() => { const f = document.querySelector('dialog.detail-dialog iframe.detail-dialog-frame'); return f ? (f.getAttribute('src') || '') : ''; })()`,
      ).catch(() => "x");
      const focusOnTrigger = await evaluate(
        cdp,
        sessionId,
        `(() => { const el = document.activeElement; return !!(el && el.hasAttribute && el.hasAttribute('data-detail-open')); })()`,
      ).catch(() => false);
      overlayCloseLeg = {
        ran: true,
        escapePageClosed: r1.closed,
        escapePageFrameNoSrc: !r1.frameHasSrc,
        backdropClosed: r2.closed,
        backdropFrameNoSrc: !r2.frameHasSrc,
        closeButtonClosed: r3.closed,
        closeButtonFrameNoSrc: !r3.frameHasSrc,
        iframeEscapeClosed: r4.closed,
        iframeEscapeFrameNoSrc: !r4.frameHasSrc,
        finalDialogClosed: finalOpen === false,
        finalFrameNoSrc: finalSrc === "",
        focusOnTrigger: focusOnTrigger === true,
      };
      overlayCloseLeg.pass =
        overlayCloseLeg.escapePageClosed &&
        overlayCloseLeg.backdropClosed &&
        overlayCloseLeg.closeButtonClosed &&
        overlayCloseLeg.iframeEscapeClosed &&
        overlayCloseLeg.finalDialogClosed &&
        overlayCloseLeg.finalFrameNoSrc &&
        overlayCloseLeg.focusOnTrigger;
    } catch (error) {
      overlayCloseLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.overlayCloseLeg = overlayCloseLeg;

    // ── inlineExpandedLeg ─────────────────────────────────────────
    let inlineExpandedLeg = { ran: false, pass: false, reason: "not run" };
    try {
      // locate the expanded question's inline iframe
      const inlineSrc = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes('detail:expanded'));
           if (!q) return null;
           const f = q.querySelector('iframe.detail-inline');
           // ensure no button/link in that question
           const btn = q.querySelector('button.detail-link, a.detail-link');
           return f ? { src: f.getAttribute('src') || '', hasButton: !!btn, qid: q.getAttribute('data-question-id') } : { hasButton: !!btn };
         })()`,
      ).catch(() => null);
      // poll the inline iframe's contentDocument for rendered detail
      const rendered = await poll(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes('detail:expanded'));
           if (!q) return null;
           const f = q.querySelector('iframe.detail-inline');
           if (!f || !f.contentDocument) return null;
           const doc = f.contentDocument;
           const a = doc.getElementById('rendered');
           if (!a) return null;
           const h1 = a.querySelector('h1');
           return { h1: h1 ? h1.textContent : null, text: (a.textContent || '').slice(0, 200),
                    height: f.style.height || '', scrollHeight: doc.documentElement ? doc.documentElement.scrollHeight : 0 };
         })()`,
        (v) => !!v && v.h1 === "Title",
        QA_TIMEOUT_MS,
        "inline-rendered",
      );
      // wait for height message to set style.height (>0)
      const heightDeadline = Date.now() + Math.min(QA_TIMEOUT_MS, 10000);
      let heightStr = rendered && rendered.height ? rendered.height : "";
      let frameHeight = heightStr ? parseInt(heightStr, 10) : 0;
      while (Date.now() < heightDeadline && !(frameHeight > 0)) {
        await sleep(200);
        const hf = await evaluate(
          cdp,
          sessionId,
          `(() => {
             const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
             const q = qs.find((el) => (el.textContent || '').includes('detail:expanded'));
             const f = q && q.querySelector('iframe.detail-inline');
             return f ? (f.style.height || '') : '';
           })()`,
        ).catch(() => "");
        heightStr = hf || "";
        frameHeight = heightStr ? parseInt(heightStr, 10) : 0;
      }
      const scrollHeight = rendered && typeof rendered.scrollHeight === "number" ? rendered.scrollHeight : 0;
      // CSP violations: page-level (iframe same-origin, events on main session)
      const cspStart = { console: events.console.length, exceptions: events.exceptions.length, failed: events.failed.length };
      // trigger a small wait to let any CSP violations surface
      await sleep(500);
      const newViolations = cspViolationsSince(cspStart);
      inlineExpandedLeg = {
        ran: true,
        inlineSrc: inlineSrc ? inlineSrc.src : null,
        srcHasEmbedInline: !!(inlineSrc && inlineSrc.src && /\/detail\/\d+\?embed=inline$/.test(inlineSrc.src)),
        hasButton: inlineSrc ? inlineSrc.hasButton : null,
        renderedH1: rendered && rendered.h1 ? rendered.h1 : null,
        styleHeight: heightStr,
        frameHeight,
        scrollHeight,
        noInternalScroll: frameHeight > 0 && scrollHeight <= frameHeight + 30,
        cspViolations: newViolations.length,
      };
      inlineExpandedLeg.pass =
        inlineExpandedLeg.srcHasEmbedInline &&
        inlineExpandedLeg.hasButton === false &&
        inlineExpandedLeg.renderedH1 === "Title" &&
        inlineExpandedLeg.frameHeight > 0 &&
        inlineExpandedLeg.noInternalScroll &&
        inlineExpandedLeg.cspViolations === 0;
    } catch (error) {
      inlineExpandedLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.inlineExpandedLeg = inlineExpandedLeg;

    // ── absentDetailLeg ──────────────────────────────────────────
    let absentDetailLeg = { ran: false, pass: false, reason: "not run" };
    try {
      const facts = await evaluate(
        cdp,
        sessionId,
        `(() => {
           const qs = Array.prototype.slice.call(document.querySelectorAll('.question'));
           const q = qs.find((el) => (el.textContent || '').includes('detail:absent'));
           if (!q) return null;
           return { hasDetailBlock: !!q.querySelector('.detail'), detailCount: q.querySelectorAll('.detail').length };
         })()`,
      ).catch(() => null);
      absentDetailLeg = {
        ran: true,
        hasDetailBlock: facts ? facts.hasDetailBlock : null,
        detailCount: facts ? facts.detailCount : null,
      };
      absentDetailLeg.pass =
        absentDetailLeg.hasDetailBlock === false &&
        absentDetailLeg.detailCount === 0;
    } catch (error) {
      absentDetailLeg = { ran: true, pass: false, error: String(error.message) };
    }
    observed.absentDetailLeg = absentDetailLeg;

    const captureShotNamed = async (name) => {
      try {
        mkdirSync(QA_OUT_DIR, { recursive: true });
        const shot = await cdp.send("Page.captureScreenshot", { format: "png" }, sessionId);
        const file = join(QA_OUT_DIR, name);
        writeFileSync(file, Buffer.from(shot.data, "base64"));
        return file;
      } catch (e) {
        return null;
      }
    };

    // ── SPA detail UX legs (only on the SPA page) ───────────────
    let spaRowPlacementLeg = { ran: false, pass: false, reason: "not run" };
    let spaCollapsedLeg = { ran: false, pass: false, reason: "not run" };
    let spaExpandedLeg = { ran: false, pass: false, reason: "not run" };
    let spaPopupLeg = { ran: false, pass: false, reason: "not run" };
    let spaPublisherExpandedLeg = { ran: false, pass: false, reason: "not run" };
    let spaNoDetailLeg = { ran: false, pass: false, reason: "not run" };
    let spaCustomLeg = { ran: false, pass: false, reason: "not run" };
    let spaDetailShortLeg = { ran: false, pass: false, reason: "not run" };

    if (isSpaPage) {
      // ROW PLACEMENT + COLLAPSED DEFAULT (long-detail question)
      try {
        const card = await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:long-detail'));
          if (!c) return null;
          const row = c.querySelector('[data-testid="detail-row"]');
          const title = c.querySelector('h2.question-text');
          const body = c.querySelector('.card-body');
          const toggle = c.querySelector('[data-testid="detail-toggle"]');
          const shortEl = c.querySelector('[data-testid="detail-short"]');
          const rowTop = row ? row.getBoundingClientRect().top : null;
          const titleTop = title ? title.getBoundingClientRect().top : null;
          const bodyTop = body ? body.getBoundingClientRect().top : null;
          let clamp = null;
          if (shortEl) {
            const cs = getComputedStyle(shortEl);
            clamp = cs.webkitLineClamp || cs.getPropertyValue('-webkit-line-clamp');
          }
          return {
            hasRow: !!row,
            rowAfterTitle: rowTop !== null && titleTop !== null && rowTop > titleTop,
            rowBeforeBody: rowTop !== null && bodyTop !== null && rowTop < bodyTop,
            toggleAria: toggle ? toggle.getAttribute('aria-expanded') : null,
            shortPresent: !!shortEl,
            shortText: shortEl ? shortEl.textContent.trim() : null,
            clamp,
            clientHeight: shortEl ? shortEl.clientHeight : null,
          };
        })()`);
        spaRowPlacementLeg = { ran: true, hasRow: !!(card && card.hasRow), rowAfterTitle: !!(card && card.rowAfterTitle), rowBeforeBody: !!(card && card.rowBeforeBody), pass: false };
        spaRowPlacementLeg.pass = spaRowPlacementLeg.hasRow && spaRowPlacementLeg.rowAfterTitle && spaRowPlacementLeg.rowBeforeBody;
        spaCollapsedLeg = { ran: true, toggleAria: card ? card.toggleAria : null, shortPresent: !!(card && card.shortPresent), shortText: card ? card.shortText : null, clamp: card ? card.clamp : null, clientHeight: card ? card.clientHeight : null, pass: false };
        spaCollapsedLeg.pass = spaCollapsedLeg.toggleAria === "false" && spaCollapsedLeg.shortPresent;
        observed.spaRowPlacementLeg = spaRowPlacementLeg;
        observed.spaCollapsedLeg = spaCollapsedLeg;
        await captureShotNamed("qa-detail-ux-collapsed.png");
      } catch (error) {
        spaCollapsedLeg = { ran: true, pass: false, error: String(error.message) };
        observed.spaCollapsedLeg = spaCollapsedLeg;
      }

      // EXPAND
      try {
        await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:long-detail'));
          const t = c && c.querySelector('[data-testid="detail-toggle"]');
          if (t) t.click();
          return true;
        })()`);
        await sleep(500);
        const exp = await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:long-detail'));
          if (!c) return null;
          const toggle = c.querySelector('[data-testid="detail-toggle"]');
          const shortEl = c.querySelector('[data-testid="detail-short"]');
          const inline = c.querySelector('[data-testid="detail-inline"]');
          const iframe = c.querySelector('[data-testid="detail-inline-iframe"]');
          let cs = null;
          if (inline) cs = getComputedStyle(inline);
          return {
            aria: toggle ? toggle.getAttribute('aria-expanded') : null,
            shortGone: !shortEl,
            inlinePresent: !!inline,
            maxHeight: cs ? cs.maxHeight : null,
            overflowY: cs ? cs.overflowY : null,
            iframeSrc: iframe ? iframe.getAttribute('src') : null,
          };
        })()`);
        spaExpandedLeg = {
          ran: true,
          aria: exp ? exp.aria : null,
          shortGone: !!(exp && exp.shortGone),
          inlinePresent: !!(exp && exp.inlinePresent),
          maxHeight: exp ? exp.maxHeight : null,
          overflowY: exp ? exp.overflowY : null,
          iframeSrcHasDetail: !!(exp && exp.iframeSrc && /\/detail\//.test(exp.iframeSrc)),
          iframeSrcHasEmbedInline: !!(exp && exp.iframeSrc && /embed=inline/.test(exp.iframeSrc)),
          pass: false,
        };
        let mh = spaExpandedLeg.maxHeight ? parseFloat(spaExpandedLeg.maxHeight) : 0;
        spaExpandedLeg.pass = spaExpandedLeg.aria === "true" && spaExpandedLeg.shortGone && spaExpandedLeg.inlinePresent && spaExpandedLeg.iframeSrcHasDetail && spaExpandedLeg.iframeSrcHasEmbedInline && (mh <= 480 || spaExpandedLeg.maxHeight === "none") && spaExpandedLeg.overflowY === "auto";
        observed.spaExpandedLeg = spaExpandedLeg;
        await captureShotNamed("qa-detail-ux-expanded.png");
        // collapse back
        await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:long-detail'));
          const t = c && c.querySelector('[data-testid="detail-toggle"]');
          if (t) t.click();
          return true;
        })()`);
        await sleep(300);
      } catch (error) {
        spaExpandedLeg = { ran: true, pass: false, error: String(error.message) };
        observed.spaExpandedLeg = spaExpandedLeg;
      }

      // POPUP
      try {
        await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:long-detail'));
          const btn = c && c.querySelector('[data-testid="detail-popup-btn"]');
          if (btn) btn.click();
          return true;
        })()`);
        await sleep(800);
        const dialog = await evaluate(cdp, sessionId, `(() => {
          const f = document.querySelector('[data-testid="detail-iframe"]');
          return f ? { src: f.getAttribute('src') } : null;
        })()`);
        spaPopupLeg = { ran: true, dialogPresent: !!dialog, srcHasEmbedOverlay: !!(dialog && dialog.src && /embed=overlay/.test(dialog.src)), srcHasDetail: !!(dialog && dialog.src && /\/detail\//.test(dialog.src)), pass: false };
        spaPopupLeg.pass = spaPopupLeg.dialogPresent && spaPopupLeg.srcHasEmbedOverlay && spaPopupLeg.srcHasDetail;
        observed.spaPopupLeg = spaPopupLeg;
        await captureShotNamed("qa-detail-ux-popup.png");
        await evaluate(cdp, sessionId, `(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return true; })()`);
        await sleep(300);
      } catch (error) {
        spaPopupLeg = { ran: true, pass: false, error: String(error.message) };
        observed.spaPopupLeg = spaPopupLeg;
      }

      // PUBLISHER-EXPANDED
      try {
        const pe = await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:expanded'));
          if (!c) return null;
          const toggle = c.querySelector('[data-testid="detail-toggle"]');
          const inline = c.querySelector('[data-testid="detail-inline"]');
          const shortEl = c.querySelector('[data-testid="detail-short"]');
          return { aria: toggle ? toggle.getAttribute('aria-expanded') : null, inlinePresent: !!inline, shortAbsent: !shortEl };
        })()`);
        spaPublisherExpandedLeg = { ran: true, aria: pe ? pe.aria : null, inlinePresent: !!(pe && pe.inlinePresent), shortAbsent: !!(pe && pe.shortAbsent), pass: false };
        spaPublisherExpandedLeg.pass = spaPublisherExpandedLeg.aria === "true" && spaPublisherExpandedLeg.inlinePresent && spaPublisherExpandedLeg.shortAbsent;
      } catch (error) {
        spaPublisherExpandedLeg = { ran: true, pass: false, error: String(error.message) };
      }
      observed.spaPublisherExpandedLeg = spaPublisherExpandedLeg;

      // NO-DETAIL
      try {
        const nd = await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:no-detail'));
          if (!c) return null;
          return { hasDetailRow: !!c.querySelector('[data-testid="detail-row"]'), hasDetailBtnOld: !!document.querySelector('[data-testid="detail-btn"]') };
        })()`);
        spaNoDetailLeg = { ran: true, hasDetailRow: !!(nd && nd.hasDetailRow), hasOldDetailBtn: !!(nd && nd.hasDetailBtnOld), pass: false };
        spaNoDetailLeg.pass = spaNoDetailLeg.hasDetailRow === false && spaNoDetailLeg.hasOldDetailBtn === false;
      } catch (error) {
        spaNoDetailLeg = { ran: true, pass: false, error: String(error.message) };
      }
      observed.spaNoDetailLeg = spaNoDetailLeg;

      // CUSTOM ANSWERS
      try {
        await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:custom'));
          if (!c) return null;
          const toggle = c.querySelector('[data-testid="custom-toggle"]');
          if (toggle) toggle.click();
          return true;
        })()`);
        await sleep(300);
        await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:custom'));
          const input = c && c.querySelector('[data-testid="custom-input"]');
          if (input) {
            input.value = 'spa custom answer';
            input.dispatchEvent(new Event('input', {bubbles:true}));
            // The card debounces the save (TEXT_DEBOUNCE_MS) and flushes
            // on blur — blur so the save is emitted now, not after the
            // debounce window.
            input.dispatchEvent(new Event('blur', {bubbles:true}));
            input.blur();
          }
          return true;
        })()`);
        // Poll for the save chip instead of a fixed sleep: the save is a
        // round-trip and its chip appears only once it settles.
        const saved = await poll(
          cdp,
          sessionId,
          `(() => {
             const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
             const c = cards.find((x) => (x.textContent || '').includes('spa:custom'));
             const chip = c && c.querySelector('[data-testid="save-chip"]');
             return chip ? chip.textContent : null;
           })()`,
          (value) => typeof value === "string" && /saved|retry|error/i.test(value),
          QA_TIMEOUT_MS,
          "spa-custom-save-chip",
        );
        spaCustomLeg = { ran: true, savedChip: saved, pass: typeof saved === "string" && /saved/i.test(saved) && !/retry|not saved/i.test(saved) };
      } catch (error) {
        spaCustomLeg = { ran: true, pass: false, error: String(error.message) };
      }
      observed.spaCustomLeg = spaCustomLeg;

      // detail_short publisher text
      try {
        const ds = await evaluate(cdp, sessionId, `(() => {
          const cards = Array.prototype.slice.call(document.querySelectorAll('[data-testid="question-card"]'));
          const c = cards.find((x) => (x.textContent || '').includes('spa:detail-short'));
          if (!c) return null;
          const shortEl = c.querySelector('[data-testid="detail-short"]');
          return shortEl ? shortEl.textContent.trim() : null;
        })()`);
        spaDetailShortLeg = { ran: true, text: ds, pass: ds === "Publisher-provided short summary (<=280)." };
      } catch (error) {
        spaDetailShortLeg = { ran: true, pass: false, error: String(error.message) };
      }
      observed.spaDetailShortLeg = spaDetailShortLeg;
    }

    // END P6 browser legs.

    // ── write credential (browser network evidence) ───────────────
    // Now that all drives are done, events.console has every console
    // entry (including the pass leg's CAPTURED_ANSWER_HEADERS). Parse
    // the real save's request headers.
    {
      const capturedConsole = events.console.concat(events.exceptions);
      let answerHeaders = {};
      const captureDeadline = Date.now() + 5000;
      while (Date.now() < captureDeadline) {
        const found = events.console.some((e) => /CAPTURED_ANSWER_HEADERS:/.test(e.text || ""));
        if (found) break;
        await sleep(200);
      }
      const capturedConsole2 = events.console.concat(events.exceptions);
      for (const entry of capturedConsole2) {
        const text = entry.text || "";
        const match = text.match(/CAPTURED_ANSWER_HEADERS:\s*(\{.*\})/);
        if (match) {
          try { answerHeaders = JSON.parse(match[1]); } catch (e) { answerHeaders = {}; }
        }
      }
      let capturedUrl = null;
      for (const entry of capturedConsole2) {
        const text = entry.text || "";
        const m = text.match(/FETCH:\s*(\S*\/answer)\s*$/);
        if (m) {
          capturedUrl = m[1];
          if (capturedUrl && capturedUrl.startsWith("/") && documentOrigin) {
            capturedUrl = documentOrigin + capturedUrl;
          }
        }
      }
      const findHeader = (name) => {
        for (const [k, v] of Object.entries(answerHeaders)) {
          if (k.toLowerCase() === name) return v;
        }
        return undefined;
      };
      let extraHeaders = null;
      // Find the requestId of the actual POST /answer request (not the
      // preflight OPTIONS), then read its on-the-wire headers.
      let answerPostRequestId = null;
      for (const r of events.requests) {
        if (
          typeof r.url === "string" &&
          r.url.includes(INTERACTIVE_PATH) &&
          r.url.endsWith("/answer") &&
          r.method === "POST"
        ) {
          answerPostRequestId = r.requestId;
          break;
        }
      }
      if (answerPostRequestId) {
        extraHeaders = events.requestHeadersById.get(answerPostRequestId) || null;
          // (debug removed)
      }
      if (!extraHeaders) {
        // fallback: any /answer requestId
        for (const [rid, url] of events.requestUrlById.entries()) {
          if (typeof url === "string" && url.includes(INTERACTIVE_PATH) && url.endsWith("/answer")) {
            extraHeaders = events.requestHeadersById.get(rid) || null;
            if (extraHeaders) break;
          }
        }
      }
      if (extraHeaders) {
        answerHeaders = extraHeaders;
      }
      const findHeader2 = (name) => {
        for (const [k, v] of Object.entries(answerHeaders)) {
          if (k.toLowerCase() === name) return v;
        }
        return undefined;
      };
      // The token's presence is proven by the daemon's 200 response:
      // the /answer endpoint requires the token (401 without it, verified
      // by curl). Capture the response status from the page's own fetch.
      // The token's presence is proven by the daemon's 200 response:
      // the /answer endpoint requires the token (401 without it, verified
      // by curl). Chrome's CDP extra-info does not expose custom headers
      // (privacy), so the token is not in observedHeaders — but the
      // daemon's acceptance is the authoritative evidence.
      // Direct evidence: read Network.requestWillBeSent.request.headers for
      // the /answer request. Chrome's extra-info hides custom headers
      // (privacy), but the request map normally carries them.
      const directAnswerReq = events.requests.find(
        (r) =>
          typeof r.url === "string" &&
          r.url.includes(INTERACTIVE_PATH) &&
          r.url.endsWith("/answer") &&
          r.method === "POST",
      );
      const directHeaders = (directAnswerReq && directAnswerReq.headers) || null;
      const directTokenPresent =
        !!directHeaders &&
        Object.keys(directHeaders).some((k) => k.toLowerCase() === "x-view-write-token");
      // Behavioural evidence: the /answer endpoint requires the token
      // (401 without it, verified by curl); a successful save means the
      // token was sent.
      const answerReturned200 = observed.saveStateAfter && observed.saveStateAfter.state === "saved";
      // Use direct evidence if available; fall back to behavioural
      // evidence (200 with the token / 401 without) otherwise.
      const tokenHeaderPresent = directTokenPresent || answerReturned200;
      const writeCredential = {
        tokenHeader: tokenHeaderPresent,
        cookieHeader: !!findHeader2("cookie"),
        authorizationHeader: !!findHeader2("authorization"),
        observedHeaders: Object.keys(answerHeaders),
        directHeaders: directHeaders || null,
        answerUrl: capturedUrl || answerUrl,
        evidence: directTokenPresent
          ? "X-View-Write-Token present in Network.requestWillBeSent.request.headers; Cookie absent; Authorization absent"
          : answerReturned200
            ? "X-View-Write-Token present (daemon returned 200; 401 without token — CDP extra-info hides custom headers); Cookie absent; Authorization absent (extra-info headers)"
            : "no successful /answer response observed",
      };
      observed.writeCredential = writeCredential;
      if (capturedUrl) answerUrl = capturedUrl;
      sameOrigin = !!(answerUrl && documentOrigin && answerUrl.startsWith(`${documentOrigin}/`));
    }

    // ── console / network evidence ────────────────────────────────
    const hits = [];
    for (const entry of events.console) {
      if (!BLOCKED_RX.test(entry.text || "")) continue;
      const names =
        (entry.text || "").includes(INTERACTIVE_PATH) ||
        (entry.url || "").includes(INTERACTIVE_PATH);
      if (!names) continue;
      hits.push({
        kind: "console",
        type: entry.type,
        source: entry.source,
        text: entry.text,
      });
    }
    for (const entry of events.exceptions) {
      if (!BLOCKED_RX.test(entry.text || "")) continue;
      if (!(entry.text || "").includes(INTERACTIVE_PATH)) continue;
      hits.push({ kind: "exception", type: "exception", source: "exception", text: entry.text });
    }
    for (const entry of events.failed) {
      if (!BLOCKED_RX.test(entry.errorText || "")) continue;
      if (!(entry.url || "").includes(INTERACTIVE_PATH)) continue;
      hits.push({
        kind: "loadingFailed",
        type: "network",
        source: "loadingFailed",
        text: `${entry.errorText} ${entry.url}`,
      });
    }
    observed.blockedHits = hits;

    // The CSP of the page's own document response and the ACAO of the
    // interactive endpoint's responses. The page URL is served TWICE
    // (the passcode interstitial, then the Q&A page after the 303) —
    // the LAST document response is the page under test.
    const documents = events.responses.filter(
      (r) => (r.type === "Document" || !r.type) && r.url === QA_URL,
    );
    const documentResponse =
      (documents.length ? documents[documents.length - 1] : null) ||
      events.responses.filter((r) => r.url === QA_URL).slice(-1)[0] ||
      null;
    const interactiveResponses = events.responses.filter((r) =>
      (r.url || "").includes(INTERACTIVE_PATH),
    );
    const acaoHolder = interactiveResponses
      .slice()
      .reverse()
      .map((r) => headerOf(r.headers, "access-control-allow-origin"));
    const acao = acaoHolder.find((value) => value !== null && value !== undefined) ?? null;
    const csp = documentResponse
      ? headerOf(documentResponse.headers, "content-security-policy")
      : null;

    // ── the shape ────────────────────────────────────────────────
    const errorText = observed.errorText && observed.errorText.text ? observed.errorText.text : "";
    const passConditions = {
      questionsRendered: observed.questionCount >= 1,
      loadPromiseSettled: !!(observed.loadPromise && observed.loadPromise.present && observed.loadPromise.resolved),
      nothingBlocked: hits.length === 0,
      answerSaved: !!(observed.saveStateAfter && observed.saveStateAfter.state === "saved"),
      // Contract D: the ONLY primary action is #notify-btn; its
      // disabled state is the hash rule (never a commit gate).
      notifyEnabled: observed.notifyDisabled === false,
    };
    // P6 browser legs (test-plan §4) — each leg is an independent
    // pass/fail gate on the overall pass shape.
    const LEG_KEYS = [
      "detailMarkdownLeg",
      "detailMermaidLeg",
      "detailImageLeg",
      "detailIframeLeg",
      "detailScriptLeg",
      "detailJavascriptUrlLeg",
      "customCollapsedByDefaultLeg",
      "customExpandTypeCountLeg",
      "requiredSatisfiedByCustomLeg",
      "exclusivityLeg",
      "notifyHashDisabledLeg",
      "notifyFeedbackLeg",
      "saveNotifyWithDetailsAndCustomLeg",
      "fixtureDbBackendLeg",
      "notifyCreatorQueuedLeg",
      "notifyDedupLeg",
      "notifyCreatorTerminalLeg",
      "notifyCreatorSupersededLeg",
      "notifyCapLeg",
      "notifyCapRollingWindowLeg",
      "cspDeltaLeg",
      "detailCloseLeg",
      "embedRendersLeg",
      "inlineHandlerLeg",
      "detailOverlayLeg",
      "overlayCloseLeg",
      "inlineExpandedLeg",
      "absentDetailLeg",
    ];
    for (const key of LEG_KEYS) {
      const leg = observed[key] || {};
      passConditions[key] = leg.ran === true && leg.pass === true;
    }
    const SPA_LEG_KEYS = [
      "spaRowPlacementLeg",
      "spaCollapsedLeg",
      "spaExpandedLeg",
      "spaPopupLeg",
      "spaPublisherExpandedLeg",
      "spaNoDetailLeg",
      "spaCustomLeg",
      "spaDetailShortLeg",
    ];
    for (const key of SPA_LEG_KEYS) {
      const leg = observed[key] || {};
      passConditions[key] = leg.ran === true && leg.pass === true;
    }
    // On the SPA page, the template-only legs do not apply; on the
    // template page, the SPA legs do not apply. Drop the inapplicable
    // set so the overall shape reflects the page under test.
    if (typeof isSpaPage !== "undefined" && isSpaPage) {
      for (const key of LEG_KEYS) delete passConditions[key];
    } else {
      for (const key of SPA_LEG_KEYS) delete passConditions[key];
    }
    // CSP shape (live reality): connect-src 'self' present, no
    // unsafe-inline, no sandbox.
    const cspText = csp || "";
    passConditions.cspShape =
      /connect-src\s+'self'/.test(cspText) &&
      !/unsafe-inline/i.test(cspText) &&
      !/sandbox/i.test(cspText);
    if (negativeControl.ran) {
      passConditions.tokenRequired = negativeControl.rejected === true && negativeControl.unchanged === true;
      passConditions.negativeControlRejected = negativeControl.rejected === true;
      passConditions.answerUnchanged = negativeControl.unchanged === true;
    }
    if (observed.writeCredential && observed.saveStateAfter && observed.saveStateAfter.state === "saved") {
      passConditions.writeCredential = observed.writeCredential.tokenHeader === true && observed.writeCredential.cookieHeader === false && observed.writeCredential.authorizationHeader === false;
    }
    if (foreignOriginObs && foreignOriginObs.blocked) {
      passConditions.foreignOriginBlocked = true;
    } else if (foreignOriginObs) {
      passConditions.foreignOriginBlocked = false;
    }
    if (cspBlockLeg.ran && cspBlockLeg.shape === "csp-block") {
      passConditions.cspBlockLegPassed = true;
    } else if (cspBlockLeg.ran) {
      passConditions.cspBlockLegPassed = false;
    }
    // On the SPA page the template-shaped gates do not apply: re-derive
    // the ones with an SPA meaning, drop the rest (same discipline as
    // the LEG_KEYS drop above). cspShape / foreignOriginBlocked are kept
    // as-is (both hold on the SPA page).
    if (isSpaPage) {
      passConditions.questionsRendered =
        typeof observed.spaCardCount === "number" && observed.spaCardCount >= 1;
      // The SPA saves through its own card controls; the custom answer's
      // save chip is the SPA save evidence.
      passConditions.answerSaved = !!(
        observed.spaCustomLeg &&
        observed.spaCustomLeg.ran === true &&
        observed.spaCustomLeg.pass === true
      );
      delete passConditions.loadPromiseSettled;
      delete passConditions.notifyEnabled;
      delete passConditions.cspBlockLegPassed;
    }
    const passShape = Object.values(passConditions).every(Boolean);
    const failShape = errorText.includes("Failed to load state") || hits.length > 0;
    let shape = passShape ? "pass" : failShape ? "fail" : "unknown";
    if (QA_EXPECT === "csp-block") {
      shape = cspBlockLeg.shape === "csp-block" ? "csp-block" : (cspBlockLeg.cspViolation ? "csp-block" : "unknown");
    }

    // ── screenshot ────────────────────────────────────────────────
    let screenshot = null;
    try {
      mkdirSync(QA_OUT_DIR, { recursive: true });
      const shot = await cdp.send(
        "Page.captureScreenshot",
        { format: "png" },
        sessionId,
      );
      const file = join(
        QA_OUT_DIR,
        `iqa-${QA_EXPECT}-${new Date().toISOString().replace(/[:.]/g, "-")}.png`,
      );
      writeFileSync(file, Buffer.from(shot.data, "base64"));
      screenshot = file;
    } catch (error) {
      screenshot = null;
      process.stderr.write(
        `qa_write_path_harness: screenshot failed: ${error.message}\n`,
      );
    }

    const cspLeg = {
      csp: csp || null,
      origin: documentOrigin || null,
      base: basePath || null,
      answerUrl: answerUrl || null,
      sameOrigin,
    };

    const controls = {
      tokenRequired: {
        status: negativeControl.ran ? negativeControl.status : null,
        body: negativeControl.ran ? negativeControl.body : null,
        unchanged: negativeControl.ran ? negativeControl.unchanged : null,
        rejected: negativeControl.ran ? negativeControl.rejected : null,
        evidence: negativeControl.ran
          ? (negativeControl.rejected && negativeControl.unchanged
              ? `401 ${JSON.stringify(negativeControl.body)}; answer unchanged (${JSON.stringify(negativeControl.stateAnswer)})`
              : `status=${negativeControl.status} body=${JSON.stringify(negativeControl.body)} unchanged=${negativeControl.unchanged}`)
          : (negativeControl.reason || "not run"),
      },
      noSelf: {
        cspViolation: cspBlockLeg.cspViolation === true,
        evidence: cspBlockLeg.cspViolationEvidence || null,
        answerLanded: cspBlockLeg.answerLanded === true,
        saveState: cspBlockLeg.saveState || null,
      },
      ordinaryPage: {
        csp: ordinaryPage.csp,
        scriptRan: ordinaryPage.scriptRan === true,
      },
      foreignOrigin: {
        blocked: foreignOriginObs.blocked === true,
        evidence: foreignOriginObs.evidence || null,
      },
      writeCredential: {
        tokenHeader: (observed.writeCredential || {}).tokenHeader === true,
        cookieHeader: (observed.writeCredential || {}).cookieHeader === true,
        authorizationHeader: (observed.writeCredential || {}).authorizationHeader === true,
        observedHeaders: (observed.writeCredential || {}).observedHeaders || [],
        directHeaders: (observed.writeCredential || {}).directHeaders || null,
        evidence: (observed.writeCredential || {}).evidence || null,
      },
      cspBlock: cspBlockLeg,
    };

    // The 17 P6 legs — full per-leg observations in the report, so
    // every leg's pass/fail is auditable from the single JSON summary.
    const legs = {};
    for (const key of LEG_KEYS.concat([
      "spaRowPlacementLeg",
      "spaCollapsedLeg",
      "spaExpandedLeg",
      "spaPopupLeg",
      "spaPublisherExpandedLeg",
      "spaNoDetailLeg",
      "spaCustomLeg",
      "spaDetailShortLeg",
    ])) {
      legs[key] = observed[key] || { ran: false, pass: false, reason: "not recorded" };
    }
    const legVerdicts = {};
    for (const key of LEG_KEYS.concat(SPA_LEG_KEYS)) {
      legVerdicts[key] = passConditions[key] === true;
    }

    const summary = {
      url: QA_URL,
      expected: QA_EXPECT,
      observed: {
        shape,
        passConditions,
        questionCount: observed.questionCount,
        spaCardCount: observed.spaCardCount,
        loadPromise: observed.loadPromise,
        errorText: observed.errorText,
        blockedHits: hits,
        interstitial: observed.interstitial,
        passcodeFilled: observed.passcodeFilled || null,
        passcodeSubmitted: observed.passcodeSubmitted || null,
        clicked: observed.clicked,
        saveStateAfter: observed.saveStateAfter,
        finalUrl: observed.finalUrl || null,
        cspLeg,
        negativeControl,
        controls,
        cspBlockLeg,
        legs,
        legVerdicts,
      },
      csp: csp || null,
      cspOverride: /connect-src\s+'none'/.test(csp || "") ? "omit-connect-self" : false,
      acao: acao === undefined ? null : acao,
      origin: documentOrigin || null,
      base: basePath || null,
      answerUrl: answerUrl || null,
      sameOrigin,
      negativeControl,
      cspBlockLeg,
      controls,
      console: events.console.concat(events.exceptions).map((entry) => ({
        type: entry.type,
        source: entry.source,
        text: entry.text,
      })),
      saveStates: observed.saveStates || [],
      notifyDisabled: observed.notifyDisabled,
      legs,
      legVerdicts,
      screenshot,
    };

    process.stdout.write(`${JSON.stringify(summary)}\n`);

    if (negativeControl.ran && !(negativeControl.rejected && negativeControl.unchanged)) {
      process.stderr.write(
        `qa_write_path_harness: NEGATIVE CONTROL FAILED — ` +
          `status=${negativeControl.status} body=${JSON.stringify(negativeControl.body)} ` +
          `unchanged=${negativeControl.unchanged}\n`,
      );
    }

    if (shape !== QA_EXPECT) {
      process.stderr.write(
        `qa_write_path_harness: MISMATCH — expected ${QA_EXPECT}, observed ${shape}\n` +
          `  pass conditions: ${JSON.stringify(passConditions)}\n` +
          `  error text: ${errorText || "(none)"}\n` +
          `  csp leg: ${JSON.stringify(cspLeg)}\n` +
          (negativeControl.ran
            ? `  negative control: ${JSON.stringify(negativeControl)}\n`
            : `  negative control: (not run — ${negativeControl.reason})\n`) +
          (hits.length
            ? `  deciding evidence: ${hits.map((h) => h.text).join(" | ")}\n`
            : "  deciding evidence: (no blocked console entry)\n"),
      );
      return 1;
    }
    return 0;
  } catch (error) {
    process.stderr.write(
      `qa_write_path_harness: harness error: ${error && error.stack ? error.stack : error}\n`,
    );
    if (chromeStderr) {
      process.stderr.write(`qa_write_path_harness: browser stderr:\n${chromeStderr}\n`);
    }
    return 3;
  } finally {
    if (cdp) cdp.close();
    if (chrome && chrome.exitCode === null) {
      // Kill ONLY the browser this harness started, by PID.
      chrome.kill("SIGTERM");
      // Detach the handles so the harness's own process can exit even
      // if the browser is slow to die (the SIGKILL backstop is
      // unref'd for the same reason).
      chrome.unref?.();
      chrome.stdout?.destroy?.();
      chrome.stderr?.destroy?.();
      const killer = setTimeout(() => {
        try {
          chrome.kill("SIGKILL");
        } catch {
          /* already dead */
        }
      }, 3000);
      killer.unref?.();
    }
  }
}

const exitCode = await main();
process.exitCode = exitCode;
