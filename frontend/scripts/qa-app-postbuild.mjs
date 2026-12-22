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
// SEC-N2: the bootstrap id must be the EXACT value on a STANDALONE id attribute —
// `\bid="` alone also matches `data-id="ens-qa-bootstrap"`, which would let the
// daemon's parser bind the wrong element.
const BOOTSTRAP_BLOCK_RE = /<script\b[^>]*\sid="ens-qa-bootstrap"[^>]*>/i;
// S7 + S2: the literal must appear in exactly FOUR attribute positions in the
// BUILT shell — the root element (ngCspNonce), the bootstrap data block
// (builder-copied nonce), the boot guard (S2 R2) and the injected entry script.
// This count is a property of the BUILT payload, not of the source (the source
// carries fewer literals; the builder adds the rest). Anything else (e.g. prose
// in a comment) breaks the pin.
const EXPECTED_NONCE_OCCURRENCES = 4;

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

  // nonce placeholder — S7: pinned to the three attribute positions, and the root
  // element INSIDE <body> must carry it (Angular reads the nonce only from the root
  // element it bootstraps, which must live under <body>).
  const bodyStart = lower.indexOf('<body');
  const bodyEnd = lower.lastIndexOf('</body>');
  check(bodyStart !== -1 && bodyEnd > bodyStart, 'built shell has no <body> … </body> span');
  const bodyHtml = bodyStart !== -1 && bodyEnd > bodyStart ? html.slice(bodyStart, bodyEnd) : '';
  const rootTagMatch = /<qa-root\b([^>]*)>/i.exec(bodyHtml);
  check(rootTagMatch !== null, 'root element <qa-root> is missing from <body>');
  check(
    rootTagMatch !== null && /ngcspnonce\s*=\s*"__CSP_NONCE__"/i.test(rootTagMatch[1]),
    '<qa-root> inside <body> does not carry ngCspNonce="__CSP_NONCE__" (the placeholder the serve path substitutes)',
  );
  const nonceOccurrences = html.split('__CSP_NONCE__').length - 1;
  check(
    nonceOccurrences === EXPECTED_NONCE_OCCURRENCES,
    `expected exactly ${EXPECTED_NONCE_OCCURRENCES} __CSP_NONCE__ occurrences (root attribute, bootstrap data block, boot guard, entry script), found ${nonceOccurrences} — a stray occurrence in prose/comments defeats the pin`,
  );
  if (!html.includes('ngCspNonce="__CSP_NONCE__"') && NONCE_ATTR_RE.test(html)) {
    notes.push('build rewriter lowercased the root attribute name to ngcspnonce= (HTML attribute matching is case-insensitive; the daemon substitutes the __CSP_NONCE__ literal byte-for-byte)');
  }

  // ============ L2 (STRUCTURAL, load-bearing) — the nonce/origin pin ============
  //
  // "executable inline <script>" = an inline script element (no src) whose type is
  // absent or a JS-executable type. EXCLUDED: the bootstrap data block
  // (type="application/json"), importmaps and JSON-LD — they are DATA, they do not
  // need a nonce to run, and counting them would make this pin drift. Without this
  // definition the pin below would be vacuous.
  const EXECUTABLE_SCRIPT_TYPES = new Set([
    'text/javascript',
    'application/javascript',
    'text/ecmascript',
    'application/ecmascript',
    'text/jscript',
    'application/x-javascript',
    'module',
  ]);

  function isExecutableInlineScript(attrs) {
    if (readAttr(attrs, 'src') !== null) {
      return false;
    }
    const type = readAttr(attrs, 'type');
    if (type === null) {
      return true;
    }
    return EXECUTABLE_SCRIPT_TYPES.has(type.trim().toLowerCase());
  }

  // Count the ATTRIBUTES, not the literals: a duplicated nonce attribute is a
  // different defect from a missing one.
  function countNonceAttributes(attrs) {
    return [...attrs.matchAll(/(?:^|\s)nonce\s*=/gi)].length;
  }

  const allScriptTags = [...html.matchAll(/<script\b([^>]*)>/gi)];
  const executableInlineScripts = allScriptTags.filter((m) => isExecutableInlineScript(m[1]));

  for (const match of executableInlineScripts) {
    const nonceAttributes = countNonceAttributes(match[1]);
    check(
      nonceAttributes === 1,
      `an executable inline <script> in the built shell carries ${nonceAttributes} nonce attributes (expected exactly 1): ${match[0]}`,
    );
    check(
      /\bnonce\s*=\s*"__CSP_NONCE__"/i.test(match[1]),
      `an executable inline <script> in the built shell does not carry the exact nonce attribute: ${match[0]} (the serve path substitutes this literal byte-for-byte, per request)`,
    );
  }

  // The boot guard (S2 / R2): exactly ONE element, exactly ONE nonce attribute.
  // Without the nonce the guard is CSP-blocked, fails silently, and the fallback
  // it exists to provide never appears.
  const guardOccurrences = html.split('data-ens-boot-guard').length - 1;
  check(
    guardOccurrences === 1,
    `expected exactly ONE boot-guard element (data-ens-boot-guard) in the built shell, found ${guardOccurrences}`,
  );
  const guardTags = allScriptTags.filter((m) => /data-ens-boot-guard/.test(m[1]));
  check(
    guardTags.length === 1,
    `the boot guard must be exactly one <script> element, found ${guardTags.length} script elements carrying data-ens-boot-guard`,
  );
  if (guardTags.length === 1) {
    const guardNonceAttributes = countNonceAttributes(guardTags[0][1]);
    check(
      guardNonceAttributes === 1,
      `the boot guard carries ${guardNonceAttributes} nonce attributes (expected exactly 1): ${guardTags[0][0]}`,
    );
    check(
      /\bnonce\s*=\s*"__CSP_NONCE__"/i.test(guardTags[0][1]),
      `the boot guard does not carry the exact nonce attribute: ${guardTags[0][0]} (without it the guard is CSP-blocked and dies silently)`,
    );
  }

  // The views-origin placeholder: EXACTLY ONCE as a STANDALONE token. A
  // prefix-extended variant (__VIEWS_ORIGIN__X, __VIEWS_ORIGINS__) survives the
  // serve-time substitution and kills the guard with a syntax error.
  const originStandalone = [
    ...html.matchAll(/(?<![A-Za-z0-9_])__VIEWS_ORIGIN__(?![A-Za-z0-9_])/g),
  ].length;
  check(
    originStandalone === 1,
    `expected exactly ONE standalone __VIEWS_ORIGIN__ token in the built shell, found ${originStandalone}`,
  );
  const originFamily = html.split('__VIEWS_ORIGIN').length - 1;
  check(
    originFamily === 1,
    `expected exactly ONE occurrence of the __VIEWS_ORIGIN placeholder family in the built shell, found ${originFamily} (a prefix-extended variant would survive substitution)`,
  );

  // No built-in CSP meta: the daemon's per-response policy must stay the ONLY
  // policy (@angular/build's autoCsp may default ON in a later release).
  check(
    !/<meta[^>]*http-equiv\s*=\s*["']?content-security-policy/i.test(html),
    "built shell carries a <meta http-equiv=\"Content-Security-Policy\"> — the daemon's per-response CSP must stay the only policy",
  );

  // The guard markers must survive the build.
  check(
    /data-testid\s*=\s*"qa-boot-fallback"/i.test(html),
    'the boot fallback container (data-testid="qa-boot-fallback") is missing from the built shell',
  );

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

  // external references: src/href, srcset, protocol-relative //host, CSS url(...)
  check(
    !/(?:src|href)\s*=\s*"https?:\/\//i.test(html) && !/\bsrcset\s*=/i.test(html) && !/(?:src|href)\s*=\s*"\/\//i.test(html),
    'built shell references an EXTERNAL asset (http(s)://, srcset= or protocol-relative //host) — fonts/assets must be self-hosted / system stack',
  );

  // static inline style attributes would be blocked by the nonce-only style-src
  check(!/\sstyle\s*=/i.test(html), 'built shell contains a static style="..." attribute (blocked by nonce-only style-src; bind classes instead)');

  // every script src / stylesheet href is absolute under the deploy prefix
  const remainingScriptTags = [...html.matchAll(/<script\b([^>]*)>/gi)];
  const remainingScriptAttrs = remainingScriptTags.map((m) => m[1]);
  const remainingScriptSrcs = remainingScriptTags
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
  const entryScriptAttrs = remainingScriptAttrs.find((attrs) => readAttr(attrs, 'src') !== null) ?? '';
  check(
    /\bnonce\s*=\s*"__CSP_NONCE__"/i.test(entryScriptAttrs),
    'the entry <script> does not carry nonce="__CSP_NONCE__" (the builder copies ngCspNonce onto it; the serve path substitutes it per request)',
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

  // S8 — scan EVERY emitted script/stylesheet (entry, hashed originals, any chunk):
  // no mermaid (D4b=V), no source maps, and no external URLs beyond the narrow
  // allow-list below (XML namespace URIs are identifiers, not fetches; angular.dev is
  // an error-documentation link constant baked into @angular/core).
  const EXTERNAL_URL_ALLOWLIST = /^(?:https?:\/\/www\.w3\.org\/|https:\/\/angular\.dev\/)/i;
  const emittedAssets = readdirSync(OUT_DIR).filter((name) => /\.(?:js|css)$/i.test(name)).sort();
  check(emittedAssets.length > 0, 'no emitted .js/.css assets found to scan');
  for (const name of emittedAssets) {
    const text = readFileSync(join(OUT_DIR, name), 'utf8');
    check(!/mermaid/i.test(text), `${name} mentions mermaid — D4b=V keeps mermaid out of the SPA shell (detail iframe only)`);
    check(!/sourceMappingURL/i.test(text), `${name} carries a sourceMappingURL — production bundles must not ship source maps`);
    const urls = [...text.matchAll(/https?:\/\/[^\s@"'`)\\]+/gi)].map((match) => match[0]);
    const external = urls.filter((url) => !EXTERNAL_URL_ALLOWLIST.test(url));
    if (external.length > 0) {
      check(false, `${name} references external URL(s): ${[...new Set(external)].slice(0, 3).join(', ')}`);
    }
    // S8: protocol-relative literals (`//host.tld`) are external too. The `[^:]`
    // guard keeps `https://` from matching at the second slash; a bare `//` inside
    // a regex/comment does not match unless it is followed by a hostname shape.
    const protocolRelative = [...text.matchAll(/(?:^|[^:])\/\/([a-z0-9-]+\.)+[a-z]{2,}/gim)].map((match) =>
      match[0].slice(1),
    );
    const foreignProtocolRelative = protocolRelative.filter((host) => !/^\/\/www\.w3\.org\//i.test(host));
    if (foreignProtocolRelative.length > 0) {
      check(false, `${name} references protocol-relative host(s): ${[...new Set(foreignProtocolRelative)].slice(0, 3).join(', ')}`);
    }
  }
  // CSS url(...) targets must stay local too (a font/image behind an absolute URL).
  for (const name of emittedAssets.filter((item) => item.endsWith('.css'))) {
    const cssText = readFileSync(join(OUT_DIR, name), 'utf8');
    const cssUrls = [...cssText.matchAll(/url\(\s*['"]?(https?:\/\/|\/\/)[^)]*/gi)].map((match) => match[0]);
    check(cssUrls.length === 0, `${name} has a remote url(...) target: ${cssUrls.slice(0, 2).join(', ')}`);
  }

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
  console.log('shell gate           : PASS (marker, no <base>, nonce literal x4, executable inline scripts nonce-gated, boot guard once, views-origin token once, no CSP meta, view/token placeholders, stable entry)');
  for (const note of notes) {
    console.log(`note                 : ${note}`);
  }
  console.log('==============================================================================\n');

  if (budgetState === 'FAIL') {
    fatal(`initial bundle ${bytes(initialRaw)} exceeds the 1 MB error budget — trim the app, do NOT raise the budget`);
  }
}

main();
