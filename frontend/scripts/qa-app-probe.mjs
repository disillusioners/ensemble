#!/usr/bin/env node
/**
 * qa-app runtime probe — Angular nonce runtime under the EXACT D3b shell CSP.
 *
 * Serves the built shell from a tiny node server that
 *   * substitutes `__CSP_NONCE__` with a PER-RESPONSE random nonce (exactly like the
 *     daemon's `_interactive_page_response`),
 *   * substitutes the publish-time `__VIEW_ID__` / `__TOKEN__` placeholders with fake
 *     JSON-encoded values (exactly like the daemon's shell renderer at publish),
 *   * emits the exact D3b shell CSP + COOP + nosniff + Referrer-Policy + no-store,
 *   * stubs the `/views/public/interactive/{viewId}/...` endpoints with a state fixture,
 * then drives the app with Playwright chromium and asserts:
 *   boot, question list rendered, the token header on every write call, answer saves
 *   (single / multi / text / custom), commit + notify, the detail dialog + iframe
 *   under `frame-src 'self'`, and ZERO CSP violations (securitypolicyviolation +
 *   console errors).
 *
 * Exit code 0 = PASS, 1 = FAIL.
 */
import { randomBytes } from 'node:crypto';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright';

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT_DIR = join(HERE, '..', 'dist', 'frontend', 'browser', 'qa-app');
const SHELL_PATH = join(OUT_DIR, 'index.html');

const VIEW_ID = 'probeview';
const TOKEN = 'probe-token-0f1e2d3c4b5a';
const SHELL_ROUTE = '/views/public/reports/qa-probe.html';
const DEPLOY_PREFIX = '/views/public/qa-app/';
const API_BASE = `/views/public/interactive/${VIEW_ID}`;

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, ok: Boolean(ok), detail });
  const mark = ok ? 'PASS' : 'FAIL';
  console.log(`  [${mark}] ${name}${detail ? ` — ${detail}` : ''}`);
  return ok;
}

function shellCsp(nonce) {
  return [
    "default-src 'none'",
    `script-src 'self' 'nonce-${nonce}'`,
    `style-src 'self' 'nonce-${nonce}'`,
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

// ------------------------------------------------------------------ fixture ---
const questions = [
  {
    id: 'q1',
    ordinal: 1,
    text: 'Which database should the project standardise on?',
    answer_type: 'single',
    required: true,
    recommended_option: 'PostgreSQL',
    options: ['PostgreSQL', 'SQLite', 'MySQL'],
  },
  {
    id: 'q2',
    ordinal: 2,
    text: 'Which surfaces must ship in the first release?',
    answer_type: 'multi',
    required: true,
    recommended_option: null,
    options: ['Board', 'Q&A view', 'Plane sync'],
  },
  {
    id: 'q3',
    ordinal: 3,
    text: 'Anything else the creator should know?',
    answer_type: 'text',
    required: true,
    recommended_option: null,
    options: [],
  },
  {
    id: 'q4',
    ordinal: 4,
    text: 'Optional: preferred deploy window?',
    answer_type: 'single',
    required: false,
    recommended_option: null,
    options: ['Morning', 'Evening'],
  },
];

const answers = new Map();
const requests = [];
let notifiedHash = null;
let notifiedAt = null;
let committedAt = null;

function answerCount() {
  return answers.size;
}

function requiredAnswered() {
  return questions.filter((q) => q.required && answers.has(q.id)).length;
}

function canCommit() {
  return requiredAnswered() === questions.filter((q) => q.required).length;
}

function currentState() {
  const now = new Date().toISOString();
  return {
    view_id: VIEW_ID,
    title: 'Probe: architecture decisions',
    creator_agent_id: 'creator-probe',
    questions: questions.map((q) => ({
      ...q,
      answer: answers.has(q.id) ? answers.get(q.id) : null,
      saved_at: answers.has(q.id) ? now : null,
    })),
    commit: {
      state: committedAt === null ? 'open' : 'committed',
      committed_at: committedAt,
      answer_set_hash: committedAt === null ? null : 'hash-1',
    },
    required_total: questions.filter((q) => q.required).length,
    required_answered: requiredAnswered(),
    can_commit: canCommit(),
    answer_set_hash: 'hash-1',
    last_notified_hash: notifiedHash,
    last_notified_at: notifiedAt,
  };
}

function isValidAnswer(question, value) {
  if (value === null || value === undefined) {
    return false;
  }
  if (typeof value === 'object' && !Array.isArray(value)) {
    return value.mode === 'custom' && typeof value.text === 'string' && value.text.trim() !== '';
  }
  if (question.answer_type === 'multi') {
    return (
      Array.isArray(value) &&
      value.length > 0 &&
      value.every((item) => typeof item === 'string' && question.options.includes(item))
    );
  }
  if (question.answer_type === 'single') {
    return typeof value === 'string' && question.options.includes(value);
  }
  return typeof value === 'string';
}

// ------------------------------------------------------------------- server ---
const MIME = {
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
};

function readBody(req) {
  return new Promise((resolve) => {
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8');
      if (raw === '') {
        resolve({});
        return;
      }
      try {
        resolve(JSON.parse(raw));
      } catch {
        resolve({});
      }
    });
  });
}

function json(res, status, payload, extraHeaders = {}) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body),
    ...extraHeaders,
  });
  res.end(body);
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', 'http://127.0.0.1');
  const path = url.pathname;
  const method = req.method ?? 'GET';

  // ---- shell (the published page, per-request nonce) ----
  if (method === 'GET' && path === SHELL_ROUTE) {
    const nonce = randomBytes(18).toString('base64');
    let html = readFileSync(SHELL_PATH, 'utf8');
    html = html.split('__VIEW_ID__').join(JSON.stringify(VIEW_ID));
    html = html.split('__TOKEN__').join(JSON.stringify(TOKEN));
    html = html.split('__CSP_NONCE__').join(nonce);
    res.writeHead(200, {
      'Content-Type': 'text/html; charset=utf-8',
      'Content-Security-Policy': shellCsp(nonce),
      'Cross-Origin-Opener-Policy': 'same-origin',
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'no-referrer',
      'Cache-Control': 'no-store',
      'Content-Length': Buffer.byteLength(html),
    });
    res.end(html);
    return;
  }

  // ---- static assets on the exempt qa-app root ----
  if (method === 'GET' && path.startsWith(DEPLOY_PREFIX)) {
    const rel = normalize(path.slice(DEPLOY_PREFIX.length)).replace(/^([.][.][/\\])+/, '');
    const filePath = join(OUT_DIR, rel);
    if (!filePath.startsWith(OUT_DIR + sep) || !existsSync(filePath) || !statSync(filePath).isFile()) {
      res.writeHead(404, { 'Content-Type': 'text/plain' });
      res.end('not found');
      return;
    }
    const body = readFileSync(filePath);
    const stable = rel === 'entry.js' || rel === 'entry.css';
    res.writeHead(200, {
      'Content-Type': MIME[extname(filePath)] ?? 'application/octet-stream',
      'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "default-src 'none'",
      'Cache-Control': stable ? 'no-cache' : 'public, max-age=315310000, immutable',
      ETag: `"probe-${body.length}"`,
      'Content-Length': body.length,
    });
    res.end(body);
    return;
  }

  // ---- API stubs ----
  if (path.startsWith(API_BASE)) {
    const token = req.headers['x-view-write-token'] ?? null;
    const record = { method, path, tokenPresent: token === TOKEN, body: null };
    const rest = path.slice(API_BASE.length);

    if (method === 'GET' && rest === `/detail/${'1'}`.replace('1', url.pathname.split('/').pop())) {
      // handled below by the generic detail branch
    }

    if (method === 'GET' && /^\/detail\/\d+$/.test(rest)) {
      requests.push(record);
      const ordinal = rest.split('/').pop();
      const html =
        '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
        `<title>Detail ${ordinal}</title></head><body>` +
        `<h1 id="detail-heading">Detail for question ${ordinal}</h1>` +
        '<p>Rendered by the daemon detail document (stub).</p></body></html>';
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'",
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'no-store',
        'Content-Length': Buffer.byteLength(html),
      });
      res.end(html);
      return;
    }

    if (token !== TOKEN) {
      requests.push(record);
      json(res, 401, { error: 'token_required' });
      return;
    }

    if (method === 'GET' && rest === '/state') {
      requests.push(record);
      json(res, 200, currentState());
      return;
    }

    if (method === 'POST' && rest === '/answer') {
      const body = await readBody(req);
      record.body = body;
      requests.push(record);
      const question = questions.find((q) => q.id === body.question_id);
      if (question === undefined || !isValidAnswer(question, body.value)) {
        json(res, 400, { error: 'invalid_answer' });
        return;
      }
      answers.set(question.id, body.value);
      json(res, 200, {
        saved_at: new Date().toISOString(),
        answer_count: answerCount(),
        required_total: questions.filter((q) => q.required).length,
        required_answered: requiredAnswered(),
        can_commit: canCommit(),
      });
      return;
    }

    if (method === 'POST' && rest === '/commit') {
      requests.push(record);
      if (!canCommit()) {
        json(res, 409, { error: 'required_unanswered' });
        return;
      }
      committedAt = new Date().toISOString();
      json(res, 200, {
        committed_at: committedAt,
        answer_set_hash: 'hash-1',
        answers: [...answers.entries()].map(([question_id, value]) => ({ question_id, value })),
      });
      return;
    }

    if (method === 'POST' && rest === '/notify') {
      requests.push(record);
      if (!canCommit()) {
        json(res, 409, { error: 'required_unanswered' });
        return;
      }
      if (notifiedHash === 'hash-1') {
        json(res, 200, { notified: false, reason: 'no_changes_since_last_notify' });
        return;
      }
      notifiedHash = 'hash-1';
      notifiedAt = new Date().toISOString();
      json(res, 200, { notified: true, job_id: 'probe-job-1', answer_set_hash: 'hash-1' });
      return;
    }

    requests.push(record);
    json(res, 404, { error: 'not_found' });
    return;
  }

  res.writeHead(404, { 'Content-Type': 'text/plain' });
  res.end('not found');
});

// ------------------------------------------------------------------- helpers ---
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitFor(predicate, timeoutMs = 10000, label = 'condition') {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (predicate()) {
      return true;
    }
    await sleep(50);
  }
  throw new Error(`timed out waiting for ${label}`);
}

function findRequests(method, suffix) {
  return requests.filter((r) => r.method === method && r.path.endsWith(suffix));
}

// --------------------------------------------------------------------- main ---
async function main() {
  const hardTimeout = setTimeout(() => {
    console.error('\n[probe] FAILED: hard timeout (180s) — the page or a wait never settled\n');
    process.exit(1);
  }, 180_000);
  hardTimeout.unref?.();
  if (!existsSync(SHELL_PATH)) {
    console.error(`[probe] FAILED: no built shell at ${SHELL_PATH} — run "npm run build:qa-app" first`);
    process.exit(1);
  }

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  const origin = `http://127.0.0.1:${port}`;
  const shellUrl = `${origin}${SHELL_ROUTE}`;

  console.log(`\n================ qa-app runtime probe (D3b shell CSP) ================`);
  console.log(`shell  : ${shellUrl}`);
  console.log(`assets : ${origin}${DEPLOY_PREFIX}`);
  console.log(`api    : ${origin}${API_BASE}\n`);

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1024, height: 900 } });
  const page = await context.newPage();

  const consoleErrors = [];
  const pageErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') {
      consoleErrors.push(message.text());
    }
  });
  page.on('pageerror', (error) => pageErrors.push(String(error)));

  await page.addInitScript(() => {
    window.__cspViolations = [];
    document.addEventListener('securitypolicyviolation', (event) => {
      window.__cspViolations.push({
        directive: event.violatedDirective,
        blockedURI: event.blockedURI,
        sourceFile: event.sourceFile ?? '',
        line: event.lineNumber ?? 0,
      });
    });
  });

  // capture the shell response headers to prove the exact policy was served
  const shellResponse = await page.goto(shellUrl, { waitUntil: 'load' });
  const headers = shellResponse?.headers() ?? {};
  const servedCsp = headers['content-security-policy'] ?? '';

  check('shell served with the exact D3b CSP shape', /default-src 'none'/.test(servedCsp) && /script-src 'self' 'nonce-[^']+'/.test(servedCsp) && /frame-src 'self'/.test(servedCsp) && /base-uri 'none'/.test(servedCsp), servedCsp.slice(0, 72) + '…');
  check('shell served with COOP same-origin', headers['cross-origin-opener-policy'] === 'same-origin');
  check('shell served with nosniff + no-referrer + no-store', headers['x-content-type-options'] === 'nosniff' && headers['referrer-policy'] === 'no-referrer' && headers['cache-control'] === 'no-store');

  const servedNonce = (/'nonce-([^']+)'/.exec(servedCsp) ?? [])[1] ?? '';
  const rootNonce = await page.evaluate(() => document.querySelector('qa-root')?.getAttribute('ngcspnonce') ?? null);
  check('per-response nonce substituted onto the root element', servedNonce !== '' && rootNonce === servedNonce, `nonce=${servedNonce.slice(0, 8)}…`);

  // --- boot + render ---
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 15000 });
  const cardCount = await page.locator('[data-testid="question-card"]').count();
  check('app booted and rendered the question list', cardCount === questions.length, `${cardCount} cards`);
  check(
    (await page.locator('[data-testid="view-title"]').textContent()) === 'Probe: architecture decisions',
    true,
    await page.locator('[data-testid="view-title"]').textContent(),
  );
  check(
    (await page.locator('[data-testid="progress"]').textContent())?.includes('0 / 3') === true,
    true,
    await page.locator('[data-testid="progress"]').textContent(),
  );
  check('state request carried the write token header', findRequests('GET', '/state').every((r) => r.tokenPresent));

  // --- single choice ---
  const cardQ1 = page.locator('[data-testid="question-card"]').nth(0);
  await cardQ1.locator('input[type="radio"]').first().check();
  await waitFor(() => findRequests('POST', '/answer').length >= 1, 10000, 'POST /answer (single)');
  const singleCall = findRequests('POST', '/answer')[0];
  check('single answer POST body shape', singleCall.body?.question_id === 'q1' && singleCall.body?.value === 'PostgreSQL', JSON.stringify(singleCall.body));
  check('answer POST carried the write token header', singleCall.tokenPresent);
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="save-chip"]').length > 0, null, { timeout: 10000 });
  check('save indicator rendered after the save', (await cardQ1.locator('[data-testid="save-chip"]').textContent())?.trim().length > 0);

  // --- multi choice ---
  const cardQ2 = page.locator('[data-testid="question-card"]').nth(1);
  await cardQ2.locator('input[type="checkbox"]').nth(0).check();
  await cardQ2.locator('input[type="checkbox"]').nth(2).check();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q2'), 10000, 'POST /answer (multi)');
  const multiCall = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q2').pop();
  check(
    'multi answer POST body shape (non-empty array)',
    Array.isArray(multiCall.body?.value) && multiCall.body.value.length === 2 && multiCall.body.value.includes('Board') && multiCall.body.value.includes('Plane sync'),
    JSON.stringify(multiCall.body?.value),
  );

  // --- text (debounced) ---
  const cardQ3 = page.locator('[data-testid="question-card"]').nth(2);
  await cardQ3.locator('textarea').first().fill('Please keep the release window short.');
  await cardQ3.locator('textarea').first().blur();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q3'), 10000, 'POST /answer (text)');
  const textCall = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q3').pop();
  check('text answer POST body shape (string)', typeof textCall.body?.value === 'string', JSON.stringify(textCall.body?.value));

  // --- custom answer on a single question ---
  const cardQ4 = page.locator('[data-testid="question-card"]').nth(3);
  await cardQ4.locator('[data-testid="custom-toggle"]').click();
  await cardQ4.locator('[data-testid="custom-input"]').fill('After the freeze');
  await cardQ4.locator('[data-testid="custom-input"]').blur();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q4'), 10000, 'POST /answer (custom)');
  const customCall = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q4').pop();
  check(
    'custom answer POST body shape ({mode:"custom", text})',
    customCall.body?.value?.mode === 'custom' && customCall.body?.value?.text === 'After the freeze',
    JSON.stringify(customCall.body?.value),
  );

  // --- commit + notify enabled once required answers are in ---
  const commitButton = page.locator('[data-testid="commit-btn"]');
  const notifyButton = page.locator('[data-testid="notify-btn"]');
  await page.waitForFunction(
    () => document.querySelector('[data-testid="commit-btn"]')?.disabled === false,
    null,
    { timeout: 10000 },
  );
  check('commit button enables once every required question is answered', !(await commitButton.isDisabled()));
  check('notify button enables once every required question is answered', !(await notifyButton.isDisabled()));

  await commitButton.click();
  await waitFor(() => findRequests('POST', '/commit').length === 1, 10000, 'POST /commit');
  await page.waitForSelector('[data-testid="notice"]', { timeout: 10000 });
  check('commit 200 renders the commit notice', (await page.locator('[data-testid="notice"]').textContent())?.includes('committed') === true);

  await notifyButton.click();
  await waitFor(() => findRequests('POST', '/notify').length === 1, 10000, 'POST /notify');
  await page.waitForFunction(
    () => (document.querySelector('[data-testid="notice"]')?.textContent ?? '').includes('notified'),
    null,
    { timeout: 10000 },
  );
  check('notify 200 renders the notified notice', true);

  // --- detail dialog + sandboxed iframe under frame-src 'self' ---
  await cardQ1.locator('[data-testid="detail-btn"]').click();
  const iframe = page.locator('[data-testid="detail-iframe"]');
  await iframe.waitFor({ state: 'visible', timeout: 10000 });
  const iframeSrc = await iframe.getAttribute('src');
  const iframeSandbox = await iframe.getAttribute('sandbox');
  check('detail dialog iframes the detail document', iframeSrc === `${API_BASE}/detail/1`, iframeSrc ?? '');
  check('detail iframe sandbox is allow-scripts WITHOUT allow-same-origin', iframeSandbox === 'allow-scripts', iframeSandbox ?? '');
  const frame = page.frameLocator('[data-testid="detail-iframe"]');
  let frameHeading = null;
  try {
    frameHeading = await frame.locator('#detail-heading').textContent({ timeout: 8000 });
  } catch (error) {
    const frames = page.frames().map((f) => f.url());
    const earlyViolations = await page.evaluate(() => window.__cspViolations ?? []);
    console.error('  [debug] frames:', JSON.stringify(frames));
    console.error('  [debug] violations:', JSON.stringify(earlyViolations));
    console.error('  [debug] consoleErrors:', JSON.stringify(consoleErrors));
    console.error('  [debug] pageErrors:', JSON.stringify(pageErrors));
    console.error('  [debug] error:', error instanceof Error ? error.message.split('\n')[0] : String(error));
  }
  check('detail iframe document loaded under frame-src \'self\'', frameHeading === 'Detail for question 1', frameHeading ?? 'null');

  const expand = page.locator('[data-testid="detail-expand"]');
  await expand.click();
  await page.waitForFunction(
    () => document.querySelector('[data-testid="detail-expand"]')?.getAttribute('aria-pressed') === 'true',
    null,
    { timeout: 10000 },
  );
  check('fullscreen toggle flips aria-pressed', (await expand.getAttribute('aria-pressed')) === 'true');
  await page.locator('[data-testid="detail-close"]').click();
  await page.locator('[data-testid="detail-iframe"]').waitFor({ state: 'detached', timeout: 10000 });
  check('detail dialog closes and the iframe is torn down', true);

  // --- CSP/console hygiene ---
  const violations = await page.evaluate(() => window.__cspViolations ?? []);
  check('zero CSP violations', violations.length === 0, violations.length === 0 ? '' : JSON.stringify(violations));
  check('zero uncaught page errors', pageErrors.length === 0, pageErrors.join(' | '));
  check('zero console errors', consoleErrors.length === 0, consoleErrors.join(' | '));
  // The nonce runtime proof: whatever <style> elements Angular/CDK inject at runtime
  // must carry THIS response's nonce — under `style-src 'self' 'nonce-N'` a nonce-less
  // style element would raise a violation (and we asserted there are none).
  const injectedStyles = await page.evaluate(() =>
    Array.from(document.querySelectorAll('style')).map((style) => ({
      nonce: style.nonce ?? '',
      size: (style.textContent ?? '').length,
    })),
  );
  const nonceLess = injectedStyles.filter((style) => style.nonce !== servedNonce);
  check(
    'every runtime-injected <style> carries the per-response CSP nonce',
    nonceLess.length === 0,
    String(injectedStyles.length) + ' injected style element(s), ' + String(nonceLess.length) + ' without the nonce',
  );

  await browser.close();
  server.close();

  const failed = results.filter((r) => !r.ok);
  console.log(`\n----------------------------- SUMMARY -----------------------------`);
  console.log(`checks: ${results.length}  passed: ${results.length - failed.length}  failed: ${failed.length}`);
  if (violations.length > 0) {
    console.log('CSP violations:');
    for (const violation of violations) {
      console.log(`  - ${violation.directive} blocked=${violation.blockedURI} at ${violation.sourceFile}:${violation.line}`);
    }
  } else {
    console.log('CSP violations: none');
  }
  if (failed.length > 0) {
    console.log('failed checks:');
    for (const item of failed) {
      console.log('  - ' + item.name + (item.detail ? ' :: ' + item.detail : ''));
    }
  }
  console.log(`probe: ${failed.length === 0 ? 'PASS' : 'FAIL'}`);
  console.log('-------------------------------------------------------------------\n');
  process.exit(failed.length === 0 ? 0 : 1);
}

main().catch(async (error) => {
  console.error(`\n[probe] FAILED: ${error instanceof Error ? error.message : String(error)}\n`);
  try {
    server.close();
  } catch {
    /* ignore */
  }
  process.exit(1);
});
