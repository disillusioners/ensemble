#!/usr/bin/env node
/**
 * qa-app host-fallback proof (S2 / R2 — "no black pages").
 *
 * The R2 problem this proves: the Angular shell boots only where the qa-app asset
 * root is served (the public-surface sidecar). On the MAIN host the HTML is served
 * but `entry.js` / `entry.css` 404 ⇒ a BLANK page, and the server-side notice
 * cannot see it (its bundle check is a DISK check while the bundle is not
 * FETCHABLE). The boot guard lives in the SERVED HTML, in <head>, before any body
 * resource is requested.
 *
 * Two modes, both at BOTH viewports (desktop 1280x800 + mobile 390x844):
 *   FAILURE mode — entry.js + entry.css 404 ⇒ the guard must reveal the fallback
 *                  (F1–F9).
 *   CONTROL mode  — assets 200 + a mock /state ⇒ the app boots and the guard must
 *                  stay inert (C1–C4).
 *
 * TWO DIVERGENCES from qa-app-hydration-proof.mjs (deliberate, S2/F6):
 *   1. SUBSTITUTION — the hydration proof does three split().join() passes, which
 *      consume a prefix-extended placeholder. This script does ONE boundary-aware
 *      pass (exact standalone tokens only, the same semantics as the daemon's
 *      serve-time finalizer) and then ASSERTS the prefix-family residual property:
 *      the served HTML must carry NO __CSP_NONCE / __VIEWS_ORIGIN substring. A
 *      malformed placeholder therefore FAILS the proof — that is the security
 *      backstop, not a nuisance.
 *   2. CSP — the hydration proof's literal omits `frame-ancestors 'none'`. This
 *      script uses the EXACT shell CSP value, copied from the source of truth
 *      daemon/routers/live_views.py (_shell_csp_value).
 *
 * No new npm dependencies: every import below is a node: builtin or an already
 * declared dependency (playwright).
 */
import { randomBytes } from 'node:crypto';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright';

const HERE = dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = join(HERE, '..');
const OUT_DIR = join(FRONTEND_ROOT, 'dist', 'frontend', 'browser', 'qa-app');
const SHELL_PATH = join(OUT_DIR, 'index.html');

const VIEW_ID = 'proofview';
const TOKEN = 'proof-token-0f1e2d3c4b5a';
const SHELL_ROUTE = '/views/public/reports/qa-proof.html';
/** F8 — a path the public surface does NOT serve ⇒ message-only, no link. */
const NON_PUBLIC_ROUTE = '/reports/qa-proof.html';
/** F10 — the document NEVER completes parsing (the response is never finished). */
const HANG_ROUTE = '/views/public/reports/qa-hang.html';
/** F11 — the body arrives AFTER the head-parse timer already fired. */
const HANG_COMPLETE_ROUTE = '/views/public/reports/qa-hang-complete.html';
const HANG_COMPLETE_DELAY_MS = 5000;
/** The entry bundle arrives late — the fallback shows first, then the app boots. */
const SLOW_ASSET_DELAY_MS = 3000;
const QUERY = '?utm=probe';
const DEPLOY_PREFIX = '/views/public/qa-app/';
const API_BASE = '/views/public/interactive/' + VIEW_ID;
const VIEWS_ORIGIN = 'https://view.ensem.dev';

const TITLE_TEXT = 'This Q&A page could not load';
const BODY_TEXT = 'The interactive view could not be displayed on this host.';

/**
 * The EXACT shell CSP value — copied from daemon/routers/live_views.py
 * (_shell_csp_value). The directive order is part of the contract.
 */
function shellCspValue(nonce) {
  return [
    "default-src 'none'",
    "script-src 'self' 'nonce-" + nonce + "'",
    "style-src 'self' 'nonce-" + nonce + "'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "frame-src 'self'",
    "worker-src 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
  ].join('; ');
}

/**
 * ONE boundary-aware substitution pass over the placeholders (exact standalone
 * tokens only — never a prefix-extended one), then the fail-closed residual check.
 */
const PLACEHOLDER_RE = /(?<![A-Za-z0-9_])(__CSP_NONCE__|__VIEWS_ORIGIN__|__VIEW_ID__|__TOKEN__)(?![A-Za-z0-9_])/g;

function finalizeShell(html, nonce) {
  const values = {
    __CSP_NONCE__: nonce,
    __VIEWS_ORIGIN__: JSON.stringify(VIEWS_ORIGIN),
    __VIEW_ID__: JSON.stringify(VIEW_ID),
    __TOKEN__: JSON.stringify(TOKEN),
  };
  const served = html.replace(PLACEHOLDER_RE, (match) => values[match]);
  const residual = ['__CSP_NONCE', '__VIEWS_ORIGIN'].filter((family) => served.includes(family));
  if (residual.length > 0) {
    throw new Error('refusing to serve: residual placeholder family in the shell: ' + residual.join(', '));
  }
  return served;
}

const now = new Date().toISOString();
const questions = [
  {
    id: 'q1',
    ordinal: 1,
    text: 'Which area hurts most?',
    answer_type: 'single',
    required: true,
    recommended_option: 'Leg',
    options: ['Arm', 'Leg'],
    answer: 'Leg',
    saved_at: now,
    has_detail: false,
    detail_short: null,
    detail_visibility: 'collapsed',
  },
  {
    id: 'q2',
    ordinal: 2,
    text: 'Anything else the creator should know?',
    answer_type: 'text',
    required: false,
    recommended_option: null,
    options: [],
    answer: 'something',
    saved_at: now,
    has_detail: false,
    detail_short: null,
    detail_visibility: 'expanded',
  },
];

function currentState() {
  return {
    view_id: VIEW_ID,
    title: 'Q&A',
    creator_agent_id: 'creator-proof',
    questions: questions,
    commit: { state: 'none', committed_at: null, answer_set_hash: null },
    required_total: questions.filter((q) => q.required).length,
    required_answered: questions.filter((q) => q.required).length,
    can_commit: true,
    answer_set_hash: 'proof-hash',
    last_notified_hash: null,
    last_notified_at: null,
  };
}

const MIME = {
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
};

/** Responses that are deliberately never finished — they must be destroyed. */
const hangingResponses = [];

function buildServer(mode) {
  const assetsAvailable = mode !== 'failure';
  return createServer(async function (req, res) {
    const url = new URL(req.url || '/', 'http://127.0.0.1');
    const path = url.pathname;
    const method = req.method || 'GET';

    if (method === 'GET' && (path === HANG_ROUTE || path === HANG_COMPLETE_ROUTE)) {
      // SEC-N1 / F10 / F11: the head is delivered, the body is not (yet).
      const nonce = randomBytes(18).toString('base64');
      let html;
      try {
        html = finalizeShell(readFileSync(SHELL_PATH, 'utf8'), nonce);
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end(String(err));
        return;
      }
      const headEnd = html.indexOf('</head>');
      const head = html.slice(0, headEnd + '</head>'.length);
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': shellCspValue(nonce),
        'Cross-Origin-Opener-Policy': 'same-origin',
        'X-Content-Type-Options': 'nosniff',
        'Referrer-Policy': 'no-referrer',
        'Cache-Control': 'no-store',
      });
      res.write(head);
      hangingResponses.push(res);
      if (path === HANG_COMPLETE_ROUTE) {
        // The body arrives AFTER the head-parse timer has already fired: the
        // DOMContentLoaded path then runs the same idempotent render again.
        setTimeout(function () {
          res.write(html.slice(headEnd + '</head>'.length));
          res.end();
        }, HANG_COMPLETE_DELAY_MS);
      }
      // HANG_ROUTE: the response is never finished — the document never reaches
      // DOMContentLoaded, so neither the deferred render nor the boot clock runs.
      return;
    }

    if (method === 'GET' && (path === SHELL_ROUTE || path === NON_PUBLIC_ROUTE)) {
      const nonce = randomBytes(18).toString('base64');
      let html;
      try {
        html = finalizeShell(readFileSync(SHELL_PATH, 'utf8'), nonce);
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end(String(err));
        return;
      }
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': shellCspValue(nonce),
        'Cross-Origin-Opener-Policy': 'same-origin',
        'X-Content-Type-Options': 'nosniff',
        'Referrer-Policy': 'no-referrer',
        'Cache-Control': 'no-store',
        'Content-Length': Buffer.byteLength(html),
      });
      res.end(html);
      return;
    }

    if (method === 'GET' && path.startsWith(DEPLOY_PREFIX)) {
      if (!assetsAvailable) {
        // FAILURE MODE — the main host: the asset root is not served here.
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('not found');
        return;
      }
      const rel = normalize(path.slice(DEPLOY_PREFIX.length)).replace(/^([.][.][/\\])+/, '');
      const filePath = join(OUT_DIR, rel);
      if (!filePath.startsWith(OUT_DIR + sep) || !existsSync(filePath) || !statSync(filePath).isFile()) {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('not found');
        return;
      }
      const body = readFileSync(filePath);
      const headers = {
        'Content-Type': MIME[extname(filePath)] || 'application/octet-stream',
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'public, max-age=31536000, immutable',
        'Content-Length': body.length,
      };
      if (mode === 'slow' && path.endsWith('/entry.js')) {
        // The entry bundle arrives late: the fallback shows first, the app boots
        // afterwards — the late-boot self-heal must remove the fallback.
        setTimeout(function () {
          res.writeHead(200, headers);
          res.end(body);
        }, SLOW_ASSET_DELAY_MS);
        return;
      }
      res.writeHead(200, headers);
      res.end(body);
      return;
    }

    if (path.startsWith(API_BASE)) {
      const token = req.headers['x-view-write-token'] || null;
      const rest = path.slice(API_BASE.length);
      if (method === 'GET' && /^\/detail\/\d+$/.test(rest)) {
        const html = '<!doctype html><html><body><p>detail</p></body></html>';
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Content-Length': Buffer.byteLength(html) });
        res.end(html);
        return;
      }
      if (token !== TOKEN) {
        res.writeHead(401, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ error: 'token_required' }));
        return;
      }
      if (method === 'GET' && rest === '/state') {
        const body = JSON.stringify(currentState());
        res.writeHead(200, {
          'Content-Type': 'application/json; charset=utf-8',
          'Cache-Control': 'no-store',
          'Content-Length': Buffer.byteLength(body),
        });
        res.end(body);
        return;
      }
      res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: 'not_found' }));
      return;
    }

    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('not found');
  });
}

/**
 * In-page sampler: records the page-clock time at which the fallback container
 * became visible (performance.now() is relative to the navigation start). Installed
 * before the navigation so the very first render of the fallback is captured.
 */
async function installFallbackSampler(page) {
  await page.addInitScript(() => {
    window.__fallbackSeenAt = null;
    const tick = () => {
      if (window.__fallbackSeenAt === null) {
        const el = document.getElementById('ens-qa-boot-fallback');
        if (el !== null && !el.hasAttribute('hidden')) {
          window.__fallbackSeenAt = performance.now();
        }
      }
      setTimeout(tick, 25);
    };
    tick();
  });
}

const CSP_VIOLATION_RE = /Content Security Policy|Refused to|violat/i;

function collectConsole(page) {
  const entries = [];
  page.on('console', (msg) => entries.push({ type: msg.type(), text: msg.text() }));
  page.on('pageerror', (err) => entries.push({ type: 'pageerror', text: String(err) }));
  return entries;
}

/** Failure mode: the entry bundle 404s ⇒ the guard must reveal the fallback. */
async function runFailureMode(browser, name, viewport, base) {
  const context = await browser.newContext({ viewport: viewport });
  const page = await context.newPage();
  await installFallbackSampler(page);
  const consoleEntries = collectConsole(page);

  const url = base + SHELL_ROUTE + QUERY;
  const response = await page.goto(url, { waitUntil: 'load' });
  const status = response.status();
  const headers = response.headers();
  const servedHtml = await response.text();

  await page.waitForSelector('[data-testid="qa-boot-fallback"]', { state: 'visible', timeout: 20000 });

  const fallback = page.locator('[data-testid="qa-boot-fallback"]');
  const visible = await fallback.isVisible();
  const stillHidden = await fallback.evaluate((el) => el.hasAttribute('hidden'));
  const title = ((await page.locator('[data-testid="qa-boot-fallback-title"]').textContent()) || '').trim();
  const body = ((await page.locator('[data-testid="qa-boot-fallback-body"]').textContent()) || '').trim();
  const anchor = page.locator('[data-testid="qa-boot-fallback-link"]');
  const href = await anchor.getAttribute('href');
  const linkRowVisible = await page.locator('[data-testid="qa-boot-fallback-link-row"]').isVisible();
  const nolinkVisible = await page.locator('[data-testid="qa-boot-fallback-nolink"]').isVisible();
  const qaRootChildren = await page.locator('qa-root').evaluate((el) => el.childElementCount);
  const qaRootHeight = await page.locator('qa-root').evaluate((el) => el.getBoundingClientRect().height);
  const cspViolations = consoleEntries.filter((entry) => CSP_VIOLATION_RE.test(entry.text));
  const fallbackSeenAt = await page.evaluate(() => window.__fallbackSeenAt);

  // F8 — the same shell on a path the public surface does not serve ⇒ message only.
  const nonPublicPage = await context.newPage();
  const nonPublicConsole = collectConsole(nonPublicPage);
  await nonPublicPage.goto(base + NON_PUBLIC_ROUTE + QUERY, { waitUntil: 'load' });
  await nonPublicPage.waitForSelector('[data-testid="qa-boot-fallback"]', { state: 'visible', timeout: 20000 });
  const nonPublicHref = await nonPublicPage.locator('[data-testid="qa-boot-fallback-link"]').getAttribute('href');
  const nonPublicLinkRowVisible = await nonPublicPage
    .locator('[data-testid="qa-boot-fallback-link-row"]')
    .isVisible();
  const nonPublicNolinkVisible = await nonPublicPage
    .locator('[data-testid="qa-boot-fallback-nolink"]')
    .isVisible();
  await nonPublicPage.close();

  await context.close();

  const expectedHref = VIEWS_ORIGIN + SHELL_ROUTE + QUERY;
  const cspHeader = headers['content-security-policy'] || '';
  const nonceMatch = /'nonce-([^']+)'/.exec(cspHeader);
  const expectedCsp = nonceMatch === null ? '' : shellCspValue(nonceMatch[1]);

  return {
    viewport: name,
    viewportSize: viewport,
    mode: 'failure',
    F1_fallbackVisible: visible === true && stillHidden === false,
    F2_pinnedLiterals: title === TITLE_TEXT && body === BODY_TEXT,
    F3_hrefExact: href === expectedHref,
    F4_noCspConsoleEntries: cspViolations.length === 0,
    F5_qaRootEmpty: qaRootChildren === 0,
    F6_qaRootHeightZero: qaRootHeight === 0,
    F7_response200AndExactCsp:
      status === 200 && cspHeader === expectedCsp && cspHeader.includes("'nonce-"),
    F8_nonPublicPathMessageOnly:
      nonPublicHref === null && nonPublicLinkRowVisible === false && nonPublicNolinkVisible === true,
    F9_noResidualPlaceholder:
      !servedHtml.includes('__CSP_NONCE') && !servedHtml.includes('__VIEWS_ORIGIN'),
    details: {
      title: title,
      body: body,
      href: href,
      expectedHref: expectedHref,
      linkRowVisible: linkRowVisible,
      nolinkVisible: nolinkVisible,
      qaRootChildren: qaRootChildren,
      qaRootHeight: qaRootHeight,
      status: status,
      fallbackSeenAtMs: fallbackSeenAt,
      cspHeader: cspHeader,
      expectedCsp: expectedCsp,
      nonPublicHref: nonPublicHref,
      nonPublicLinkRowVisible: nonPublicLinkRowVisible,
      nonPublicNolinkVisible: nonPublicNolinkVisible,
      consoleEntries: consoleEntries,
      cspViolations: cspViolations,
      nonPublicConsoleEntries: nonPublicConsole,
    },
  };
}

/** Control mode: the bundle loads and the app boots ⇒ the guard stays inert. */
async function runControlMode(browser, name, viewport, base) {
  const context = await browser.newContext({ viewport: viewport });
  const page = await context.newPage();
  const consoleEntries = collectConsole(page);

  const response = await page.goto(base + SHELL_ROUTE + QUERY, { waitUntil: 'commit' });

  // C4 — sample the container while the app boots: it must never become visible.
  let everVisible = false;
  let samples = 0;
  const deadline = Date.now() + 20000;
  let booted = false;
  while (Date.now() < deadline) {
    const state = await page
      .evaluate(() => {
        const el = document.getElementById('ens-qa-boot-fallback');
        if (el === null) {
          return 'absent';
        }
        if (el.hasAttribute('hidden')) {
          return 'hidden';
        }
        return el.getBoundingClientRect().height > 0 ? 'visible' : 'present';
      })
      .catch(() => 'unavailable');
    samples += 1;
    if (state === 'visible') {
      everVisible = true;
    }
    if ((await page.locator('[data-testid="question-card"]').count()) > 0) {
      booted = true;
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }

  const fallbackCount = await page.locator('[data-testid="qa-boot-fallback"]').count();
  const fallbackVisible = fallbackCount > 0 ? await page.locator('[data-testid="qa-boot-fallback"]').isVisible() : false;
  const fallbackHidden =
    fallbackCount === 0
      ? true
      : await page.locator('[data-testid="qa-boot-fallback"]').evaluate((el) => el.hasAttribute('hidden'));
  const questionCards = await page.locator('[data-testid="question-card"]').count();
  const errorEntries = consoleEntries.filter((entry) => entry.type === 'error' || entry.type === 'pageerror');

  await context.close();

  return {
    viewport: name,
    viewportSize: viewport,
    mode: 'control',
    C1_containerHiddenOrAbsent: fallbackVisible === false && fallbackHidden === true,
    C2_questionCardExists: questionCards > 0,
    C3_zeroConsoleErrors: errorEntries.length === 0,
    C4_neverVisibleDuringBoot: everVisible === false,
    details: {
      booted: booted,
      samples: samples,
      fallbackCount: fallbackCount,
      fallbackVisible: fallbackVisible,
      fallbackHidden: fallbackHidden,
      questionCards: questionCards,
      errorEntries: errorEntries,
      consoleEntries: consoleEntries,
      status: response.status(),
    },
  };
}

/**
 * SEC-N1 / F10 / F11 — the document that never finishes parsing.
 *
 * F10: a response that is never finished never reaches DOMContentLoaded, so the
 *      deferred render and the 8 s boot clock both stay silent. The head-parse
 *      timer must still reveal the fallback (the container is created when the
 *      body does not exist — DOM APIs only).
 * F11: the same head, with the body arriving AFTER the head-parse timer already
 *      fired: the DOMContentLoaded path runs the same idempotent render again and
 *      the container must still exist EXACTLY ONCE.
 */
async function runHangMode(browser, name, viewport, base) {
  const context = await browser.newContext({ viewport: viewport });

  // ---- F10: the response is never finished ----
  const page = await context.newPage();
  await installFallbackSampler(page);
  const consoleEntries = collectConsole(page);
  const started = Date.now();
  await page.goto(base + HANG_ROUTE + QUERY, { waitUntil: 'commit' });
  await page.waitForSelector('[data-testid="qa-boot-fallback"]', { state: 'visible', timeout: 20000 });
  const elapsed = Date.now() - started;
  const visible = await page.locator('[data-testid="qa-boot-fallback"]').isVisible();
  const count = await page.evaluate(() => document.querySelectorAll('#ens-qa-boot-fallback').length);
  const readyState = await page.evaluate(() => document.readyState);
  const bodyPresent = await page.evaluate(() => document.body !== null);
  const fallbackSeenAt = await page.evaluate(() => window.__fallbackSeenAt);
  await page.close();

  // ---- F11: the body arrives after the head-parse timer already fired ----
  const page2 = await context.newPage();
  await installFallbackSampler(page2);
  const consoleEntries2 = collectConsole(page2);
  const startedComplete = Date.now();
  await page2.goto(base + HANG_COMPLETE_ROUTE + QUERY, { waitUntil: 'commit' });
  await page2.waitForSelector('[data-testid="qa-boot-fallback"]', { state: 'visible', timeout: 20000 });
  const elapsedComplete = Date.now() - startedComplete;
  const countBeforeDcl = await page2.evaluate(() => document.querySelectorAll('#ens-qa-boot-fallback').length);
  // Wait for the document to finish parsing (the DOMContentLoaded path runs).
  await page2.waitForFunction(() => document.readyState !== 'loading', null, { timeout: 20000 });
  await page2.waitForTimeout(500);
  const countAfterDcl = await page2.evaluate(() => document.querySelectorAll('#ens-qa-boot-fallback').length);
  const visibleAfterDcl = await page2.locator('[data-testid="qa-boot-fallback"]').isVisible();
  const fallbackSeenAtComplete = await page2.evaluate(() => window.__fallbackSeenAt);
  await page2.close();

  await context.close();

  return {
    viewport: name,
    viewportSize: viewport,
    mode: 'hang',
    F10_fallbackVisibleWithoutParseCompletion: visible === true,
    F11_singleContainerAfterDcl: countAfterDcl === 1 && countBeforeDcl === 1,
    details: {
      elapsedMs: elapsed,
      elapsedCompleteMs: elapsedComplete,
      fallbackSeenAtMs: fallbackSeenAt,
      fallbackSeenAtCompleteMs: fallbackSeenAtComplete,
      readyState: readyState,
      bodyPresent: bodyPresent,
      containerCount: count,
      containerCountBeforeDcl: countBeforeDcl,
      containerCountAfterDcl: countAfterDcl,
      visibleAfterDcl: visibleAfterDcl,
      consoleEntries: consoleEntries,
      consoleEntriesComplete: consoleEntries2,
    },
  };
}

/**
 * The late-boot self-heal (S2 D3.2 point 6: PENDING -> FALLBACK_SHOWN ->
 * FALLBACK_REMOVED). The entry bundle arrives late, so the fallback shows first
 * and the app boots afterwards — the fallback must then be REMOVED.
 */
async function runSlowBootMode(browser, name, viewport, base) {
  const context = await browser.newContext({ viewport: viewport });
  const page = await context.newPage();
  await installFallbackSampler(page);
  const consoleEntries = collectConsole(page);

  await page.goto(base + SHELL_ROUTE + QUERY, { waitUntil: 'commit' });
  await page.waitForSelector('[data-testid="qa-boot-fallback"]', { state: 'visible', timeout: 20000 });
  const fallbackShownAt = await page.evaluate(() => window.__fallbackSeenAt);
  // The app boots afterwards.
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 30000 });
  await page.waitForTimeout(300);
  const containerCount = await page.evaluate(() => document.querySelectorAll('#ens-qa-boot-fallback').length);
  const cards = await page.locator('[data-testid="question-card"]').count();
  await context.close();

  return {
    viewport: name,
    viewportSize: viewport,
    mode: 'slow-boot',
    F12_lateBootRemovesFallback: containerCount === 0 && cards > 0,
    details: {
      fallbackShownAtMs: fallbackShownAt,
      containerCountAfterBoot: containerCount,
      questionCards: cards,
      consoleEntries: consoleEntries,
    },
  };
}

function verdict(result) {
  const keys = Object.keys(result).filter((key) => /^[FC]\d/.test(key));
  const failed = keys.filter((key) => result[key] !== true);
  return { checks: keys.length, failed: failed };
}

async function main() {
  if (!existsSync(SHELL_PATH)) {
    console.error('Built bundle not found. Run npm run build:qa-app first.');
    process.exit(1);
  }

  const browser = await chromium.launch({ headless: true });
  const results = [];

  const failureServer = buildServer('failure');
  await new Promise((resolve) => failureServer.listen(0, '127.0.0.1', resolve));
  const failureBase = 'http://127.0.0.1:' + failureServer.address().port;
  results.push(await runFailureMode(browser, 'desktop', { width: 1280, height: 800 }, failureBase));
  results.push(await runFailureMode(browser, 'mobile', { width: 390, height: 844 }, failureBase));
  failureServer.close();

  const controlServer = buildServer('control');
  await new Promise((resolve) => controlServer.listen(0, '127.0.0.1', resolve));
  const controlBase = 'http://127.0.0.1:' + controlServer.address().port;
  results.push(await runControlMode(browser, 'desktop', { width: 1280, height: 800 }, controlBase));
  results.push(await runControlMode(browser, 'mobile', { width: 390, height: 844 }, controlBase));
  controlServer.close();

  // The late-boot self-heal: the entry bundle arrives late.
  const slowServer = buildServer('slow');
  await new Promise((resolve) => slowServer.listen(0, '127.0.0.1', resolve));
  const slowBase = 'http://127.0.0.1:' + slowServer.address().port;
  results.push(await runSlowBootMode(browser, 'desktop', { width: 1280, height: 800 }, slowBase));
  results.push(await runSlowBootMode(browser, 'mobile', { width: 390, height: 844 }, slowBase));
  slowServer.close();

  // SEC-N1: the never-finished-parsing document.
  const hangServer = buildServer('failure');
  await new Promise((resolve) => hangServer.listen(0, '127.0.0.1', resolve));
  const hangBase = 'http://127.0.0.1:' + hangServer.address().port;
  results.push(await runHangMode(browser, 'desktop', { width: 1280, height: 800 }, hangBase));
  results.push(await runHangMode(browser, 'mobile', { width: 390, height: 844 }, hangBase));
  for (const res of hangingResponses) {
    res.destroy();
  }
  hangServer.close();

  await browser.close();

  for (const result of results) {
    console.log(JSON.stringify(result));
  }

  let failed = 0;
  for (const result of results) {
    const summary = verdict(result);
    failed += summary.failed.length;
    console.log(
      `[qa-app host-fallback proof] ${result.mode} ${result.viewport} ${result.viewportSize.width}x${result.viewportSize.height}: ` +
        `${summary.checks - summary.failed.length}/${summary.checks} checks passed` +
        (summary.failed.length > 0 ? ` — FAILED: ${summary.failed.join(', ')}` : ''),
    );
  }
  if (failed > 0) {
    console.error(`[qa-app host-fallback proof] FAILED — ${failed} check(s) did not pass`);
    process.exit(1);
  }
  console.log('[qa-app host-fallback proof] PASS');
}

main().catch(function (err) {
  console.error(err);
  process.exit(1);
});
