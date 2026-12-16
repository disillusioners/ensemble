import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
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
 * Detail dialog (D2=K): the daemon's detail HTML document is iframed, NOT fetched
 * into the shell. The iframe keeps the daemon's own CSP and runs sandboxed with
 * ``allow-scripts`` and WITHOUT ``allow-same-origin`` (opaque origin) — the shell
 * CSP only needs ``frame-src 'self'`` for the load itself.
 */
@Component({
  selector: 'qa-detail-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './detail-dialog.component.html',
  styleUrl: './detail-dialog.component.scss',
})
export class DetailDialogComponent {
  protected readonly data = inject<DetailDialogData>(MAT_DIALOG_DATA);
  private readonly dialogRef = inject(MatDialogRef<DetailDialogComponent, void>);

  protected readonly expanded = signal(false);
  protected readonly frameLoaded = signal(false);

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
}
