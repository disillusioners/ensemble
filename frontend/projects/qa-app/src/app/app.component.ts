import { ChangeDetectionStrategy, Component, ElementRef, OnInit, computed, inject } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { DomSanitizer } from '@angular/platform-browser';

import type { AnswerValue, QaQuestion } from './models/qa.models';
import { DetailDialogComponent, type DetailDialogData } from './components/detail-dialog/detail-dialog.component';
import { QuestionCardComponent } from './components/question-card/question-card.component';
import { QaApiService } from './services/qa-api.service';
import { QaStateService } from './services/qa-state.service';

@Component({
  // Must match the host element in projects/qa-app/src/index.html — Angular reads
  // the CSP nonce from the ROOT element's ngCspNonce attribute.
  selector: 'qa-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [QuestionCardComponent],
  templateUrl: './app.component.html',
  styleUrl: './app.component.scss',
})
export class AppComponent implements OnInit {
  protected readonly state = inject(QaStateService);
  /**
   * S2 / R2 — the boot guard in index.html watches this host element for the
   * "app booted" signal (the `data-qa-booted` attribute). The guard only ever
   * reads the attribute; it never touches the app.
   */
  private readonly host = inject(ElementRef<HTMLElement>);
  private readonly api = inject(QaApiService);
  private readonly dialog = inject(MatDialog);
  private readonly sanitizer = inject(DomSanitizer);

  protected readonly fatalMessage = computed<string>(() => {
    switch (this.state.fatal()) {
      case 'missing-bootstrap':
        return 'This page was opened without a session. Re-open the link the creator shared with you.';
      case 'unauthorized':
        return 'Your write session has expired. Reload the page to continue with a fresh session.';
      case 'interstitial':
        return 'This view is passcode-protected. Enter the passcode from your link, then reload the page.';
      case 'not-found':
        return 'This view no longer exists.';
      default:
        return '';
    }
  });

  protected readonly saveLabel = computed<string>(() => {
    const retry = this.state.retryAfterSeconds();
    if (retry > 0) {
      return `Rate limited — retry in ${retry}s`;
    }
    // S1: a failed card outranks the transient "saved" indicator, so the footer can
    // never claim everything is saved while an answer is still unpersisted.
    const errored = this.state.erroredCount();
    if (errored > 0) {
      const noun = errored === 1 ? 'answer' : 'answers';
      return `${errored} ${noun} not saved — retry the highlighted question${errored === 1 ? '' : 's'}`;
    }
    switch (this.state.saveState()) {
      case 'saving':
        return 'Saving…';
      case 'saved':
        return 'All changes saved';
      default: {
        const remaining = this.state.remainingRequired();
        if (remaining > 0) {
          return `${remaining} required question${remaining === 1 ? '' : 's'} still unanswered`;
        }
        return 'All required questions answered';
      }
    }
  });

  protected readonly canRetry = computed<boolean>(() => {
    const fatal = this.state.fatal();
    return fatal === 'unauthorized' || fatal === 'interstitial' || fatal === 'not-found';
  });

  ngOnInit(): void {
    // S2 / R2 — FIRST statement on purpose: the boot guard treats this attribute
    // as the "the app booted" signal, so it must be set before anything can fail
    // (the guard removes its fallback on a late boot — the self-heal path).
    this.host.nativeElement.setAttribute('data-qa-booted', '1');
    void this.state.load();
  }

  protected onSave(questionId: string, value: AnswerValue): void {
    void this.state.saveAnswer(questionId, value);
  }

  protected onEditing(questionId: string, editing: boolean): void {
    this.state.setEdited(questionId, editing);
  }

  protected openDetail(question: QaQuestion): void {
    const data: DetailDialogData = {
      ordinal: question.ordinal,
      questionText: question.text,
      // Same-origin URL built from the baked view id + a numeric ordinal (no viewer
      // input); Angular requires an explicitly trusted RESOURCE_URL for iframe src.
      url: this.sanitizer.bypassSecurityTrustResourceUrl(this.api.detailUrl(question.ordinal)),
    };
    this.dialog.open(DetailDialogComponent, {
      data,
      panelClass: 'qa-dialog-panel',
      backdropClass: 'qa-dialog-backdrop',
      width: 'min(960px, 96vw)',
      maxWidth: '96vw',
      height: 'min(86vh, 880px)',
      maxHeight: '92vh',
      autoFocus: 'first-tabbable',
      restoreFocus: true,
      ariaLabel: `Detail for question ${question.ordinal}`,
    });
  }

  /** S3 — retry a non-fatal load failure (never renders "no questions" for it). */
  protected retryLoad(): void {
    void this.state.load();
  }

  protected reload(): void {
    if (typeof location !== 'undefined') {
      location.reload();
    }
  }

  protected formatTime(iso: string | null): string {
    if (iso === null || iso === '') {
      return '';
    }
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return '';
    }
    return new Intl.DateTimeFormat(undefined, {
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  }
}
