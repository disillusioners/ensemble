import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import type { SafeResourceUrl } from '@angular/platform-browser';

export interface DetailDialogData {
  readonly ordinal: number;
  readonly questionText: string;
  /**
   * Angular's RESOURCE_URL sanitizer rejects plain strings for `iframe src` in a
   * browser app, so the dialog receives an already-trusted value. It is trusted
   * because it is derived ONLY from the baked view id + the numeric ordinal — no
   * viewer-controlled input ever reaches it — and it is always same-origin
   * (``frame-src 'self'``).
   */
  readonly url: SafeResourceUrl;
}

const EXPANDED_SIZE = { width: '100vw', height: '100vh' } as const;
const DEFAULT_SIZE = { width: 'min(960px, 96vw)', height: 'min(86vh, 880px)' } as const;

/**
 * Close-message contract (N1, Option A) — the daemon's overlay embed document emits
 * EXACTLY this payload from its in-document close/Escape handler:
 *
 *   window.parent.postMessage({ type: 'qa-detail-close' }, window.location.origin)
 *   (daemon/services/live_view_qa_render.py:1589-1593 — embed == "overlay")
 *
 * Sender identity is the load-bearing check: the message is accepted ONLY when
 * ``event.source`` IS this dialog's iframe ``contentWindow``. A `sandbox="allow-scripts"`
 * frame (no ``allow-same-origin``) has an OPAQUE origin, so the browser serializes
 * ``event.origin`` as the string "null" — an ``event.origin === location.origin``
 * equality can never hold for the sanctioned frame, while source identity is strictly
 * stronger anyway (origin equality would also admit any same-origin frame).
 * Therefore:
 *   - source must be this iframe's contentWindow (anything else: ignored);
 *   - the delivered origin must be the opaque "null" this sandbox produces, or our
 *     own origin (defensive, if the doc were ever served unframed);
 *   - the payload must be an object whose ``type`` is ``qa-detail-close``.
 * Anything else is silently ignored (the payload is never logged).
 * Additional keys are ignored for forward compatibility.
 */
const CLOSE_MESSAGE_TYPE = 'qa-detail-close';
const OPAQUE_ORIGIN = 'null';

@Component({
  selector: 'qa-detail-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './detail-dialog.component.html',
  styleUrl: './detail-dialog.component.scss',
})
export class DetailDialogComponent {
  protected readonly data = inject<DetailDialogData>(MAT_DIALOG_DATA);
  private readonly dialogRef = inject(MatDialogRef<DetailDialogComponent, void>);
  private readonly destroyRef = inject(DestroyRef);

  private readonly frameRef = viewChild.required<ElementRef<HTMLIFrameElement>>('frame');

  protected readonly expanded = signal(false);
  protected readonly frameLoaded = signal(false);

  constructor() {
    const onMessage = (event: MessageEvent): void => {
      if (!this.isCloseMessageFromFrame(event)) {
        return;
      }
      this.dialogRef.close();
    };
    window.addEventListener('message', onMessage);
    this.destroyRef.onDestroy(() => window.removeEventListener('message', onMessage));
  }

  protected toggleFullscreen(): void {
    const next = !this.expanded();
    this.expanded.set(next);
    const size = next ? EXPANDED_SIZE : DEFAULT_SIZE;
    this.dialogRef.updateSize(size.width, size.height);
  }

  protected onFrameLoad(): void {
    this.frameLoaded.set(true);
  }

  protected close(): void {
    this.dialogRef.close();
  }

  private isCloseMessageFromFrame(event: MessageEvent): boolean {
    const frame = this.frameRef().nativeElement;
    const source = event.source;
    // The sender must be THIS iframe's window — no other window can close the dialog.
    if (source === null || source !== frame.contentWindow) {
      return false;
    }
    // Opaque origin ("null") is what the sanctioned sandbox produces; our own
    // origin is accepted defensively. Any real foreign origin is refused.
    if (event.origin !== OPAQUE_ORIGIN && event.origin !== window.location.origin) {
      return false;
    }
    const payload: unknown = event.data;
    if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) {
      return false;
    }
    return (payload as Record<string, unknown>)['type'] === CLOSE_MESSAGE_TYPE;
  }
}
