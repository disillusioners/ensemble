#!/usr/bin/env node
/**
 * qa-app hydration proof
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
const DEPLOY_PREFIX = '/views/public/qa-app/';
const API_BASE = '/views/public/interactive/' + VIEW_ID;

/**
 * The views origin the shell's boot guard reads (S2). It is substituted with the
 * SAME boundary-aware semantics as qa-app-host-fallback-proof.mjs: exact
 * standalone token only (not preceded/followed by [A-Za-z0-9_]). A prefix-extended
 * variant (__VIEWS_ORIGIN__X, __VIEWS_ORIGINS__) MUST survive the pass — the
 * residual assertion below then refuses to serve the page instead of handing a
 * half-substituted shell to the browser.
 */
const VIEWS_ORIGIN = 'https://view.ensem.dev';
const VIEWS_ORIGIN_PLACEHOLDER_RE = /(?<![A-Za-z0-9_])__VIEWS_ORIGIN__(?![A-Za-z0-9_])/g;

function d3bShellCsp(nonce) {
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
  ].join('; ');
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
    has_detail: true,
    detail_short: 'Pick the closest area; the full detail is one click away.',
    detail_visibility: 'collapsed',
  },
  {
    id: 'q2',
    ordinal: 2,
    text: 'Which surfaces must ship in the first release?',
    answer_type: 'multi',
    required: true,
    recommended_option: null,
    options: ['Board', 'Q&A view', 'Plane sync'],
    answer: ['Board', 'Plane sync'],
    saved_at: now,
    has_detail: false,
    detail_short: null,
    detail_visibility: null,
  },
  {
    id: 'q3',
    ordinal: 3,
    text: 'Anything else the creator should know?',
    answer_type: 'text',
    required: true,
    recommended_option: null,
    options: [],
    answer: 'saved text',
    saved_at: now,
    has_detail: false,
    detail_short: null,
    detail_visibility: null,
  },
  {
    id: 'q4',
    ordinal: 4,
    text: 'Optional: preferred deploy window?',
    answer_type: 'single',
    required: false,
    recommended_option: null,
    options: ['Morning', 'Evening'],
    answer: { mode: 'custom', text: 'my custom' },
    saved_at: now,
    has_detail: false,
    detail_short: null,
    detail_visibility: null,
  },
  {
    id: 'q5',
    ordinal: 5,
    text: 'Expanded detail question?',
    answer_type: 'text',
    required: false,
    recommended_option: null,
    options: [],
    answer: 'x',
    saved_at: now,
    has_detail: true,
    detail_short: 'short',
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
    required_total: questions.filter(function (q) { return q.required; }).length,
    required_answered: questions.filter(function (q) { return q.required; }).length,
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

function buildServer() {
  return createServer(async function (req, res) {
    const url = new URL(req.url || '/', 'http://127.0.0.1');
    const path = url.pathname;
    const method = req.method || 'GET';

    if (method === 'GET' && path === SHELL_ROUTE) {
      const nonce = randomBytes(18).toString('base64');
      let html = readFileSync(SHELL_PATH, 'utf8');
      html = html.split('__VIEW_ID__').join(JSON.stringify(VIEW_ID));
      html = html.split('__TOKEN__').join(JSON.stringify(TOKEN));
      html = html.split('__CSP_NONCE__').join(nonce);
      // S2 — the boot guard reads the views origin from a placeholder. Substitute
      // it with the same boundary-aware single-pass semantics as the R2 proof.
      html = html.replace(VIEWS_ORIGIN_PLACEHOLDER_RE, () => JSON.stringify(VIEWS_ORIGIN));
      // C2 BACKSTOP — the served HTML must carry NO placeholder family substring.
      // A residual placeholder means the guard would die on a syntax error (or the
      // page would leak a placeholder to the reader): refuse to serve it.
      const residual = ['__CSP_NONCE', '__VIEWS_ORIGIN'].filter((family) => html.includes(family));
      if (residual.length > 0) {
        res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('refusing to serve: residual placeholder family in the shell: ' + residual.join(', '));
        return;
      }
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': d3bShellCsp(nonce),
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
      const rel = normalize(path.slice(DEPLOY_PREFIX.length)).replace(/^([.][.][/\\])+/, '');
      const filePath = join(OUT_DIR, rel);
      if (!filePath.startsWith(OUT_DIR + sep) || !existsSync(filePath) || !statSync(filePath).isFile()) {
        res.writeHead(404, { 'Content-Type': 'text/plain' });
        res.end('not found');
        return;
      }
      const body = readFileSync(filePath);
      res.writeHead(200, {
        'Content-Type': MIME[extname(filePath)] || 'application/octet-stream',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'",
        'Cache-Control': 'public, max-age=31536000, immutable',
        'Content-Length': body.length,
      });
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
        res.writeHead(401, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'token_required' }));
        return;
      }
      if (method === 'GET' && rest === '/state') {
        const body = JSON.stringify(currentState());
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'Content-Length': Buffer.byteLength(body) });
        res.end(body);
        return;
      }
      if (method === 'POST' && rest === '/answer') {
        const body = JSON.stringify({ saved_at: now, answer_count: 1, required_total: 3, required_answered: 3, can_commit: true, answer_set_hash: 'proof-hash' });
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body) });
        res.end(body);
        return;
      }
      if (method === 'POST' && rest === '/notify') {
        const body = JSON.stringify({ notified: true, committed_at: now, answer_set_hash: 'proof-hash', last_notified_at: now });
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body) });
        res.end(body);
        return;
      }
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'not_found' }));
      return;
    }

    res.writeHead(404, { 'Content-Type': 'text/plain' });
    res.end('not found');
  });
}

async function assertHydration(page) {
  const singleChecked = await page.locator('input[type="radio"][value="Leg"]').first().isChecked();
  const card2 = page.locator('[data-testid="question-card"]').nth(1);
  const multiBoard = await card2.locator('input[type="checkbox"]').nth(0).isChecked();
  const multiQaView = await card2.locator('input[type="checkbox"]').nth(1).isChecked();
  const multiPlane = await card2.locator('input[type="checkbox"]').nth(2).isChecked();
  const card3 = page.locator('[data-testid="question-card"]').nth(2);
  const textVal = await card3.locator('[data-testid="text-input"]').inputValue();
  const card4 = page.locator('[data-testid="question-card"]').nth(3);
  const customToggleText = (await card4.locator('[data-testid="custom-toggle"]').textContent()) || '';
  const customVal = await card4.locator('[data-testid="custom-input"]').inputValue();
  return {
    singleChecked: singleChecked,
    multi: { board: multiBoard, qaView: multiQaView, planeSync: multiPlane },
    textValue: textVal,
    customModeOn: customToggleText.indexOf('Use a listed option') !== -1,
    customValue: customVal,
  };
}

async function runViewport(browser, name, viewport, shellUrl) {
  const context = await browser.newContext({ viewport: viewport });
  const page = await context.newPage();
  await page.goto(shellUrl, { waitUntil: 'load' });
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 20000 });

  const hydrationBefore = await assertHydration(page);

  await page.reload({ waitUntil: 'load' });
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 20000 });
  const hydrationAfter = await assertHydration(page);

  const card0 = page.locator('[data-testid="question-card"]').nth(0);
  const detailRow = card0.locator('[data-testid="detail-row"]');
  const detailRowOuterHtml = await detailRow.evaluate(function (el) { return el.outerHTML; });
  const shortEl = card0.locator('[data-testid="detail-short"]');
  const detailShortOuterHtml = (await shortEl.count()) ? await shortEl.evaluate(function (el) { return el.outerHTML; }) : null;

  const toggle = card0.locator('[data-testid="detail-toggle"]');
  const popup = card0.locator('[data-testid="detail-popup-btn"]');
  const toggleStyle = await toggle.evaluate(function (el) {
    const cs = getComputedStyle(el);
    return { background: cs.backgroundColor, borderWidth: cs.borderWidth, color: cs.color };
  });
  const popupBox = await popup.boundingBox();
  const toggleBox = await toggle.boundingBox();
  const popupHasSvg = (await popup.locator('svg').count()) > 0;

  await toggle.click();
  await page.waitForSelector('[data-testid="detail-inline"]', { timeout: 10000 });
  const inlineEl = card0.locator('[data-testid="detail-inline"]');
  const inlineOuterHtml = await inlineEl.evaluate(function (el) { return el.outerHTML; });
  const inlineIframeSrc = await inlineEl.locator('iframe').getAttribute('src');
  const shortCountAfter = await card0.locator('[data-testid="detail-short"]').count();
  const ariaExpanded = await toggle.getAttribute('aria-expanded');

  await popup.click();
  await page.waitForSelector('.qa-dialog-panel, mat-dialog-container', { timeout: 10000 });
  const dialogContainer = page.locator('.qa-dialog-panel, mat-dialog-container').first();
  const dialogOuterHtml = (await dialogContainer.evaluate(function (el) { return el.outerHTML; })).slice(0, 1200);
  const dialogIframeSrc = await dialogContainer.locator('iframe').first().getAttribute('src');

  const expandedCard = page.locator('[data-testid="question-card"]').nth(4);
  const expandedInlineCount = await expandedCard.locator('[data-testid="detail-inline"]').count();
  const expandedShortCount = await expandedCard.locator('[data-testid="detail-short"]').count();

  await context.close();

  return {
    viewport: name,
    viewportSize: viewport,
    hydration: { beforeReload: hydrationBefore, afterReload: hydrationAfter },
    goalA: {
      collapsedDetailRowOuterHtml: detailRowOuterHtml,
      detailShortOuterHtml: detailShortOuterHtml,
      toggleStyle: toggleStyle,
      popupRightOfToggle: (popupBox && toggleBox) ? popupBox.x > toggleBox.x + toggleBox.width - 1 : null,
      popupHasSvg: popupHasSvg,
      expandedAfterToggle: {
        detailInlineOuterHtml: inlineOuterHtml,
        iframeSrcContainsInline: (inlineIframeSrc || '').indexOf('?embed=inline') !== -1,
        detailShortAbsent: shortCountAfter === 0,
        ariaExpanded: ariaExpanded,
      },
      dialog: {
        opened: true,
        containerOuterHtmlTrimmed: dialogOuterHtml,
        iframeSrcContainsOverlay: (dialogIframeSrc || '').indexOf('?embed=overlay') !== -1,
      },
      expandedQuestionRendersOpenOnLoad: expandedInlineCount > 0 && expandedShortCount === 0,
    },
  };
}

async function main() {
  if (!existsSync(SHELL_PATH)) {
    console.error('Built bundle not found. Run npm run build:qa-app first.');
    process.exit(1);
  }
  const server = buildServer();
  await new Promise(function (resolve) { server.listen(0, '127.0.0.1', resolve); });
  const port = server.address().port;
  const base = 'http://127.0.0.1:' + port;
  const shellUrl = base + SHELL_ROUTE;

  const browser = await chromium.launch({ headless: true });
  const resultDesktop = await runViewport(browser, 'desktop', { width: 1280, height: 800 }, shellUrl);
  const resultMobile = await runViewport(browser, 'mobile', { width: 390, height: 844 }, shellUrl);
  await browser.close();
  server.close();

  console.log(JSON.stringify(resultDesktop));
  console.log(JSON.stringify(resultMobile));
}

main().catch(function (err) {
  console.error(err);
  process.exit(1);
});
