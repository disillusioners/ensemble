import { InjectionToken } from '@angular/core';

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
  if (typeof viewId !== 'string' || viewId.trim() === '') {
    return null;
  }
  if (typeof token !== 'string') {
    return null;
  }
  return { viewId, token };
}
