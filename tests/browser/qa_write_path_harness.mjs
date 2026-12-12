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
 * and the commit button became enabled.
 *
 * The FAIL shape: the page's error div says "Failed to load state"
 * and/or the console carries a CORS / preflight / CSP error naming
 * the `/interactive/` endpoint.
 */

import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

// ── configuration ───────────────────────────────────────────────────

const QA_URL = process.env.QA_URL || "";
const QA_PASSCODE = process.env.QA_PASSCODE || "";
const QA_EXPECT = (process.env.QA_EXPECT || "pass").toLowerCase();
const QA_OUT_DIR = process.env.QA_OUT_DIR || "/tmp";
const QA_CDP_PORT = Number(process.env.QA_CDP_PORT || 9333);
const QA_TIMEOUT_MS = Number(process.env.QA_TIMEOUT_MS || 30000);
const CHROME_BIN =
  process.env.CHROME_BIN ||
  join(homedir(), ".cache/ms-playwright/chromium-1223/chrome-linux64/chrome");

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
    requestUrlById: new Map(),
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
  if (!["pass", "fail"].includes(QA_EXPECT)) {
    process.stderr.write(
      `qa_write_path_harness: QA_EXPECT must be pass|fail (got ${QA_EXPECT})\n`,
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
  const observed = {};

  try {
    const version = await waitForDevtools(QA_CDP_PORT, QA_TIMEOUT_MS);
    cdp = await Cdp.connect(version.webSocketDebuggerUrl);

    cdp.on((msg) => {
      const method = msg.method;
      const params = msg.params || {};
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
          events.requests.push({ url: request.url, method: request.method });
          events.requestUrlById.set(params.requestId, request.url);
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

    const questionCount = await poll(
      cdp,
      sessionId,
      `document.querySelectorAll('.question').length`,
      (value) => typeof value === "number" && value >= 1,
      QA_TIMEOUT_MS,
      "questions",
    );
    observed.questionCount = typeof questionCount === "number" ? questionCount : 0;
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
    observed.saveStates = await evaluate(cdp, sessionId, saveStateExpr).catch(() => []);

    observed.commitDisabled = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const btn = document.getElementById('commit-btn');
         return btn ? !!btn.disabled : null;
       })()`,
    ).catch(() => null);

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
      (r) => r.type === "Document" || (!r.type && r.url === QA_URL),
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
      commitEnabled: observed.commitDisabled === false,
    };
    const passShape = Object.values(passConditions).every(Boolean);
    const failShape = errorText.includes("Failed to load state") || hits.length > 0;
    const shape = passShape ? "pass" : failShape ? "fail" : "unknown";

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

    const summary = {
      url: QA_URL,
      expected: QA_EXPECT,
      observed: {
        shape,
        passConditions,
        questionCount: observed.questionCount,
        loadPromise: observed.loadPromise,
        errorText: observed.errorText,
        blockedHits: hits,
        interstitial: observed.interstitial,
        passcodeFilled: observed.passcodeFilled || null,
        passcodeSubmitted: observed.passcodeSubmitted || null,
        clicked: observed.clicked,
        saveStateAfter: observed.saveStateAfter,
        finalUrl: observed.finalUrl || null,
      },
      csp: csp || null,
      acao: acao === undefined ? null : acao,
      console: events.console.concat(events.exceptions).map((entry) => ({
        type: entry.type,
        source: entry.source,
        text: entry.text,
      })),
      saveStates: observed.saveStates || [],
      commitDisabled: observed.commitDisabled,
      screenshot,
    };

    process.stdout.write(`${JSON.stringify(summary)}\n`);

    if (shape !== QA_EXPECT) {
      process.stderr.write(
        `qa_write_path_harness: MISMATCH — expected ${QA_EXPECT}, observed ${shape}\n` +
          `  pass conditions: ${JSON.stringify(passConditions)}\n` +
          `  error text: ${errorText || "(none)"}\n` +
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
