#!/usr/bin/env node
/**
 * qa-app post-build step — R-ASSET-PIN (O19) stable entry + build gates.
 *
 * Runs AFTER `ng build qa-app`. It:
 *   1. pins the entry bundle to STABLE, unhashed names — `entry.js` / `entry.css` —
 *      by copying the hashed entry files (lazy/hashed chunks keep their hashed,
 *      immutable names);
 *   2. rewrites the built shell `index.html` so the entry script/link reference the
 *      stable names by ABSOLUTE `/views/public/qa-app/` URLs;
 *   3. asserts the shell invariants the daemon depends on and FAILS the build
 *      (exit 1) on any violation;
 *   4. prints the initial-bundle sizes against the ruled 400 kB warn / 1 MB error
 *      budgets and the artifact paths (including the canonical qa-app output html
 *      the stage.sh required-source guard must key on).
 *
 * No fallback: the design rules the build gate fails if the stable entry is absent.
 */
import { copyFileSync, existsSync, readdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';

const HERE = dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = join(HERE, '..');
const OUT_DIR = join(FRONTEND_ROOT, 'dist', 'frontend', 'browser', 'qa-app');
const INDEX_PATH = join(OUT_DIR, 'index.html');

const DEPLOY_PREFIX = '/views/public/qa-app/';
const STABLE_JS = 'entry.js';
const STABLE_CSS = 'entry.css';

// Angular budgets: 1 kB = 1000 bytes, 1 MB = 1,000,000 bytes.
const INITIAL_WARN_BYTES = 400 * 1000;
const INITIAL_ERROR_BYTES = 1000 * 1000;

const SHELL_MARKER = '<meta name="ensemble-view" content="spa-shell">';
// The build's HTML rewriter lowercases attribute names (`ngCspNonce` -> `ngcspnonce`),
// so the gate matches case-insensitively; the __CSP_NONCE__ literal itself is what
// the daemon substitutes byte-for-byte and it must survive verbatim.
const NONCE_ATTR_RE = /ngcspnonce\s*=\s*"__CSP_NONCE__"/i;
const BOOTSTRAP_BLOCK_RE = /<script[^>]*\bid="ens-qa-bootstrap"[^>]*>/i;

const failures = [];
const notes = [];

function fail(message) {
  failures.push(message);
}

function check(condition, message) {
  if (!condition) {
    fail(message);
  }
}

function fatal(message) {
  console.error(`\n[qa-app postbuild] FAILED: ${message}\n`);
  process.exit(1);
}

function readAttr(attrs, name) {
  const match = new RegExp(`\\b${name}="([^"]*)"`, 'i').exec(attrs);
  return match === null ? null : match[1];
}

function bytes(size) {
  return `${size.toLocaleString('en-US')} B (${(size / 1000).toFixed(1)} kB)`;
}

function main() {
  if (!existsSync(INDEX_PATH)) {
    fatal(
      `no built shell at ${INDEX_PATH}\n` +
        'Run "ng build qa-app" first (or "npm run build", which builds the main frontend first).',
    );
  }

  const originalHtml = readFileSync(INDEX_PATH, 'utf8');

  // ---- locate the entry script + entry stylesheet in the generated shell ----
  const scriptTags = [...originalHtml.matchAll(/<script\b([^>]*)>/gi)].filter((m) => readAttr(m[1], 'src') !== null);
  const linkTags = [...originalHtml.matchAll(/<link\b([^>]*)>/gi)].filter((m) => {
    const rel = readAttr(m[1], 'rel');
    return rel !== null && rel.toLowerCase() === 'stylesheet';
  });

  if (scriptTags.length !== 1) {
    fatal(
      `expected exactly ONE <script src> (the entry bundle) in the built shell, found ${scriptTags.length}: ` +
        scriptTags.map((m) => readAttr(m[1], 'src')).join(', '),
    );
  }
  if (linkTags.length !== 1) {
    fatal(
      `expected exactly ONE <link rel="stylesheet"> (the entry stylesheet) in the built shell, found ${linkTags.length}`,
    );
  }

  const entryScriptSrc = readAttr(scriptTags[0][1], 'src');
  const entryCssHref = readAttr(linkTags[0][1], 'href');

  // ---- deployUrl pin: absolute, root-relative, under the deploy prefix ----
  check(
    entryScriptSrc.startsWith(DEPLOY_PREFIX),
    `entry script src is not absolute under ${DEPLOY_PREFIX}: "${entryScriptSrc}" (deployUrl regression)`,
  );
  check(
    entryCssHref.startsWith(DEPLOY_PREFIX),
    `entry stylesheet href is not absolute under ${DEPLOY_PREFIX}: "${entryCssHref}" (deployUrl regression)`,
  );
  if (failures.length > 0) {
    fatal(failures.join('\n  - '));
  }

  const entryScriptName = basename(entryScriptSrc);
  const entryCssName = basename(entryCssHref);
  const entryScriptPath = join(OUT_DIR, entryScriptName);
  const entryCssPath = join(OUT_DIR, entryCssName);

  check(existsSync(entryScriptPath), `entry script referenced by the shell is missing on disk: ${entryScriptName}`);
  check(existsSync(entryCssPath), `entry stylesheet referenced by the shell is missing on disk: ${entryCssName}`);
  if (failures.length > 0) {
    fatal(failures.join('\n  - '));
  }

  // ---- stable entry: copy hashed -> unhashed names (chunks keep hashed names) ----
  copyFileSync(entryScriptPath, join(OUT_DIR, STABLE_JS));
  copyFileSync(entryCssPath, join(OUT_DIR, STABLE_CSS));

  // ---- rewrite the shell to the stable absolute URLs ----
  let html = originalHtml
    .split(`src="${entryScriptSrc}"`)
    .join(`src="${DEPLOY_PREFIX}${STABLE_JS}"`)
    .split(`href="${entryCssHref}"`)
    .join(`href="${DEPLOY_PREFIX}${STABLE_CSS}"`);

  const tmpPath = `${INDEX_PATH}.tmp`;
  writeFileSync(tmpPath, html, 'utf8');
  renameSync(tmpPath, INDEX_PATH);

  // ================= build-gate assertions on the rewritten shell =================
  html = readFileSync(INDEX_PATH, 'utf8');
  const lower = html.toLowerCase();

  // marker
  check(html.includes(SHELL_MARKER), `shell marker is missing (expected the exact byte string: ${SHELL_MARKER})`);
  const markerIndex = html.indexOf(SHELL_MARKER);
  const firstScriptMatch = /<script\b[^>]*>/i.exec(html);
  check(firstScriptMatch !== null, 'built shell contains no script element at all — expected the injected entry bundle');
  check(
    markerIndex !== -1 &&
      firstScriptMatch !== null &&
      markerIndex < firstScriptMatch.index,
    'shell marker does not precede the first script element (renderer contract: marker in head, before any script)',
  );
  check(markerIndex !== -1 && markerIndex < 64 * 1024, 'shell marker is not inside the first 64 KiB (daemon sniff window)');

  // no <base> — C4: base-uri 'none' would block it
  check(!lower.includes('<base'), 'built shell contains a <base> element (C4: base-uri \'none\' would block it — use deployUrl only)');

  // nonce placeholder literal (attribute name case-insensitively; value verbatim)
  check(
    NONCE_ATTR_RE.test(html),
    'nonce placeholder literal is missing: expected a root-element ngCspNonce="__CSP_NONCE__" attribute (case-insensitive name)',
  );
  if (!html.includes('ngCspNonce="__CSP_NONCE__"') && NONCE_ATTR_RE.test(html)) {
    notes.push('build rewriter lowercased the root attribute name to ngcspnonce= (HTML attribute matching is case-insensitive; the daemon substitutes the __CSP_NONCE__ literal byte-for-byte)');
  }

  // publish-time bootstrap data block + view/token placeholders
  check(
    BOOTSTRAP_BLOCK_RE.test(html),
    'bootstrap data block is missing: expected <script type="application/json" id="ens-qa-bootstrap">',
  );
  check(html.includes('"view_id":'), 'bootstrap data block lost its "view_id" key');
  check(html.includes('"token":'), 'bootstrap data block lost its "token" key');
  check(html.includes('__VIEW_ID__'), 'bootstrap placeholder __VIEW_ID__ is missing from the built shell');
  check(html.includes('__TOKEN__'), 'bootstrap placeholder __TOKEN__ is missing from the built shell');

  // inline styles would be blocked by the nonce-only style-src
  check(!lower.includes('<style'), 'built shell contains a <style> element — set optimization.styles.inlineCritical:false (nonce-only style-src would block it)');

  // self-hosted fonts: no external http(s) reference at all
  check(!/(?:src|href)="https?:\/\//i.test(html), 'built shell references an EXTERNAL http(s) asset (fonts must be self-hosted / system stack)');

  // static inline style attributes would be blocked by the nonce-only style-src
  check(!/\sstyle\s*=/i.test(html), 'built shell contains a static style="..." attribute (blocked by nonce-only style-src; bind classes instead)');

  // every script src / stylesheet href is absolute under the deploy prefix
  const remainingScriptSrcs = [...html.matchAll(/<script\b([^>]*)>/gi)]
    .map((m) => readAttr(m[1], 'src'))
    .filter((src) => src !== null);
  const remainingCssHrefs = [...html.matchAll(/<link\b([^>]*)>/gi)]
    .map((m) => readAttr(m[1], 'rel')?.toLowerCase() === 'stylesheet' ? readAttr(m[1], 'href') : null)
    .filter((href) => href !== null);
  const modulePreloads = [...html.matchAll(/<link\b([^>]*)>/gi)]
    .filter((m) => readAttr(m[1], 'rel')?.toLowerCase() === 'modulepreload')
    .map((m) => readAttr(m[1], 'href'))
    .filter((href) => href !== null);

  check(remainingScriptSrcs.length === 1, `expected exactly one <script src> after rewrite, found ${remainingScriptSrcs.length}`);
  check(
    remainingScriptSrcs[0] === `${DEPLOY_PREFIX}${STABLE_JS}`,
    `entry script is not the stable name: found "${remainingScriptSrcs[0]}", expected "${DEPLOY_PREFIX}${STABLE_JS}"`,
  );
  check(
    remainingCssHrefs.length === 1 && remainingCssHrefs[0] === `${DEPLOY_PREFIX}${STABLE_CSS}`,
    `entry stylesheet is not the stable name: found [${remainingCssHrefs.join(', ')}], expected "${DEPLOY_PREFIX}${STABLE_CSS}"`,
  );
  for (const href of [...modulePreloads, ...remainingScriptSrcs, ...remainingCssHrefs]) {
    check(
      href.startsWith(DEPLOY_PREFIX),
      `shell reference is not absolute under ${DEPLOY_PREFIX}: "${href}"`,
    );
  }

  // stable entry files exist
  check(existsSync(join(OUT_DIR, STABLE_JS)), `${STABLE_JS} was not produced in ${OUT_DIR}`);
  check(existsSync(join(OUT_DIR, STABLE_CSS)), `${STABLE_CSS} was not produced in ${OUT_DIR}`);

  // D4b=V: mermaid lives in the detail document only — the shell bundle must not carry it
  const entryJsText = readFileSync(join(OUT_DIR, STABLE_JS), 'utf8');
  check(!/mermaid/i.test(entryJsText), 'entry bundle contains mermaid — D4b=V keeps mermaid out of the SPA shell');

  if (failures.length > 0) {
    fatal(`shell gate failed:\n  - ${failures.join('\n  - ')}`);
  }

  // ============================== size report ==============================
  const js = readFileSync(join(OUT_DIR, STABLE_JS));
  const css = readFileSync(join(OUT_DIR, STABLE_CSS));
  const initialRaw = js.length + css.length;
  const initialGzip = gzipSync(js, { level: 9 }).length + gzipSync(css, { level: 9 }).length;

  const outFiles = readdirSync(OUT_DIR)
    .filter((name) => name !== 'index.html' && statSync(join(OUT_DIR, name)).isFile())
    .sort();

  console.log('\n================ qa-app postbuild: STABLE ENTRY + BUILD GATES ================');
  console.log(`output dir            : ${OUT_DIR}`);
  console.log(`canonical shell html  : ${INDEX_PATH}`);
  console.log(`stable entry JS       : ${DEPLOY_PREFIX}${STABLE_JS}   (from ${entryScriptName})`);
  console.log(`stable entry CSS      : ${DEPLOY_PREFIX}${STABLE_CSS}   (from ${entryCssName})`);
  console.log('');
  console.log(`entry.js  raw ${bytes(js.length)} | gzip ${bytes(gzipSync(js, { level: 9 }).length)}`);
  console.log(`entry.css raw ${bytes(css.length)} | gzip ${bytes(gzipSync(css, { level: 9 }).length)}`);
  console.log(`initial total (raw)   : ${bytes(initialRaw)}  budget warn ${bytes(INITIAL_WARN_BYTES)} / error ${bytes(INITIAL_ERROR_BYTES)}`);
  console.log(`initial total (gzip)  : ${bytes(initialGzip)}`);
  const budgetState = initialRaw > INITIAL_ERROR_BYTES ? 'FAIL' : initialRaw > INITIAL_WARN_BYTES ? 'WARN' : 'PASS';
  console.log(`budget verdict (raw)  : ${budgetState}`);
  console.log('');
  console.log('artifacts:');
  for (const name of outFiles) {
    console.log(`  ${name}  ${bytes(statSync(join(OUT_DIR, name)).size)}`);
  }
  console.log('');
  console.log('stage.sh guard target (Phase 6, NOT edited here):');
  console.log(`  required source: frontend/dist/frontend/browser/qa-app/index.html`);
  console.log('');
  console.log('shell gate           : PASS (marker, no <base>, nonce literal, view/token placeholders, stable entry)');
  for (const note of notes) {
    console.log(`note                 : ${note}`);
  }
  console.log('==============================================================================\n');

  if (budgetState === 'FAIL') {
    fatal(`initial bundle ${bytes(initialRaw)} exceeds the 1 MB error budget — trim the app, do NOT raise the budget`);
  }
}

main();
