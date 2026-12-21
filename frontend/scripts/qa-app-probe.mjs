#!/usr/bin/env node
/**
 * qa-app runtime probe — Angular nonce runtime under the EXACT D3b shell CSP,
 * plus the detail-dialog legs against the REAL daemon renderer output (N1/S6).
 *
 * The probe serves the built shell from a node server that
 *   * substitutes `__CSP_NONCE__` with a PER-RESPONSE random nonce (exactly like the
 *     daemon's serve path, a global byte replace),
 *   * substitutes the publish-time `__VIEW_ID__` / `__TOKEN__` placeholders with fake
 *     JSON-encoded values (exactly like the daemon's shell renderer at publish),
 *   * emits the shell CSP derived from the daemon (`_shell_csp_value`) when it exists,
 *     else the D3b spec constant from plan §5.2 (reported as a named dependency),
 *   * serves the REAL detail document — rendered by `render_qa_detail_document`
 *     (python3, stdlib-only module load against this worktree) with a mermaid fence
 *     and an embed — under the REAL headers that renderer returns,
 *   * stubs the remaining interactive endpoints with a state fixture,
 * then drives the app with Playwright chromium.
 *
 * Legs (what actually runs):
 *   0.  nonce negative control — a nonce-less <style> ⇒ exactly ONE style-src-elem
 *       violation; the same element WITH the served nonce ⇒ zero.
 *   0b. load failure (S3) — a 500 on /state renders the load-error panel (never the
 *       empty state) and Retry re-loads the questions.
 *   0c. hostile baked view id (O3) — `..` is rejected at boot with NO API request.
 *   1.  main flow — boot, title/progress from /state, four answer shapes, one notify
 *       action + hash disable gate + typed 409.
 *   1b. save-error isolation (S1) — a failed save marks only its card; another
 *       card's success does not clear it; the retry clears it.
 *   1c. request deadline (S2) — a hung /answer fails at the deadline, busy clears.
 *   1d. POST-HEADERS body stall (S2b) — headers sent, body never completes: the
 *       armed deadline must abort the read and the UI must recover.
 *   2.  TODAY leg (N1b) — the daemon's real overlay CSP + real asset headers: the
 *       detail document renders, the mermaid bundle is CORS-blocked (named [DEP]s).
 *   2b. negative control — the top-level detail CSP (frame-ancestors 'none') DOES
 *       refuse the frame, proving ?embed=overlay is load-bearing.
 *   3.  END-STATE leg (N1a) — overlay CSP with frame-ancestors dropped + ACAO on the
 *       mermaid asset: the frame renders marked+DOMPurify+mermaid, and the
 *       in-document close message closes the dialog through the origin-checked,
 *       source-pinned listener; foreign-source / wrong-payload messages are ignored.
 *
 * Named drift surfaces (not provenance claims):
 *   (a) the mermaid asset headers in the stub server are HAND-COPIED from the
 *       daemon's `_ASSET_HEADERS` (nosniff + cache-control + default-src 'none');
 *       the daemon lane will later expose them and this probe should switch to the
 *       real source then.
 *   (b) the detail fixture is rendered from the WORKING TREE's daemon modules, not
 *       from a built artifact or the running service.
 *
 * Exit code 0 = PASS, 1 = FAIL.
 */
import { spawnSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright';

const HERE = dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = join(HERE, '..');
const WORKTREE_ROOT = join(FRONTEND_ROOT, '..');
const OUT_DIR = join(FRONTEND_ROOT, 'dist', 'frontend', 'browser', 'qa-app');
const SHELL_PATH = join(OUT_DIR, 'index.html');
const MERMAID_ASSET = join(WORKTREE_ROOT, 'daemon', 'services', 'live_views', 'assets', 'mermaid', 'mermaid.min.js');

const VIEW_ID = 'probeview';
const TOKEN = 'probe-token-0f1e2d3c4b5a';
const SHELL_ROUTE = '/views/public/reports/qa-probe.html';
const CONTROL_ROUTE = '/probe-csp-control';
const DEPLOY_PREFIX = '/views/public/qa-app/';
const MERMAID_PUBLIC_URL = '/views/public/assets/mermaid/mermaid.min.js';
const API_BASE = `/views/public/interactive/${VIEW_ID}`;
const DETAIL_ROUTE_PREFIX = `${API_BASE}/detail/`;
const QUESTION_TEXT = 'Which database should the project standardise on?';
const DETAIL_MARKDOWN = [
  '# Database decision',
  '',
  'Some **context** for the question, with a `code` span.',
  '',
  '```mermaid',
  'graph TD',
  '  A[Answers] --> B[Commit]',
  '  B --> C[Notify creator]',
  '```',
  '',
  '- first point',
  '- second point',
].join('\n');

const results = [];
const dependencies = [];

function check(name, ok, detail = '') {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ' — ' + detail : ''}`);
  return Boolean(ok);
}

/** A named dependency on another lane (never a pass, never a SPA failure). */
function dependency(name, detail) {
  dependencies.push({ name, detail });
  console.log(`  [DEP ] ${name} — ${detail}`);
}

// --------------------------------------------------------- CSP construction ---
/** Plan §5.2 D3b spec constant — used ONLY when the daemon builder is not derivable. */
function d3bShellCsp(nonce) {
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

// ------------------------------------------------ python derivation (S6/N1) ---
// Loads ONLY the two render modules by file path (their imports are stdlib-only —
// daemon imports in live_views.py are TYPE_CHECKING), so no venv/third-party deps
// are needed. Everything the runtime probe asserts against is then the REAL daemon
// output for THIS worktree: drift is impossible, not merely unlikely.
const PY_DERIVE = `
import ast, importlib.util, json, pathlib, sys, types

root = pathlib.Path(sys.argv[1])
nonce = sys.argv[2]
question_text = sys.argv[3]
detail_markdown = sys.argv[4]

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

pkg_daemon = types.ModuleType('daemon'); pkg_daemon.__path__ = []
pkg_services = types.ModuleType('daemon.services'); pkg_services.__path__ = []
sys.modules['daemon'] = pkg_daemon
sys.modules['daemon.services'] = pkg_services

live_views = load('daemon.services.live_views', root / 'daemon' / 'services' / 'live_views.py')
qa_render = load('daemon.services.live_view_qa_render', root / 'daemon' / 'services' / 'live_view_qa_render.py')

html, headers = qa_render.render_qa_detail_document(
    ordinal=1,
    question_text=question_text,
    detail_markdown=detail_markdown,
    nonce=nonce,
    embed='overlay',
)
embed_csp = qa_render._QA_DETAIL_EMBED_CSP_TEMPLATE.format(nonce=nonce)
top_csp = qa_render._QA_DETAIL_CSP_TEMPLATE.format(nonce=nonce)

# Shell CSP: prefer the landed daemon builder, else a module-level template
# constant it formats, else report why nothing is derivable.
shell = {'csp': None, 'source': '', 'reason': ''}
router_path = root / 'daemon' / 'routers' / 'live_views.py'
router_src = router_path.read_text(encoding='utf-8')
if 'def _shell_csp_value' in router_src:
    try:
        router = load('daemon.routers.live_views', router_path)
        builder = getattr(router, '_shell_csp_value', None)
        if callable(builder):
            shell['csp'] = builder(nonce)
            shell['source'] = 'daemon.routers.live_views._shell_csp_value(nonce)'
        else:
            shell['reason'] = '_shell_csp_value is in the source but not importable as a callable'
    except Exception as exc:
        # Offline import of the router needs fastapi/starlette; fall back to a
        # module-level template constant if the module exposes one.
        shell['reason'] = 'daemon router import failed offline (%s)' % type(exc).__name__
        try:
            tree = ast.parse(router_src)
            for node in tree.body:
                if not isinstance(node, ast.Assign):
                    continue
                for target in node.targets:
                    if isinstance(target, ast.Name) and 'SHELL' in target.id and 'CSP' in target.id:
                        try:
                            value = ast.literal_eval(node.value)
                        except Exception:
                            continue
                        if isinstance(value, str) and '{nonce}' in value:
                            shell['csp'] = value.format(nonce=nonce)
                            shell['source'] = 'daemon/routers/live_views.py ' + target.id + ' (ast, formatted)'
        except SyntaxError:
            pass
else:
    shell['reason'] = 'daemon builder not landed yet (no def _shell_csp_value in daemon/routers/live_views.py)'

print(json.dumps({
    'detail_html': html,
    'detail_headers': headers,
    'embed_csp': embed_csp,
    'top_csp': top_csp,
    'shell': shell,
    'mermaid_url': qa_render._detail_mermaid_asset_url(public=True),
    'mermaid_integrity': qa_render._DETAIL_MERMAID_INTEGRITY,
    'embed_varies_by_embed_param': True,
}, ensure_ascii=True))
`;

function deriveFromDaemon(nonce) {
  const python = process.env.QA_PROBE_PYTHON ?? 'python3';
  const run = spawnSync(python, ['-c', PY_DERIVE, WORKTREE_ROOT, nonce, QUESTION_TEXT, DETAIL_MARKDOWN], {
    encoding: 'utf8',
    timeout: 60_000,
  });
  if (run.status !== 0) {
    return { ok: false, reason: `python3 derivation failed (status ${run.status}): ${(run.stderr || '').trim().split('\n').slice(-1)[0] ?? 'no stderr'}` };
  }
  try {
    return { ok: true, data: JSON.parse(run.stdout) };
  } catch (error) {
    return { ok: false, reason: `python3 derivation produced unparseable output: ${error instanceof Error ? error.message : String(error)}` };
  }
}

/** The sanctioned post-daemon-half shape: frame-ancestors dropped from the overlay CSP. */
function dropFrameAncestors(csp) {
  return csp.replace(/;?\s*frame-ancestors\s+'self'/i, '').trim();
}

// ------------------------------------------------------------------ fixture ---
const questions = [
  {
    id: 'q1',
    ordinal: 1,
    text: QUESTION_TEXT,
    answer_type: 'single',
    required: true,
    recommended_option: 'PostgreSQL',
    options: ['PostgreSQL', 'SQLite', 'MySQL'],
    has_detail: true,
    detail_short: null,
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

function requiredAnswered() {
  return questions.filter((q) => q.required && answers.has(q.id)).length;
}

function canCommit() {
  return requiredAnswered() === questions.filter((q) => q.required).length;
}

function answerSetHash() {
  const obj = {};
  for (const [key, value] of [...answers.entries()].sort()) {
    obj[key] = value;
  }
  return createHash('sha256').update(JSON.stringify(obj)).digest('hex');
}

function missingRequired() {
  const out = [];
  for (const q of questions.filter((x) => x.required).sort((a, b) => a.ordinal - b.ordinal)) {
    const value = answers.get(q.id);
    if (!answers.has(q.id) || !isValidAnswer(q, value)) {
      out.push(q);
    }
  }
  return out;
}

function currentState() {
  const now = new Date().toISOString();
  const hash = answerSetHash();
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
      // N2: the daemon's vocabulary is 'none' / 'committed' — never 'open'.
      state: committedAt === null ? 'none' : 'committed',
      committed_at: committedAt,
      answer_set_hash: committedAt === null ? null : hash,
    },
    required_total: questions.filter((q) => q.required).length,
    required_answered: requiredAnswered(),
    can_commit: canCommit(),
    answer_set_hash: hash,
    last_notified_hash: notifiedHash,
    last_notified_at: notifiedAt,
  };
}

function isValidAnswer(question, value) {
  if (value === null || value === undefined) {
    return false;
  }
  if (typeof value === 'object' && !Array.isArray(value)) {
    return value.mode === 'custom' && typeof value.text === 'string' && value.text.trim() !== '' && value.text.length <= 4000;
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
  return typeof value === 'string' && value.length <= 4000;
}

// ------------------------------------------------------------------- server ---
const MIME = {
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
};

/** Harness state: which detail CSP the stub serves ('today' | 'endstate' | 'top'). */
let detailCspMode = 'today';
/**
 * Harness state for the mermaid asset CORS posture:
 *   'today'    = the daemon's REAL asset headers (`_ASSET_HEADERS`: nosniff +
 *                cache-control + `default-src 'none'`, NO Access-Control-Allow-Origin)
 *   'endstate' = the same plus `Access-Control-Allow-Origin: *` — the post-daemon-half
 *                shape a sandboxed (opaque-origin) detail iframe needs for the
 *                `crossorigin="anonymous" integrity=…` mermaid tag.
 */
let mermaidCorsMode = 'today';
/** S3 harness: the next N `/state` requests fail with 500 (load-failure leg). */
let stateFailuresRemaining = 0;
/** S1 harness: the next `/answer` for this question id fails once with 500. */
let failAnswerOnce = null;
/** S2 harness: the next `/answer` for this question id never responds (timeout leg). */
let stallAnswerOnce = null;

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

let shellCspBuilder = d3bShellCsp;
let detailFixture = null; // { html, headers, embedCsp, endstateCsp }

function createProbeServer() {
  return createServer(async (req, res) => {
    const url = new URL(req.url ?? '/', 'http://127.0.0.1');
    const path = url.pathname;
    const method = req.method ?? 'GET';

    // ---- shell (the published page, per-request nonce) ----
    if (method === 'GET' && path === SHELL_ROUTE) {
      const nonce = randomBytes(18).toString('base64');
      // O3 harness: ?view_id= overrides the baked id so a hostile value can be
      // exercised against readQaBootstrap's shape check.
      const bakedViewId = url.searchParams.get('view_id') ?? VIEW_ID;
      let html = readFileSync(SHELL_PATH, 'utf8');
      html = html.split('__VIEW_ID__').join(JSON.stringify(bakedViewId));
      html = html.split('__TOKEN__').join(JSON.stringify(TOKEN));
      html = html.split('__CSP_NONCE__').join(nonce);
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': shellCspBuilder(nonce),
        'Cross-Origin-Opener-Policy': 'same-origin',
        'X-Content-Type-Options': 'nosniff',
        'Referrer-Policy': 'no-referrer',
        'Cache-Control': 'no-store',
        'Content-Length': Buffer.byteLength(html),
      });
      res.end(html);
      return;
    }

    // ---- S5 negative control: nonce-less <style> vs nonce'd <style> ----
    if (method === 'GET' && path === CONTROL_ROUTE) {
      const nonce = randomBytes(18).toString('base64');
      const html =
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>csp control</title>' +
        // deliberately NONCE-LESS: must raise exactly one style-src-elem violation
        '<style id="nonceless">body{color:#eee;background:#111}</style>' +
        '</head><body><p id="control">probe csp control</p></body></html>';
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': shellCspBuilder(nonce),
        'X-Content-Type-Options': 'nosniff',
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
        'Cache-Control': stable ? 'no-cache' : 'public, max-age=31536000, immutable',
        ETag: `"probe-${body.length}"`,
        'Content-Length': body.length,
      });
      res.end(body);
      return;
    }

    // ---- vendored mermaid bundle (public lane path, real file + SRI from daemon) ----
    if (method === 'GET' && path === MERMAID_PUBLIC_URL) {
      if (!existsSync(MERMAID_ASSET)) {
        res.writeHead(404, { 'Content-Type': 'text/plain' });
        res.end('mermaid asset missing on disk');
        return;
      }
      const body = readFileSync(MERMAID_ASSET);
      const assetHeaders = {
        'Content-Type': 'text/javascript; charset=utf-8',
        // daemon `_ASSET_HEADERS` = _HARDENING_HEADERS + `default-src 'none'`
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'",
        'Cache-Control': 'private, max-age=60',
        'Content-Length': body.length,
      };
      if (mermaidCorsMode === 'endstate') {
        // Harness-only: the ACAO a sandboxed (opaque-origin) frame needs for the
        // document's `crossorigin="anonymous" integrity=…` script tag.
        assetHeaders['Access-Control-Allow-Origin'] = '*';
      }
      res.writeHead(200, assetHeaders);
      res.end(body);
      return;
    }

    // ---- API stubs ----
    if (path.startsWith(API_BASE)) {
      const token = req.headers['x-view-write-token'] ?? null;
      const record = { method, path, tokenPresent: token === TOKEN, body: null };
      const rest = path.slice(API_BASE.length);

      // Real renderer output; the CSP header is the daemon's own (or — harness-only —
      // the sanctioned end-state shape with frame-ancestors dropped).
      if (method === 'GET' && /^\/detail\/\d+$/.test(rest)) {
        requests.push({ ...record, embed: url.searchParams.get('embed'), cspMode: detailCspMode });
        if (detailFixture === null) {
          res.writeHead(500, { 'Content-Type': 'text/plain' });
          res.end('detail fixture unavailable');
          return;
        }
        const headers = { ...detailFixture.headers };
        headers['Content-Security-Policy'] =
          detailCspMode === 'endstate'
            ? detailFixture.endstateCsp
            : detailCspMode === 'top'
              ? detailFixture.topCsp
              : detailFixture.headers['Content-Security-Policy'];
        // The daemon router adds the media type (media_type="text/html; charset=utf-8");
        // the renderer's header dict does not carry it. Without it, `nosniff` makes the
        // browser refuse to render the frame at all.
        headers['Content-Type'] = 'text/html; charset=utf-8';
        const body = Buffer.from(detailFixture.html, 'utf8');
        res.writeHead(200, { ...headers, 'Content-Length': body.length });
        res.end(body);
        return;
      }

      if (token !== TOKEN) {
        requests.push(record);
        json(res, 401, { error: 'token_required' });
        return;
      }

      if (method === 'GET' && rest === '/state') {
        requests.push(record);
        if (stateFailuresRemaining > 0) {
          stateFailuresRemaining -= 1;
          json(res, 500, { error: 'probe_injected_state_failure' });
          return;
        }
        json(res, 200, currentState());
        return;
      }

      if (method === 'POST' && rest === '/answer') {
        const body = await readBody(req);
        record.body = body;
        requests.push(record);
        if (stallAnswerOnce !== null && body.question_id === stallAnswerOnce) {
          stallAnswerOnce = null;
          // S2 body-stall: send the HEADERS and a partial body, then never finish
          // it. A client that clears its deadline at the headers pins the UI forever;
          // an abort of the body read must surface as a save failure.
          res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
          res.write('{"saved_at": "');
          setTimeout(() => {
            try {
              res.destroy();
            } catch {
              /* already gone */
            }
          }, 40_000);
          return;
        }
        if (failAnswerOnce !== null && body.question_id === failAnswerOnce) {
          failAnswerOnce = null;
          json(res, 500, { error: 'probe_injected_answer_failure' });
          return;
        }
        const question = questions.find((q) => q.id === body.question_id);
        if (question === undefined || !isValidAnswer(question, body.value)) {
          json(res, 400, { error: 'invalid_answer' });
          return;
        }
        answers.set(question.id, body.value);
        json(res, 200, {
          saved_at: new Date().toISOString(),
          answer_count: answers.size,
          required_total: questions.filter((q) => q.required).length,
          required_answered: requiredAnswered(),
          can_commit: canCommit(),
          answer_set_hash: answerSetHash(),
        });
        return;
      }

      if (method === 'POST' && rest === '/commit') {
        // TRIPOWIRE: kept answering so assertions can prove it is never called.
        requests.push(record);
        const missing = missingRequired();
        if (missing.length > 0) {
          json(res, 409, {
            error: 'required_unanswered',
            missing_question_ids: missing.map((q) => q.id),
            missing_question_ordinals: missing.map((q) => q.ordinal),
          });
          return;
        }
        committedAt = new Date().toISOString();
        const hash = answerSetHash();
        json(res, 200, {
          committed_at: committedAt,
          answer_set_hash: hash,
          answers: [...answers.entries()].map(([question_id, value]) => ({ question_id, value })),
        });
        return;
      }

      if (method === 'POST' && rest === '/notify') {
        requests.push(record);
        const missing = missingRequired();
        if (missing.length > 0) {
          json(res, 409, {
            error: 'required_unanswered',
            missing_question_ids: missing.map((q) => q.id),
            missing_question_ordinals: missing.map((q) => q.ordinal),
          });
          return;
        }
        const currentHash = answerSetHash();
        if (notifiedHash !== null && notifiedHash === currentHash) {
          json(res, 200, {
            notified: false,
            reason: 'no_changes_since_last_notify',
            answer_set_hash: currentHash,
            last_notified_hash: notifiedHash,
            last_notified_at: notifiedAt,
            creator_signal: 'queued',
          });
          return;
        }
        committedAt = committedAt === null ? new Date().toISOString() : committedAt;
        notifiedHash = currentHash;
        notifiedAt = new Date().toISOString();
        json(res, 200, {
          notified: true,
          committed: true,
          committed_at: committedAt,
          answer_set_hash: currentHash,
          last_notified_hash: currentHash,
          notified_at: notifiedAt,
          job_id: 'probe-job-1',
        });
        return;
      }

      requests.push(record);
      json(res, 404, { error: 'not_found' });
      return;
    }

    res.writeHead(404, { 'Content-Type': 'text/plain' });
    res.end('not found');
  });
}

// ------------------------------------------------------------------- helpers ---
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitFor(predicate, timeoutMs = 10_000, label = 'condition') {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await predicate()) {
      return true;
    }
    await sleep(50);
  }
  throw new Error(`timed out waiting for ${label}`);
}

function findRequests(method, suffix) {
  return requests.filter((r) => r.method === method && r.path.endsWith(suffix));
}

/** CSP violations across EVERY live frame (the detail frame is opaque-origin). */
async function collectViolations(page) {
  const out = [];
  const missingCollector = [];
  for (const frame of page.frames()) {
    let list = null;
    try {
      list = await frame.evaluate(() => window.__cspViolations ?? null);
    } catch {
      // frame navigated away / detached between frames() and evaluate
      continue;
    }
    if (Array.isArray(list)) {
      out.push(...list.map((item) => ({ ...item, frameUrl: frame.url() })));
    } else {
      // A frame WITHOUT the collector would make the violation count vacuous.
      missingCollector.push(frame.url());
    }
  }
  if (missingCollector.length > 0) {
    throw new Error(`CSP collector missing in frame(s): `);
  }
  return out;
}

function hasViolationShape(violation) {
  return typeof violation.directive === 'string' && typeof violation.blockedURI === 'string';
}

async function dumpFrameDebug(page, label) {
  if (process.env['QA_PROBE_DEBUG'] !== '1') {
    return;
  }
  const frames = page.frames();
  console.error('  [debug:' + label + '] frames=' + String(frames.length));
  for (const frame of frames) {
    let info = { url: frame.url(), ready: '?', bodyLen: -1, h1: null, err: null };
    try {
      info = await frame.evaluate(() => ({
        url: location.href,
        ready: document.readyState,
        bodyLen: (document.body?.innerHTML ?? '').length,
        h1: document.querySelector('h1')?.textContent ?? null,
        err: null,
      }));
    } catch (error) {
      info.err = error instanceof Error ? error.message.split('\n')[0] : String(error);
    }
    console.error('  [debug:' + label + '] ' + JSON.stringify(info));
  }
}

async function dialogOpen(page) {
  return (await page.locator('[data-testid="detail-iframe"]').count()) > 0;
}

async function openDetail(page, cardIndex = 0) {
  await page.locator('[data-testid="question-card"]').nth(cardIndex).locator('[data-testid="detail-popup-btn"]').click();
  await page.locator('[data-testid="detail-iframe"]').waitFor({ state: 'visible', timeout: 10_000 });
}

// --------------------------------------------------------------------- main ---
async function main() {
  const hardTimeout = setTimeout(() => {
    console.error('\n[probe] FAILED: hard timeout (300s) — the page or a wait never settled\n');
    process.exit(1);
  }, 300_000);
  hardTimeout.unref?.();

  if (!existsSync(SHELL_PATH)) {
    console.error(`[probe] FAILED: no built shell at ${SHELL_PATH} — run "npm run build:qa-app" first`);
    process.exit(1);
  }

  console.log('\n================ qa-app runtime probe (D3b shell CSP + detail legs) ================');

  // ---- derive the detail document + the shell CSP from THIS worktree's daemon ----
  const detailNonce = randomBytes(18).toString('base64');
  const derived = deriveFromDaemon(detailNonce);
  if (derived.ok) {
    const data = derived.data;
    const todayCsp = data.detail_headers['Content-Security-Policy'];
    const endstateCsp = dropFrameAncestors(todayCsp);
    if (todayCsp === endstateCsp) {
      console.error('[probe] FAILED: could not derive the end-state overlay CSP (no frame-ancestors in the rendered header)');
      process.exit(1);
    }
    detailFixture = { html: data.detail_html, headers: data.detail_headers, embedCsp: data.embed_csp, endstateCsp, topCsp: data.top_csp };
    // S6 / plan threat-9: no eval surface in the served detail bytes, and the
    // vendored mermaid bundle carries none either (it runs under script-src 'self'
    // 'nonce-N' with no 'unsafe-eval').
    check(
      'served detail bytes contain no eval( / new Function(',
      !/\beval\s*\(|new\s+Function\s*\(/.test(data.detail_html),
    );
    if (existsSync(MERMAID_ASSET)) {
      const mermaidSource = readFileSync(MERMAID_ASSET, 'utf8');
      const evalHits = (mermaidSource.match(/\beval\s*\(|new\s+Function\s*\(/g) ?? []).length;
      check('vendored mermaid bundle contains no eval( / new Function( (threat-9 grep)', evalHits === 0, String(evalHits) + ' hit(s)');
    } else {
      check('vendored mermaid bundle present for the threat-9 grep', false, MERMAID_ASSET);
    }
    console.log(`detail fixture : render_qa_detail_document(ordinal=1, embed='overlay') — ${Buffer.byteLength(data.detail_html)} B, mermaid url ${data.mermaid_url}`);
    console.log(`overlay CSP    : TODAY   ${todayCsp}`);
    console.log(`overlay CSP    : END-STATE ${endstateCsp}`);
    if (data.shell && typeof data.shell.csp === 'string' && data.shell.csp.length > 0) {
      // The derived string embeds the derivation nonce; rebuild it per response by
      // substituting this response's nonce.
      shellCspBuilder = (nonce) => data.shell.csp.split(detailNonce).join(nonce);
      check(
        data.shell.csp.includes(detailNonce) && shellCspBuilder('PROBE').includes('PROBE'),
        'shell CSP derived from the daemon builder (per-response nonce substitutable)',
        data.shell.source,
      );
    } else {
      shellCspBuilder = d3bShellCsp;
      dependency(
        '_shell_csp_value',
        `not derivable at probe time (${data.shell.reason}) — probe used the plan §5.2 D3b spec constant; re-run once the daemon lane lands it`,
      );
      console.log('  [info] shell CSP = plan §5.2 D3b spec constant (the daemon builder is not landed yet)');
    }
  } else {
    console.error(`[probe] FAILED: ${derived.reason}`);
    process.exit(1);
  }

  const server = createProbeServer();
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  const origin = `http://127.0.0.1:${port}`;
  const shellUrl = `${origin}${SHELL_ROUTE}`;
  console.log(`shell  : ${shellUrl}`);
  console.log(`assets : ${origin}${DEPLOY_PREFIX}`);
  console.log(`api    : ${origin}${API_BASE}\n`);

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1024, height: 900 } });

  const initScripts = async (page) => {
    await page.addInitScript(() => {
      window.__cspProbeReady = true;
      window.__cspViolations = [];
      window.__probeMessages = [];
      document.addEventListener('securitypolicyviolation', (event) => {
        window.__cspViolations.push({
          directive: event.violatedDirective,
          blockedURI: event.blockedURI,
          sourceFile: event.sourceFile ?? '',
          line: event.lineNumber ?? 0,
        });
      });
      // Spy on inbound postMessages so a close can be attributed to the frame's
      // message (the daemon's code path) rather than to the dialog's own Escape.
      window.addEventListener('message', (event) => {
        const data = event.data;
        window.__probeMessages.push({
          origin: event.origin,
          type: data !== null && typeof data === 'object' ? String(data.type ?? '') : typeof data,
          fromOtherWindow: event.source !== window && event.source !== null,
        });
      });
    });
  };

  // ============ LEG 0 — nonce negative control (S5) ============
  console.log('--- leg 0: nonce negative control ---');
  {
    const page = await context.newPage();
    await initScripts(page);
    const response = await page.goto(`${origin}${CONTROL_ROUTE}`, { waitUntil: 'load' });
    const controlCsp = response?.headers()['content-security-policy'] ?? '';
    const controlNonce = (/'nonce-([^']+)'/.exec(controlCsp) ?? [])[1] ?? '';
    const ready = await page.evaluate(() => window.__cspProbeReady === true);
    check('control page: init script ran (violation collector present)', ready === true);
    await page.waitForTimeout(300);
    // Same element WITH the served nonce must be allowed.
    await page.evaluate((nonce) => {
      const style = document.createElement('style');
      style.setAttribute('nonce', nonce);
      style.textContent = 'p{color:#abc}';
      document.head.appendChild(style);
    }, controlNonce);
    await page.waitForTimeout(300);
    const controlViolations = await collectViolations(page);
    const styleViolations = controlViolations.filter((item) => hasViolationShape(item) && /^style-src(-elem)?$/.test(item.directive));
    check(
      'nonce-less <style> raises EXACTLY ONE style-src-elem violation (control fires)',
      styleViolations.length === 1,
      `${styleViolations.length} style-src violation(s); all: ${JSON.stringify(controlViolations.map((v) => v.directive))}`,
    );
    check(
      'the same <style> carrying the served nonce raises NO violation',
      controlViolations.length === 1,
      `total violations on the control page: ${controlViolations.length}`,
    );
    await page.close();
  }

  // ============ LEG 0b — S3: load failure is NOT "no questions", and Retry works ============
  console.log('--- leg 0b (S3): /state failure ⇒ load-error panel + working Retry ---');
  {
    const page = await context.newPage();
    await initScripts(page);
    stateFailuresRemaining = 1;
    await page.goto(shellUrl, { waitUntil: 'load' });
    const loadErrorVisible = await page
      .locator('[data-testid="load-error"]')
      .waitFor({ state: 'visible', timeout: 15_000 })
      .then(() => true)
      .catch(() => false);
    check('a failed /state renders the load-error panel', loadErrorVisible === true);
    const loadErrorText = (await page.locator('[data-testid="load-error-text"]').textContent().catch(() => null))?.trim() ?? '';
    check('the load-error panel carries a retryable message', loadErrorText.length > 0, loadErrorText);
    const emptyStateShown = (await page.locator('[data-testid="question-list"]').count()) === 0;
    check('the failed load never renders the "no questions" empty state (not-loaded ≠ empty)', emptyStateShown === true);
    await page.locator('[data-testid="load-retry"]').click();
    const recovered = await page
      .locator('[data-testid="question-card"]')
      .first()
      .waitFor({ state: 'visible', timeout: 15_000 })
      .then(() => true)
      .catch(() => false);
    const recoveredCount = await page.locator('[data-testid="question-card"]').count();
    check('Retry re-runs /state and renders the questions', recovered === true && recoveredCount === questions.length, `${recoveredCount} cards`);
    check('the load-error panel is gone after a successful retry', (await page.locator('[data-testid="load-error"]').count()) === 0);
    await page.close();
  }

  // ============ LEG 0c — O3: a hostile baked view id is refused, not path-shifted ============
  console.log('--- leg 0c (O3): hostile baked view id is rejected by readQaBootstrap ---');
  {
    const page = await context.newPage();
    await initScripts(page);
    const before = requests.length;
    await page.goto(`${shellUrl}?view_id=..`, { waitUntil: 'load' });
    const fatalVisible = await page
      .locator('[data-testid="fatal"]')
      .waitFor({ state: 'visible', timeout: 15_000 })
      .then(() => true)
      .catch(() => false);
    const fatalText = (await page.locator('[data-testid="fatal"]').textContent().catch(() => null))?.trim() ?? '';
    check('a view id outside ^[A-Za-z0-9_-]{1,128}$ is rejected at boot (fatal "missing session")', fatalVisible === true, fatalText.slice(0, 80));
    check('no API request is made with the hostile id (no path shift)', requests.length === before, `${requests.length - before} request(s)`);
    await page.close();
  }

  // ============ main page ============
  const page = await context.newPage();
  const consoleErrors = [];
  const pageErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') {
      consoleErrors.push(message.text());
    }
  });
  page.on('pageerror', (error) => pageErrors.push(String(error)));
  const responseLog = [];
  page.on('response', (response) => {
    if (response.url().includes('/interactive/')) {
      responseLog.push({ url: response.url(), status: response.status(), csp: (response.headers()['content-security-policy'] ?? '').slice(0, 40) });
    }
  });
  await initScripts(page);

  const shellResponse = await page.goto(shellUrl, { waitUntil: 'load' });
  const headers = shellResponse?.headers() ?? {};
  const servedCsp = headers['content-security-policy'] ?? '';
  const servedNonce = (/'nonce-([^']+)'/.exec(servedCsp) ?? [])[1] ?? '';

  console.log('--- leg 1: shell boot + answers + commit/notify ---');
  check(
    'shell served with the exact D3b CSP shape',
    /default-src 'none'/.test(servedCsp) && /script-src 'self' 'nonce-[^']+'/.test(servedCsp) && /frame-src 'self'/.test(servedCsp) && /base-uri 'none'/.test(servedCsp),
    servedCsp.slice(0, 72) + '…',
  );
  check('shell served with COOP same-origin', headers['cross-origin-opener-policy'] === 'same-origin');
  check(
    'shell served with nosniff + no-referrer + no-store',
    headers['x-content-type-options'] === 'nosniff' && headers['referrer-policy'] === 'no-referrer' && headers['cache-control'] === 'no-store',
  );
  const rootNonce = await page.evaluate(() => document.querySelector('qa-root')?.getAttribute('ngcspnonce') ?? null);
  check('per-response nonce substituted onto the root element', servedNonce !== '' && rootNonce === servedNonce, `nonce=${servedNonce.slice(0, 8)}…`);

  await page.waitForSelector('[data-testid="question-card"]', { timeout: 15_000 });
  const cardCount = await page.locator('[data-testid="question-card"]').count();
  check('app booted and rendered the question list', cardCount === questions.length, `${cardCount} cards`);
  console.log(`  [info] fixture questions served:  (harness constant, not a check)`);
  const titleText = (await page.locator('[data-testid="view-title"]').textContent())?.trim() ?? '';
  check('view title rendered from /state', titleText === 'Probe: architecture decisions', titleText);
  const progressText = (await page.locator('[data-testid="progress"]').textContent())?.trim() ?? '';
  check('progress label rendered from /state counters', progressText === '0 / 3 required answered', progressText);
  const stateRequests = findRequests('GET', '/state');
  check('at least one /state bootstrap request was made', stateRequests.length >= 1, `${stateRequests.length} request(s)`);
  check(
    'every /state request carried the write token header',
    stateRequests.length >= 1 && stateRequests.every((r) => r.tokenPresent),
    `${stateRequests.length} request(s)`,
  );

  // single
  const cardQ1 = page.locator('[data-testid="question-card"]').nth(0);
  await cardQ1.locator('input[type="radio"]').first().check();
  await waitFor(() => findRequests('POST', '/answer').length >= 1, 10_000, 'POST /answer (single)');
  const singleCall = findRequests('POST', '/answer')[0];
  check('single answer POST body shape', singleCall.body?.question_id === 'q1' && singleCall.body?.value === 'PostgreSQL', JSON.stringify(singleCall.body));
  check('answer POST carried the write token header', singleCall.tokenPresent);
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="save-chip"]').length > 0, null, { timeout: 10_000 });
  check('save indicator rendered after the save', ((await cardQ1.locator('[data-testid="save-chip"]').textContent()) ?? '').trim().length > 0);

  // multi
  const cardQ2 = page.locator('[data-testid="question-card"]').nth(1);
  await cardQ2.locator('input[type="checkbox"]').nth(0).check();
  await cardQ2.locator('input[type="checkbox"]').nth(2).check();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q2'), 10_000, 'POST /answer (multi)');
  const multiCall = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q2').pop();
  check(
    'multi answer POST body shape (non-empty array)',
    Array.isArray(multiCall.body?.value) && multiCall.body.value.length === 2 && multiCall.body.value.includes('Board') && multiCall.body.value.includes('Plane sync'),
    JSON.stringify(multiCall.body?.value),
  );

  // text (N3: maxlength + counter present)
  const cardQ3 = page.locator('[data-testid="question-card"]').nth(2);
  const textInput = cardQ3.locator('[data-testid="text-input"]');
  check('text input carries maxlength=4000 (N3)', (await textInput.getAttribute('maxlength')) === '4000');
  await textInput.fill('Please keep the release window short.');
  await textInput.blur();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q3'), 10_000, 'POST /answer (text)');
  const textCall = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q3').pop();
  check('text answer POST body shape (string)', typeof textCall.body?.value === 'string', JSON.stringify(textCall.body?.value));
  const textCounter = (await cardQ3.locator('[data-testid="text-counter"]').textContent())?.trim() ?? '';
  check('live character counter rendered', /^\d+ \/ 4000$/.test(textCounter), textCounter);

  // custom answer on a single question (N3: custom maxlength too)
  const cardQ4 = page.locator('[data-testid="question-card"]').nth(3);
  await cardQ4.locator('[data-testid="custom-toggle"]').click();
  const customInput = cardQ4.locator('[data-testid="custom-input"]');
  check('custom input carries maxlength=4000 (N3)', (await customInput.getAttribute('maxlength')) === '4000');
  await customInput.fill('After the freeze');
  await customInput.blur();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q4'), 10_000, 'POST /answer (custom)');
  const customCall = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q4').pop();
  check(
    'custom answer POST body shape ({mode:"custom", text})',
    customCall.body?.value?.mode === 'custom' && customCall.body?.value?.text === 'After the freeze',
    JSON.stringify(customCall.body?.value),
  );

  // ============ HYDRATION leg (qa-shell-hydration) — saved answers render on reopen ============
  console.log('--- hydration leg (qa-shell-hydration): saved answers render after reload ---');
  await page.reload({ waitUntil: 'load' });
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 15_000 });
  // single
  const hCard1 = page.locator('[data-testid="question-card"]').nth(0);
  const hRadio = hCard1.locator('input[type="radio"][value="PostgreSQL"]');
  check('hydration: single saved answer renders checked', await hRadio.isChecked());
  // multi
  const hCard2 = page.locator('[data-testid="question-card"]').nth(1);
  const hChecks = hCard2.locator('input[type="checkbox"]');
  // options order: Board, Q&A view, Plane sync
  check('hydration: multi "Board" renders checked', await hChecks.nth(0).isChecked());
  check('hydration: multi "Q&A view" renders unchecked', !(await hChecks.nth(1).isChecked()));
  check('hydration: multi "Plane sync" renders checked', await hChecks.nth(2).isChecked());
  // text
  const hCard3 = page.locator('[data-testid="question-card"]').nth(2);
  const hText = hCard3.locator('[data-testid="text-input"]');
  check('hydration: text saved answer renders in textarea', (await hText.inputValue()) === 'Please keep the release window short.');
  // custom
  const hCard4 = page.locator('[data-testid="question-card"]').nth(3);
  const hCustomToggle = hCard4.locator('[data-testid="custom-toggle"]');
  check('hydration: custom mode is ON after reload', (await hCustomToggle.textContent())?.includes('Use a listed option') === true);
  const hCustomInput = hCard4.locator('[data-testid="custom-input"]');
  check('hydration: custom saved text renders', (await hCustomInput.inputValue()) === 'After the freeze');

  // ============ S1 leg — per-question error set (no cross-card clearing) ============
  console.log('--- leg 1b (S1): a failed save is isolated to its card ---');
  failAnswerOnce = 'q2';
  const q2AnswerCountBefore = findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q2').length;
  await cardQ2.locator('input[type="checkbox"]').nth(1).check();
  await waitFor(
    () => findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q2').length > q2AnswerCountBefore,
    10_000,
    'POST /answer (q2, injected 500)',
  );
  const q2ChipAfterFailure = await waitFor(
    async () => {
      const chip = page.locator('[data-testid="question-card"]').nth(1).locator('[data-testid="save-chip"]');
      if ((await chip.count()) === 0) {
        return false;
      }
      return ((await chip.textContent()) ?? '').includes('Not saved');
    },
    10_000,
    'q2 Not-saved chip',
  ).then(() => true).catch(() => false);
  check('a failed save marks THAT card "Not saved — retry"', q2ChipAfterFailure === true);
  const footerAfterFailure = (await page.locator('[data-testid="save-state"]').textContent())?.trim() ?? '';
  check('the footer reports the unpersisted answer', /1 answer not saved/i.test(footerAfterFailure), footerAfterFailure);

  // A successful save on a DIFFERENT card must NOT clear q2's error (the S1 regression).
  await cardQ3.locator('[data-testid="text-input"]').fill('Please keep the release window short (edited).');
  await cardQ3.locator('[data-testid="text-input"]').blur();
  await waitFor(
    () => findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q3').length > 1,
    10_000,
    'POST /answer (q3 success)',
  );
  await page.waitForTimeout(400);
  const q2ChipAfterOtherSave = (await page.locator('[data-testid="question-card"]').nth(1).locator('[data-testid="save-chip"]').textContent().catch(() => null)) ?? '';
  const footerAfterOtherSave = (await page.locator('[data-testid="save-state"]').textContent())?.trim() ?? '';
  check('a later successful save does NOT clear the earlier card error (S1)', q2ChipAfterOtherSave.includes('Not saved'), q2ChipAfterOtherSave);
  check('the footer still reports the unpersisted answer after another save succeeds', /1 answer not saved/i.test(footerAfterOtherSave), footerAfterOtherSave);

  // Retrying THAT card clears only its own entry.
  await cardQ2.locator('input[type="checkbox"]').nth(1).uncheck();
  const q2Recovered = await waitFor(
    async () => {
      const chip = page.locator('[data-testid="question-card"]').nth(1).locator('[data-testid="save-chip"]');
      if ((await chip.count()) === 0) {
        return false;
      }
      const text = (await chip.textContent()) ?? '';
      return !text.includes('Not saved');
    },
    10_000,
    'q2 recovered chip',
  ).then(() => true).catch(() => false);
  const footerAfterRecovery = (await page.locator('[data-testid="save-state"]').textContent())?.trim() ?? '';
  check('a successful retry clears THAT card\'s error', q2Recovered === true);
  check('the footer drops the "not saved" line once the retry succeeded', !/not saved/i.test(footerAfterRecovery), footerAfterRecovery);

  // ============ S2 leg — request deadline (a hung request cannot pin the UI) ============
  console.log('--- leg 1c (S2): a hung /answer is aborted by the request deadline ---');
  stallAnswerOnce = 'q3';
  const stallStartedAt = Date.now();
  await cardQ3.locator('[data-testid="text-input"]').fill('This request will hang past the deadline.');
  await cardQ3.locator('[data-testid="text-input"]').blur();
  const timeoutChip = await waitFor(
    async () => {
      const chip = cardQ3.locator('[data-testid="save-chip"]');
      if ((await chip.count()) === 0) {
        return false;
      }
      return ((await chip.textContent()) ?? '').includes('Not saved');
    },
    30_000,
    'q3 timeout error chip',
  ).then(() => true).catch(() => false);
  const timeoutElapsed = Math.round((Date.now() - stallStartedAt) / 1000);
  check('a hung request surfaces as a save failure (network/timeout) instead of hanging forever', timeoutChip === true, `after ~${timeoutElapsed}s`);
  check('the deadline fired near the 15s bound (not an infinite hang)', timeoutElapsed >= 10 && timeoutElapsed <= 30, `${timeoutElapsed}s`);
  check('busy cleared: the notify button is usable again after the abort', (await page.locator('[data-testid="notify-btn"]').isDisabled()) === false);

  // ============ S2b leg — POST-HEADERS body stall (the deadline stays armed) ============
  console.log('--- leg 1d (S2b): headers sent, body never completes ⇒ deadline aborts the read ---');
  stallAnswerOnce = 'q4';
  const bodyStallStartedAt = Date.now();
  await cardQ4.locator('[data-testid="custom-input"]').fill('This response will stall after its headers.');
  await cardQ4.locator('[data-testid="custom-input"]').blur();
  const bodyStallChip = await waitFor(
    async () => {
      const chip = cardQ4.locator('[data-testid="save-chip"]');
      if ((await chip.count()) === 0) {
        return false;
      }
      return ((await chip.textContent()) ?? '').includes('Not saved');
    },
    30_000,
    'q4 post-headers-stall error chip',
  ).then(() => true).catch(() => false);
  const bodyStallElapsed = Math.round((Date.now() - bodyStallStartedAt) / 1000);
  check(
    'a stall AFTER the response headers still surfaces as a save failure',
    bodyStallChip === true,
    `after ~${bodyStallElapsed}s`,
  );
  check('the post-headers stall recovered within the deadline bound', bodyStallElapsed >= 10 && bodyStallElapsed <= 30, `${bodyStallElapsed}s`);
  check('busy cleared after the body-stall abort: the notify button is usable again', (await page.locator('[data-testid="notify-btn"]').isDisabled()) === false);

  // one notify action + hash disable gate + typed 409
  const notifyButton = page.locator('[data-testid="notify-btn"]');

  // Reload to a clean client state (no in-flight/errored saves) while the
  // server still holds the saved answers and has never been notified.
  await page.reload({ waitUntil: 'load' });
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 15_000 });
  check('no commit-btn exists in the DOM (one-button shell)', (await page.locator('[data-testid="commit-btn"]').count()) === 0);

  // (a) first load (never notified): ENABLED, reason "changes not yet notified"
  check('notify button is enabled on first load (never notified)', !(await notifyButton.isDisabled()));
  const reasonA = ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim();
  check('first load reason is "changes not yet notified"', reasonA === 'changes not yet notified', reasonA);

  // (b) a required question still unanswered: ENABLED, reason "required questions unanswered";
  //     click -> exactly one POST /notify (409), inline-error contains required_unanswered
  //     + missing ordinal, no notice banner, committedAt/null notifiedHash stay null,
  //     zero POST /commit.
  answers.delete('q1');
  await page.reload({ waitUntil: 'load' });
  await page.waitForSelector('[data-testid="question-card"]', { timeout: 15_000 });
  check('with a required question unanswered: notify button is enabled', !(await notifyButton.isDisabled()));
  const reasonB = ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim();
  check('unanswered reason is "required questions unanswered"', reasonB === 'required questions unanswered', reasonB);
  const notifyCountBeforeB = findRequests('POST', '/notify').length;
  const commitCountBeforeB = findRequests('POST', '/commit').length;
  await notifyButton.click();
  await waitFor(() => findRequests('POST', '/notify').length > notifyCountBeforeB, 10_000, 'POST /notify (required gate)');
  check('exactly one POST /notify was sent on the required-gate click', findRequests('POST', '/notify').length === notifyCountBeforeB + 1);
  await page.waitForSelector('[data-testid="inline-error"]', { timeout: 10_000 });
  const inlineB = ((await page.locator('[data-testid="inline-error"]').textContent()) ?? '').trim();
  check('inline-error contains required_unanswered', inlineB.includes('required_unanswered'), inlineB);
  check('inline-error contains the missing ordinal', inlineB.includes('missing ordinals: 1'), inlineB);
  check('notice banner is absent after the 409', (await page.locator('[data-testid="notice"]').count()) === 0);
  check('committedAt is still null after the 409', committedAt === null);
  check('notifiedHash is still null after the 409', notifiedHash === null);
  check('zero POST /commit across the required-gate click', findRequests('POST', '/commit').length === commitCountBeforeB);

  // (c) answer the remaining required questions: ENABLED, reason "changes not yet notified";
  //     ONE click -> exactly ONE POST /notify (200 notified:true), ZERO POST /commit,
  //     notice contains "notified", notify-btn DISABLED, reason "no changes since last notify";
  //     a second click is impossible (assert isDisabled instead).
  const q1Card = page.locator('[data-testid="question-card"]').nth(0);
  await q1Card.locator('input[type="radio"]').first().check();
  await waitFor(() => findRequests('POST', '/answer').some((r) => r.body?.question_id === 'q1'), 10_000, 'POST /answer (q1)');
  await waitFor(async () => ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim() === 'changes not yet notified', 10_000, 'reason becomes changes not yet notified');
  const reasonC = ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim();
  check('after answering: reason is "changes not yet notified"', reasonC === 'changes not yet notified', reasonC);
  check('after answering: notify button is enabled', !(await notifyButton.isDisabled()));
  const notifyCountBeforeC = findRequests('POST', '/notify').length;
  await notifyButton.click();
  await waitFor(() => findRequests('POST', '/notify').length > notifyCountBeforeC, 10_000, 'POST /notify (success)');
  check('exactly one POST /notify on the success click', findRequests('POST', '/notify').length === notifyCountBeforeC + 1);
  await page.waitForFunction(() => (document.querySelector('[data-testid="notice"]')?.textContent ?? '').includes('notified'), null, { timeout: 10_000 });
  const noticeC = ((await page.locator('[data-testid="notice"]').textContent()) ?? '').trim();
  check('success notice contains "notified"', noticeC.includes('notified'), noticeC);
  check('zero POST /commit after the success click', findRequests('POST', '/commit').length === 0);
  check('notify button is disabled after success', await notifyButton.isDisabled());
  const reasonC2 = ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim();
  check('after success reason is "no changes since last notify"', reasonC2 === 'no changes since last notify', reasonC2);
  check('second click impossible (button disabled)', await notifyButton.isDisabled());

  // (d) edit one answer: after its save ack the button is ENABLED, reason "changes not yet notified";
  //     click -> ONE more POST /notify (200), back to DISABLED; total /notify count == 2 across c+d.
  const q3InputD = page.locator('[data-testid="question-card"]').nth(2).locator('[data-testid="text-input"]');
  await q3InputD.fill('Please keep the release window short (re-edited).');
  await q3InputD.blur();
  await waitFor(() => findRequests('POST', '/answer').filter((r) => r.body?.question_id === 'q3').length > 1, 10_000, 'POST /answer (q3 edit)');
  await waitFor(async () => ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim() === 'changes not yet notified', 10_000, 'reason becomes changes not yet notified after edit');
  const reasonD = ((await page.locator('[data-testid="notify-reason"]').textContent()) ?? '').trim();
  check('after edit: reason is "changes not yet notified"', reasonD === 'changes not yet notified', reasonD);
  check('after edit: notify button is enabled', !(await notifyButton.isDisabled()));
  const notifyCountBeforeD = findRequests('POST', '/notify').length;
  await notifyButton.click();
  await waitFor(() => findRequests('POST', '/notify').length > notifyCountBeforeD, 10_000, 'POST /notify (second)');
  check('one more POST /notify on the second click', findRequests('POST', '/notify').length === notifyCountBeforeD + 1);
  check('total /notify across c+d == 2 (success clicks)', findRequests('POST', '/notify').length === notifyCountBeforeB + 3);
  await waitFor(async () => notifyButton.isDisabled(), 10_000, 'notify disabled after second success');
  check('notify button disabled again after second success', await notifyButton.isDisabled());
  check('total POST /commit == 0', findRequests('POST', '/commit').length === 0);

  const mainViolations = await collectViolations(page);
  check('zero CSP violations during the shell flow', mainViolations.length === 0, JSON.stringify(mainViolations.slice(0, 3)));
  check('zero uncaught page errors during the shell flow', pageErrors.length === 0, pageErrors.slice(0, 3).join(' | '));

  // ============ LEG 2 — TODAY leg (N1b): the daemon's CURRENT bytes ============
  // Real overlay CSP (`_QA_DETAIL_EMBED_CSP_TEMPLATE`, frame-ancestors 'self') and
  // real asset headers (no Access-Control-Allow-Origin). This leg records what the
  // committed daemon actually does — nothing here may be papered over.
  console.log("--- leg 2 (N1b): TODAY — daemon overlay CSP (frame-ancestors 'self') + real asset headers ---");
  detailCspMode = 'today';
  mermaidCorsMode = 'today';
  const todayErrorMark = consoleErrors.length;
  await openDetail(page, 0);
  await dumpFrameDebug(page, 'today');
  const todaySrc = await page.locator('[data-testid="detail-iframe"]').getAttribute('src');
  check(
    'detail dialog requests the overlay embed variant (?embed=overlay)',
    typeof todaySrc === 'string' && /\/detail\/1\?embed=overlay$/.test(todaySrc),
    todaySrc ?? '',
  );
  const todayHeading = await page
    .frameLocator('[data-testid="detail-iframe"]')
    .locator('h1.detail-question')
    .textContent({ timeout: 15_000 })
    .catch(() => null);
  check(
    "TODAY leg: the detail document RENDERS under the daemon's current overlay CSP",
    todayHeading === QUESTION_TEXT,
    `heading=${JSON.stringify(todayHeading)}`,
  );
  if (todayHeading === QUESTION_TEXT) {
    dependency(
      'N1-daemon-half-PREMISE',
      "EMPIRICAL CORRECTION: the frame is NOT refused today — `frame-ancestors 'self'` is matched against the protected resource's URL origin, which IS the embedding ancestor's origin, so the sandbox's opaque origin does not block it (Chromium 1223). Dropping frame-ancestors on the overlay variant remains the filed daemon change, but it is NOT required for the SPA frame to load; the required half is ?embed=overlay (leg 2b proves frame-ancestors 'none' DOES refuse)",
    );
  }
  const todayMermaidGlobal = await page
    .frameLocator('[data-testid="detail-iframe"]')
    .locator('body')
    .evaluate(() => typeof window.mermaid !== 'undefined')
    .catch(() => false);
  check(
    'TODAY leg: the vendored mermaid bundle is BLOCKED by the real asset headers (CORS, opaque origin)',
    todayMermaidGlobal === false,
  );
  const todaySvg = await page
    .frameLocator('[data-testid="detail-iframe"]')
    .locator('article svg')
    .count()
    .catch(() => 0);
  check('TODAY leg: no diagram is rendered (the mermaid bundle never executed)', todaySvg === 0, `${todaySvg} svg(s)`);
  const todayConsole = consoleErrors.slice(todayErrorMark);
  const corsVisible = todayConsole.filter((line) => /cors|access-control-allow-origin/i.test(line)).length;
  check('TODAY leg: the CORS refusal is VISIBLE in the console (not silent)', corsVisible >= 1, `${corsVisible} console line(s)`);
  if (corsVisible >= 1) {
    dependency(
      'mermaid-asset-cors',
      "the detail document loads the vendored mermaid bundle with crossorigin=\"anonymous\" integrity=… — inside the sandboxed (opaque-origin) iframe that fetch is CORS-mode and the real asset headers (`_ASSET_HEADERS` = nosniff + cache-control + default-src 'none') carry NO Access-Control-Allow-Origin, so the browser BLOCKS it and the mermaid path is dead in-frame. Daemon lane must either add `Access-Control-Allow-Origin: *` to the mermaid asset response or drop crossorigin/integrity on that tag in the overlay document",
    );
  }
  await page.locator('[data-testid="detail-close"]').click();
  await page.locator('[data-testid="detail-iframe"]').waitFor({ state: 'detached', timeout: 10_000 });
  check('TODAY leg: the dialog closes cleanly afterwards', (await dialogOpen(page)) === false);

  // ============ LEG 2b — CSP negative control: the TOP-LEVEL document ============
  // `_QA_DETAIL_CSP_TEMPLATE` carries frame-ancestors 'none'; serving it proves the
  // ?embed=overlay requirement is load-bearing (and that frame-ancestors refusals ARE
  // observable in this harness).
  console.log("--- leg 2b: negative control — top-level detail CSP (frame-ancestors 'none') ---");
  detailCspMode = 'top';
  const topErrorMark = consoleErrors.length;
  const topViolationMark = (await collectViolations(page)).length;
  await openDetail(page, 0);
  await page.waitForTimeout(1500);
  const topHeading = await page
    .frameLocator('[data-testid="detail-iframe"]')
    .locator('h1.detail-question')
    .textContent({ timeout: 2500 })
    .catch(() => null);
  const topConsole = consoleErrors.slice(topErrorMark);
  const topViolations = (await collectViolations(page)).slice(topViolationMark);
  const refusalSignal =
    topConsole.filter((line) => /frame-ancestors|refused to (?:display|frame)/i.test(line)).length +
    topViolations.filter((item) => /frame-ancestors/i.test(item.directive)).length;
  check(
    "negative control: frame-ancestors 'none' REFUSES the frame (the ?embed=overlay requirement is load-bearing)",
    topHeading === null && refusalSignal > 0,
    `heading=${topHeading === null ? 'absent' : 'RENDERED'}, refusal signals=${refusalSignal}`,
  );
  await page.locator('[data-testid="detail-close"]').click().catch(() => undefined);
  await page.locator('[data-testid="detail-iframe"]').waitFor({ state: 'detached', timeout: 10_000 }).catch(() => undefined);

  // ============ LEG 3 — END-STATE leg (N1a) ============
  // Sanctioned post-daemon-half shape: overlay CSP with frame-ancestors dropped AND
  // the ACAO the opaque-origin frame needs on the mermaid asset.
  console.log('--- leg 3 (N1a): END-STATE — overlay CSP (frame-ancestors dropped) + ACAO on the mermaid asset ---');
  detailCspMode = 'endstate';
  mermaidCorsMode = 'endstate';
  const endStateViolationMark = (await collectViolations(page)).length;
  const endStateErrorMark = pageErrors.length;
  const endStateConsoleMark = consoleErrors.length;
  await openDetail(page, 0);
  await dumpFrameDebug(page, 'endstate');
  const frame = page.frameLocator('[data-testid="detail-iframe"]');
  const endStateHeading = await frame.locator('h1.detail-question').textContent({ timeout: 15_000 }).catch(() => null);
  check(
    'END-STATE leg: the detail document COMMITS and renders under the sanctioned CSP',
    endStateHeading === QUESTION_TEXT,
    `heading=${JSON.stringify(endStateHeading)}`,
  );
  const endStateLegConsole = consoleErrors.slice(endStateConsoleMark);
  const sandboxAttr = await page.locator('[data-testid="detail-iframe"]').getAttribute('sandbox');
  check('detail iframe sandbox stays "allow-scripts" (no allow-same-origin, Option B rejected)', sandboxAttr === 'allow-scripts', sandboxAttr ?? '');

  // marked + DOMPurify + mermaid (S6): the markdown pipeline rewrote the article and
  // the mermaid fence became an SVG diagram.
  // The bundle's global shape is an implementation detail; the load is proven by the
  // absence of a CORS/violation for the asset plus the diagram itself below.
  const mermaidBlockedHere = endStateLegConsole.filter((line) => /cors|access-control-allow-origin/i.test(line)).length;
  check('END-STATE leg: the mermaid asset loads with no CORS block (ACAO present)', mermaidBlockedHere === 0, String(mermaidBlockedHere) + ' CORS line(s)');
  const markdownRewritten = await waitFor(
    async () => {
      try {
        return (await frame.locator('article h1').count()) > 0;
      } catch {
        return false;
      }
    },
    20_000,
    'marked + DOMPurify article rewrite',
  ).catch(() => false);
  check('marked + DOMPurify rewrote the article (h1 from the markdown heading)', markdownRewritten === true);
  const diagramRendered = await waitFor(
    async () => {
      try {
        return (await frame.locator('article svg').count()) > 0;
      } catch {
        return false;
      }
    },
    25_000,
    'mermaid SVG in the detail article',
  ).catch(() => false);
  check('mermaid fence rendered as an SVG diagram in the detail article (D4b/architect §3.8)', diagramRendered === true);

  const endStateViolations = (await collectViolations(page)).slice(endStateViolationMark);
  check('END-STATE leg: zero CSP violations (shell + detail frame)', endStateViolations.length === 0, JSON.stringify(endStateViolations.slice(0, 3)));
  check('END-STATE leg: zero uncaught page errors', pageErrors.length === endStateErrorMark);

  // N1 — the daemon's IN-DOCUMENT Esc handler posts the close message. Dispatch a
  // synthetic keydown INSIDE the frame: it never reaches the dialog's own document,
  // so a close here can only come from the frame's postMessage → the SPA listener.
  await page.evaluate(() => {
    window.__probeMessages = [];
  });
  const escapeDispatched = await frame
    .locator('body')
    .evaluate(() => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      return true;
    })
    .catch(() => false);
  // The dispatch itself is setup, not a check: the evidence is the DELIVERED message
  // plus the close below. Only a dispatch that could not run is a failure.
  if (escapeDispatched !== true) {
    check('synthetic Escape could be dispatched inside the detail frame', false, 'frame evaluate failed');
  }
  const closedByEscape = await waitFor(async () => !(await dialogOpen(page)), 10_000, 'dialog close from the in-document Esc handler').catch(() => false);
  const closeMessages = await page.evaluate(() =>
    (window.__probeMessages ?? []).filter((item) => item.type === 'qa-detail-close'),
  );
  check(
    'in-document Esc handler DELIVERS the close message to the parent (daemon targetOrigin path works)',
    closeMessages.length >= 1,
    JSON.stringify(closeMessages),
  );
  check(
    'that close message closes the dialog through the origin-checked, source-pinned listener',
    closedByEscape === true,
  );
  if (!closedByEscape || closeMessages.length === 0) {
    dependency(
      'N1-close-postmessage',
      "the overlay document's closeDetail() did not close the dialog via postMessage — check the targetOrigin it uses against the opaque-origin sandbox; the daemon lane owns that half",
    );
    await page.locator('[data-testid="detail-close"]').click().catch(() => undefined);
    await page.locator('[data-testid="detail-iframe"]').waitFor({ state: 'detached', timeout: 10_000 }).catch(() => undefined);
  }

  // Listener hardening: a foreign SOURCE and a wrong PAYLOAD must be ignored; a
  // correctly-shaped message from the frame itself must be honoured.
  await openDetail(page, 0);
  await page.frameLocator('[data-testid="detail-iframe"]').locator('h1.detail-question').textContent({ timeout: 15_000 }).catch(() => null);
  await page.evaluate(() => window.postMessage({ type: 'qa-detail-close' }, '*'));
  await page.waitForTimeout(700);
  check('a close message from a FOREIGN source (the parent window) is ignored', (await dialogOpen(page)) === true);
  await page
    .frameLocator('[data-testid="detail-iframe"]')
    .locator('body')
    .evaluate(() => window.parent.postMessage({ type: 'not-a-close' }, '*'));
  await page.waitForTimeout(700);
  check('a WRONG payload type from the frame is ignored', (await dialogOpen(page)) === true);
  await page
    .frameLocator('[data-testid="detail-iframe"]')
    .locator('body')
    .evaluate(() => window.parent.postMessage({ type: 'qa-detail-close' }, '*'));
  const closedByMessage = await waitFor(async () => !(await dialogOpen(page)), 10_000, 'dialog close from a correctly-shaped frame message').catch(() => false);
  check('a correctly-shaped close message FROM the detail frame closes the dialog', closedByMessage === true);

  // Nonce runtime: every <style> Angular/CDK injected must carry the served nonce.
  const currentNonce = await page.evaluate(() => document.querySelector('qa-root')?.getAttribute('ngcspnonce') ?? '');
  const injectedStyles = await page.evaluate(() =>
    Array.from(document.querySelectorAll('style')).map((style) => ({ nonce: style.nonce ?? '', size: (style.textContent ?? '').length })),
  );
  const nonceLess = injectedStyles.filter((style) => style.nonce !== currentNonce);
  check(
    'Angular/CDK injected at least one runtime <style> carrying the per-response nonce',
    injectedStyles.length >= 1 && nonceLess.length === 0,
    `${injectedStyles.length} injected style element(s), ${nonceLess.length} without the nonce`,
  );

  // Expected, named refusal classes (they ARE the evidence, not failures):
  //   - the TODAY leg's CORS block on the mermaid asset (real daemon headers)
  //   - the leg-2b frame-ancestors 'none' refusal (negative control)
  // The injected S1/S2 failures are deliberate 500s, so their resource-load line is
  // expected too.
  const EXPECTED_CONSOLE = /cors|access-control-allow-origin|err_failed|frame-ancestors|refused to (?:display|frame)|status of 500|status of 409/i;
  const expectedConsole = consoleErrors.filter((line) => EXPECTED_CONSOLE.test(line));
  const unexpectedConsole = consoleErrors.filter((line) => !EXPECTED_CONSOLE.test(line));
  console.log('  [info] console lines: total=' + String(consoleErrors.length) + ' expected-refusal=' + String(expectedConsole.length) + ' unexpected=' + String(unexpectedConsole.length));
  check('zero UNEXPECTED console errors (expected refusal classes named above)', unexpectedConsole.length === 0, unexpectedConsole.slice(0, 3).join(' | '));
  check('no fallback dependency hid a SPA failure: no uncaught page errors at all', pageErrors.length === 0, pageErrors.slice(0, 3).join(' | '));

  await browser.close();
  server.close();

  // ---- summary ----
  const failed = results.filter((item) => !item.ok);
  console.log('\n----------------------------- SUMMARY -----------------------------');
  console.log(`checks: ${results.length}  passed: ${results.length - failed.length}  failed: ${failed.length}`);
  console.log(`negative control (nonce-less <style>): ${failed.some((f) => f.name.includes('negative') || f.name.includes('EXACTLY ONE')) ? 'FAILED' : 'fired exactly once'}`);
  console.log(`END-STATE leg: ${failed.some((f) => f.name.startsWith('END-STATE')) ? 'FAIL' : 'PASS'}`);
  console.log("TODAY leg (N1b): detail frame RENDERS under the daemon's current overlay CSP; the mermaid bundle is blocked by the real asset headers — see the dependency lines");
  if (dependencies.length > 0) {
    console.log('DAEMON-DEPENDENCY items:');
    for (const item of dependencies) {
      console.log(`  - ${item.name}: ${item.detail}`);
    }
  } else {
    console.log('DAEMON-DEPENDENCY items: none');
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

main().catch((error) => {
  console.error(`\n[probe] FAILED: ${error instanceof Error ? error.message : String(error)}\n`);
  process.exit(1);
});
