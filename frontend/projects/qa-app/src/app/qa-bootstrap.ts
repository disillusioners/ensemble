import { InjectionToken } from '@angular/core';

import { QA_VIEW_ID_PATTERN } from './models/qa.models';

/** In-memory session material for the shell. Never persisted, never logged. */
export interface QaBootstrap {
  readonly viewId: string;
  readonly token: string;
}

/**
 * HANDOFF CONTRACT (daemon lane):
 *
 * element id: ``ens-qa-bootstrap``
 * element:    ``<script type="application/json" id="ens-qa-bootstrap">``
 * JSON shape: ``{"view_id": <string>, "token": <string>}``
 * placeholders in the template: ``__VIEW_ID__`` / ``__TOKEN__`` at bare JSON value
 * positions; the publish step substitutes each with ``json.dumps(str(value))``.
 *
 * Escaping expectation: both values are daemon-generated hex strings (exactly like
 * the legacy page renderer, daemon/services/live_view_qa_render.py:1204-1209).
 * ``json.dumps`` supplies the quoting; because the block is raw script text, the
 * values must not contain the substring ``</script`` — daemon-generated hex cannot.
 * If value provenance ever broadens, escape ``/`` as ``\\/`` before insertion.
 */
export const QA_BOOTSTRAP_ELEMENT_ID = 'ens-qa-bootstrap';

export const QA_BOOTSTRAP = new InjectionToken<QaBootstrap | null>('QA_BOOTSTRAP');

/**
 * Read + consume the baked bootstrap block.
 *
 * The element is removed after reading so the raw payload does not linger in the
 * DOM; the values live on only inside the injection token (service memory).
 * Returns ``null`` when the block is absent or malformed — the shell then renders
 * its "missing session" state instead of booting a half-configured client.
 */
export function readQaBootstrap(): QaBootstrap | null {
  if (typeof document === 'undefined') {
    return null;
  }
  const element = document.getElementById(QA_BOOTSTRAP_ELEMENT_ID);
  if (element === null) {
    return null;
  }
  const raw = (element.textContent ?? '').trim();
  element.remove();
  if (raw === '') {
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof parsed !== 'object' || parsed === null) {
    return null;
  }
  const record = parsed as Record<string, unknown>;
  const viewId = record['view_id'];
  const token = record['token'];
  if (typeof viewId !== 'string') {
    return null;
  }
  // O3: the view id is pasted into the API base path, and encodeURIComponent does
  // NOT escape '.', so a hostile baked value like '..' would shift the path. Accept
  // only the conservative daemon-minted id shape.
  const shapedViewId = viewId.trim();
  if (!QA_VIEW_ID_PATTERN.test(shapedViewId)) {
    return null;
  }
  // The token is a daemon-generated hex string; it rides a request header, so the
  // only shape requirements are non-empty and free of control characters.
  if (typeof token !== 'string' || token === '' || token.length > 512) {
    return null;
  }
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001F\u007F]/.test(token)) {
    return null;
  }
  return { viewId: shapedViewId, token };
}
