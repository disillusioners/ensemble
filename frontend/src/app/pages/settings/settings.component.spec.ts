/**
 * Settings page spec — mirrors the component's section layout.
 *
 * Sub-systems covered: language/editor/timezone preference flows, VS
 * Code server control, blueprint peak hours, and the db-backed-settings
 * P3 daemon-settings section (render + validation + tier chips +
 * value-vs-source divergence + service contract). New sections append
 * one `// ═══ <Section> ═══` divider block (see the Timezone and
 * Daemon settings blocks for the house style); shared payload factories
 * (e.g. `daemonEntry()`) live beside the section that owns them.
 */
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { signal } from '@angular/core';
import { of, throwError, Subject } from 'rxjs';
import type { VSCodeStatusState } from '../../models';
import type {
  DaemonSettingEntry,
  DaemonSettingsResponse,
} from '../../services/settings.service';
import { SettingsComponent } from './settings.component';
import { SettingsService } from '../../services/settings.service';
import { WorkspaceService } from '../../services/workspace.service';

// Storage key matching the component
const STORAGE_KEY = 'settings-language-preference';
const EDITOR_STORAGE_KEY = 'settings-editor-preference';
const CUSTOM_OPTION_VALUE = 'Other (custom)';
const PREDEFINED_LANGUAGES = [
  'Auto',
  'English',
  'Spanish',
  'Chinese',
  'French',
  'German',
  'Japanese',
  'Korean',
  'Portuguese',
  'Russian',
  'Arabic',
  'Vietnamese',
  'Italian',
  'Dutch',
  'Hindi',
];
const STATUS_POLL_INTERVAL_MS = 2000;
const DEFAULT_EDITOR: EditorType = 'builtin';
type EditorType = 'builtin' | 'vscode';

interface VSCodeStatus {
  status: VSCodeStatusState;
}

// localStorage mock helpers
let localStorageData: Record<string, string> = {};
type StorageErrorMode = 'none' | 'get' | 'set' | 'remove' | 'all';
let localStorageErrorMode: StorageErrorMode = 'none';

const mockLocalStorage = {
  getItem: (key: string): string | null => {
    if (localStorageErrorMode === 'get' || localStorageErrorMode === 'all') throw new Error('localStorage unavailable');
    return localStorageData[key] ?? null;
  },
  setItem: (key: string, value: string): void => {
    if (localStorageErrorMode === 'set' || localStorageErrorMode === 'all') throw new Error('localStorage unavailable');
    localStorageData[key] = value;
  },
  removeItem: (key: string): void => {
    if (localStorageErrorMode === 'remove' || localStorageErrorMode === 'all') throw new Error('localStorage unavailable');
    delete localStorageData[key];
  },
  clear: () => {
    localStorageData = {};
  },
};

// Replace global localStorage
const originalLocalStorage = global.localStorage;
beforeAll(() => {
  Object.defineProperty(global, 'localStorage', {
    value: mockLocalStorage,
    writable: true,
    configurable: true,
  });
});

afterAll(() => {
  Object.defineProperty(global, 'localStorage', {
    value: originalLocalStorage,
    writable: true,
    configurable: true,
  });
});

beforeEach(() => {
  localStorageData = {};
  localStorageErrorMode = 'none';
});

// Mock MatSnackBar
class MockMatSnackBar {
  static lastOpen: { message: string; action?: string; options?: object } | null = null;

  open(message: string, action?: string, options?: { duration?: number; panelClass?: string }): void {
    MockMatSnackBar.lastOpen = { message, action, options };
  }

  static reset(): void {
    MockMatSnackBar.lastOpen = null;
  }
}

// Mock SettingsService
class MockSettingsService {
  getLanguagePreference = jest.fn();
  setLanguagePreference = jest.fn();
  getEditorPreference = jest.fn();
  setEditorPreference = jest.fn();
  getVscodeStatus = jest.fn();
  startVscodeServer = jest.fn();
  stopVscodeServer = jest.fn();
  getTimezonePreference = jest.fn();
  setTimezonePreference = jest.fn();
  getTimezoneOptions = jest.fn().mockReturnValue(of({ timezones: [] }));
  // Read-only "Ari is managing Empyrea" flag — OFF by default so the
  // row stays absent unless a spec explicitly turns it on.
  getAriManagingEmpyrea = jest.fn().mockReturnValue(of({ enabled: false }));
}

class MockWorkspaceService {
  setEditorMode = jest.fn();
}
// Testable SettingsComponent (mirrors actual component for testing)
class TestableSettingsComponent {
  readonly customOptionValue = CUSTOM_OPTION_VALUE;
  readonly selectedLanguage = signal<string>('Auto');
  readonly customLanguage = signal<string>('');
  readonly isCustom = signal<boolean>(false);
  readonly saving = signal<boolean>(false);

  // Editor preference state — public readonly to match production signal exposure
  readonly selectedEditor = signal<EditorType>(DEFAULT_EDITOR);
  readonly savedEditor = signal<EditorType>(DEFAULT_EDITOR);
  readonly applyingEditor = signal<boolean>(false);
  readonly vscodeStatus = signal<VSCodeStatus | null>(null);
  readonly editorDirty = signal<boolean>(false);

  private statusPollTimer: ReturnType<typeof setInterval> | null = null;

  constructor(
    private settingsService: MockSettingsService,
    private snackBar: MockMatSnackBar,
    private workspaceService: MockWorkspaceService = new MockWorkspaceService(),
  ) {}

  ngOnInit(): void {
    this.loadFromStorage();
    this.loadFromApi();
    this.loadEditorPreference();
  }

  ngOnDestroy(): void {
    this.stopStatusPolling();
  }

  private loadFromStorage(): void {
    let saved: string | null = null;
    try {
      saved = localStorage.getItem(STORAGE_KEY);
    } catch {
      // silently ignore
    }
    if (!saved) {
      return;
    }
    this.applyPreference(saved);
  }

  private loadFromApi(): void {
    let hadCachedValue = false;
    try {
      hadCachedValue = localStorage.getItem(STORAGE_KEY) !== null;
    } catch {
      hadCachedValue = false;
    }

    this.settingsService.getLanguagePreference().subscribe({
      next: (pref: { language: string }) => {
        const lang = pref?.language;
        if (lang) {
          this.applyPreference(lang);
          this.persistToStorage(lang);
        }
      },
      error: () => {
        if (!hadCachedValue) {
          this.selectedLanguage.set('Auto');
        }
        this.snackBar.open('Failed to load language preference', 'Dismiss', {
          duration: 5000,
          panelClass: 'error-snackbar',
        });
      },
    });
  }

  private loadEditorPreference(): void {
    let cached: string | null = null;
    try {
      cached = localStorage.getItem(EDITOR_STORAGE_KEY);
    } catch {
      cached = null;
    }

    const cachedEditor = this.coerceEditorType(cached);
    if (cachedEditor) {
      this.selectedEditor.set(cachedEditor);
      this.savedEditor.set(cachedEditor);
    }

    let hadCached = cached !== null;
    this.settingsService.getEditorPreference().subscribe({
      next: (resp: { editor: string }) => {
        const editor = this.coerceEditorType(resp?.editor);
        if (editor) {
          this.selectedEditor.set(editor);
          this.savedEditor.set(editor);
          this.editorDirty.set(false);
          this.persistEditorToStorage(editor);
          if (editor === 'vscode') {
            this.startStatusPolling();
          }
        }
      },
      error: () => {
        if (!hadCached) {
          this.selectedEditor.set(DEFAULT_EDITOR);
          this.savedEditor.set(DEFAULT_EDITOR);
        }
        this.snackBar.open('Failed to load editor preference', 'Dismiss', {
          duration: 5000,
          panelClass: 'error-snackbar',
        });
      },
    });
  }

  private coerceEditorType(value: string | null | undefined): EditorType | null {
    if (value === 'builtin' || value === 'vscode') {
      return value;
    }
    return null;
  }

  onEditorSelectionChange(editor: EditorType): void {
    this.selectedEditor.set(editor);
    this.editorDirty.set(editor !== this.savedEditor());
  }

  saveEditor(): void {
    const target = this.selectedEditor();
    this.applyingEditor.set(true);
    this.settingsService.setEditorPreference(target).subscribe({
      next: (resp: { editor: string }) => {
        const confirmed = this.coerceEditorType(resp?.editor) ?? target;
        this.savedEditor.set(confirmed);
        this.editorDirty.set(false);
        this.persistEditorToStorage(confirmed);
        this.applyingEditor.set(false);
        this.workspaceService.setEditorMode(confirmed);
        this.snackBar.open(`Editor preference set to ${this.editorLabel(confirmed)}`, 'Close', {
          duration: 3000,
          panelClass: 'success-snackbar',
        });
        if (confirmed === 'vscode') {
          this.startStatusPolling();
        } else {
          this.stopStatusPolling();
          this.vscodeStatus.set(null);
        }
      },
      error: (err: { status?: number; error?: { detail?: { error?: string; detail?: string } } }) => {
        this.applyingEditor.set(false);
        // Mirror of the production error handler — surface the specific reason
        // from the backend's `detail.error` so the user can act on it
        // (install binary, check logs, restart daemon) instead of a single
        // catch-all hint. All other failures get a generic message.
        const isUnavailable = err?.status === 503;
        let message: string;
        if (isUnavailable) {
          const detail = err?.error?.detail;
          switch (detail?.error) {
            case 'code-server binary not found':
              message = 'VS Code editor (code-server) is not installed. Install code-server and try again.';
              break;
            case 'VS Code server failed to start':
              message = detail?.detail?.trim() || 'VS Code server failed to start. Check server logs for details.';
              break;
            case 'VS Code server manager not initialized':
              message = 'VS Code server manager not initialized. Try restarting the daemon.';
              break;
            case 'Project repository not initialized':
              message = 'VS Code settings cannot be saved — project repository is not initialized. Restart the daemon.';
              break;
            default:
              // Malformed/missing detail — fall back to the historical generic hint.
              message = 'VS Code editor is not installed. Install code-server and try again.';
          }
        } else {
          message = 'Failed to save editor preference';
        }
        this.snackBar.open(message, 'Dismiss', {
          duration: 5000,
          panelClass: 'error-snackbar',
        });
      },
    });
  }

  private startStatusPolling(): void {
    this.stopStatusPolling();
    this.statusPollTimer = setInterval(() => this.pollStatus(), STATUS_POLL_INTERVAL_MS);
    this.pollStatus();
  }

  private stopStatusPolling(): void {
    if (this.statusPollTimer !== null) {
      clearInterval(this.statusPollTimer);
      this.statusPollTimer = null;
    }
  }

  private pollStatus(): void {
    this.settingsService.getVscodeStatus().subscribe({
      next: (status: VSCodeStatus) => {
        this.vscodeStatus.set(status);
        if (status?.status === 'running' || status?.status === 'stopped' || status?.status === 'crashed') {
          this.stopStatusPolling();
        }
      },
      error: () => {
        this.vscodeStatus.set({ status: 'stopped' });
      },
    });
  }

  vscodeStatusLabel(): string {
    const status = this.vscodeStatus()?.status;
    switch (status) {
      case 'running':
        return 'Running';
      case 'starting':
        return 'Starting...';
      case 'stopping':
        return 'Stopping...';
      case 'stopped':
        return 'Stopped';
      case 'crashed':
        return 'Crashed';
      default:
        return 'Not started';
    }
  }

  vscodeStatusClass(): string {
    switch (this.vscodeStatus()?.status) {
      case 'running':
        return 'running';
      case 'starting':
        return 'starting';
      case 'stopping':
        return 'stopping';
      case 'stopped':
        return 'stopped';
      case 'crashed':
        return 'crashed';
      default:
        return '';
    }
  }

  editorLabel(editor: EditorType): string {
    return editor === 'vscode' ? 'VS Code' : 'Built-in Editor';
  }

  private persistEditorToStorage(editor: EditorType): void {
    try {
      localStorage.setItem(EDITOR_STORAGE_KEY, editor);
    } catch {
      // silently ignore
    }
  }

  private applyPreference(language: string): void {
    if (PREDEFINED_LANGUAGES.includes(language)) {
      this.selectedLanguage.set(language);
      this.isCustom.set(false);
    } else {
      this.selectedLanguage.set(CUSTOM_OPTION_VALUE);
      this.isCustom.set(true);
      this.customLanguage.set(language);
    }
  }

  private persistToStorage(language: string): void {
    try {
      localStorage.setItem(STORAGE_KEY, language);
    } catch {
      // silently ignore
    }
  }

  onLanguageChange(value: string): void {
    if (value === CUSTOM_OPTION_VALUE) {
      this.isCustom.set(true);
      return;
    }
    this.isCustom.set(false);
    this.save(value);
  }

  onCustomLanguageChange(event: Event): void {
    const target = event.target as HTMLInputElement;
    this.customLanguage.set(target.value);
  }

  saveCustom(): void {
    const lang = this.customLanguage().trim();
    if (!lang) {
      return;
    }
    this.save(lang);
  }

  private save(language: string): void {
    const previousSelectedLanguage = this.selectedLanguage();
    const previousCustomLanguage = this.customLanguage();

    this.saving.set(true);
    this.settingsService.setLanguagePreference(language).subscribe({
      next: () => {
        this.applyPreference(language);
        this.persistToStorage(language);
        this.saving.set(false);
        this.snackBar.open(`Language preference set to ${language}`, 'Close', {
          duration: 3000,
          panelClass: 'success-snackbar',
        });
      },
      error: () => {
        this.selectedLanguage.set(previousSelectedLanguage);
        this.customLanguage.set(previousCustomLanguage);
        this.saving.set(false);
        this.snackBar.open('Failed to save language preference', 'Dismiss', {
          duration: 5000,
          panelClass: 'error-snackbar',
        });
      },
    });
  }
}

describe('SettingsComponent', () => {
  let service: MockSettingsService;
  let snackBar: MockMatSnackBar;
  let component: TestableSettingsComponent;

  beforeEach(() => {
    service = new MockSettingsService();
    snackBar = new MockMatSnackBar();
    MockMatSnackBar.reset();
    jest.clearAllMocks();
    // Safe defaults so the editor section doesn't break the legacy language
    // tests that don't care about editor preference. Tests that care about
    // editor behavior override these mocks explicitly.
    service.getEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
    service.getVscodeStatus.mockReturnValue(
      of({ status: 'starting' }),
    );
    service.setEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
  });

  describe('initialization', () => {
    it('should create with default values', () => {
      component = new TestableSettingsComponent(service, snackBar);
      expect(component.selectedLanguage()).toBe('Auto');
      expect(component.isCustom()).toBe(false);
      expect(component.customLanguage()).toBe('');
      expect(component.saving()).toBe(false);
    });

    it('should call getLanguagePreference on ngOnInit', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(service.getLanguagePreference).toHaveBeenCalledTimes(1);
    });

    it('should default to Auto with no localStorage and no API', () => {
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network error')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe('Auto');
      expect(component.isCustom()).toBe(false);
    });
  });

  describe('API success — predefined language', () => {
    beforeEach(() => {
      component = new TestableSettingsComponent(service, snackBar);
    });

    it('should set selectedLanguage to French when API returns French', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe('French');
      expect(component.isCustom()).toBe(false);
      expect(component.customLanguage()).toBe('');
    });

    it('should set selectedLanguage to Spanish when API returns Spanish', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'Spanish' }));
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe('Spanish');
      expect(component.isCustom()).toBe(false);
    });

    it('should set selectedLanguage to English when API returns English', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe('English');
      expect(component.isCustom()).toBe(false);
    });

    it('should persist the loaded value to localStorage', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'Japanese' }));
      component.ngOnInit();
      expect(localStorageData[STORAGE_KEY]).toBe('Japanese');
    });
  });

  describe('API success — custom (non-predefined) language', () => {
    beforeEach(() => {
      component = new TestableSettingsComponent(service, snackBar);
    });

    it('should set isCustom=true when API returns Thai', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'Thai' }));
      component.ngOnInit();
      expect(component.isCustom()).toBe(true);
      expect(component.selectedLanguage()).toBe(CUSTOM_OPTION_VALUE);
      expect(component.customLanguage()).toBe('Thai');
    });

    it('should set isCustom=true for any non-predefined value', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'Klingon' }));
      component.ngOnInit();
      expect(component.isCustom()).toBe(true);
      expect(component.customLanguage()).toBe('Klingon');
    });
  });

  describe('localStorage caching — synchronous init', () => {
    it('should load from localStorage before API completes', () => {
      localStorageData[STORAGE_KEY] = 'French';
      // Use a deferred observable that never emits synchronously — simulates
      // a pending API call. The localStorage value should still be reflected
      // in selectedLanguage immediately after ngOnInit.
      service.getLanguagePreference.mockReturnValue({
        subscribe: (_observer: unknown) => {
          // intentionally never emits
        },
      });

      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();

      // localStorage value is loaded synchronously
      expect(component.selectedLanguage()).toBe('French');
      expect(component.isCustom()).toBe(false);
    });

    it('should treat localStorage value as custom when not predefined', () => {
      // Note: API success wins over localStorage, so for this test we
      // make the API error out — that way the localStorage value is
      // what sticks and we can verify the custom split.
      localStorageData[STORAGE_KEY] = 'Klingon';
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe(CUSTOM_OPTION_VALUE);
      expect(component.isCustom()).toBe(true);
      expect(component.customLanguage()).toBe('Klingon');
    });

    it('should not throw when localStorage is unavailable on getItem', () => {
      localStorageErrorMode = 'get';
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network')));
      component = new TestableSettingsComponent(service, snackBar);
      expect(() => component.ngOnInit()).not.toThrow();
    });

    it('should not throw when localStorage is unavailable on setItem', () => {
      localStorageErrorMode = 'set';
      service.getLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component = new TestableSettingsComponent(service, snackBar);
      expect(() => component.ngOnInit()).not.toThrow();
    });

    it('should fall back to Auto when both localStorage and API fail', () => {
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe('Auto');
    });
  });

  describe('API error — preserves localStorage value', () => {
    it('should keep localStorage value when API errors', () => {
      localStorageData[STORAGE_KEY] = 'German';
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network error')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedLanguage()).toBe('German');
      expect(component.isCustom()).toBe(false);
    });

    it('should show error snackbar on get failure', () => {
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network error')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(MockMatSnackBar.lastOpen).toEqual({
        message: 'Failed to load language preference',
        action: 'Dismiss',
        options: { duration: 5000, panelClass: 'error-snackbar' },
      });
    });

    it('should not remove localStorage entry on API error', () => {
      localStorageData[STORAGE_KEY] = 'Spanish';
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network error')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(localStorageData[STORAGE_KEY]).toBe('Spanish');
    });
  });

  describe('onLanguageChange', () => {
    beforeEach(() => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      jest.clearAllMocks();
    });

    it('should set isCustom=true without saving when Other (custom) selected', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: CUSTOM_OPTION_VALUE }));
      component.onLanguageChange(CUSTOM_OPTION_VALUE);
      expect(component.isCustom()).toBe(true);
      expect(service.setLanguagePreference).not.toHaveBeenCalled();
    });

    it('should save immediately when predefined language selected', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component.onLanguageChange('French');
      expect(component.isCustom()).toBe(false);
      expect(service.setLanguagePreference).toHaveBeenCalledWith('French');
    });

    it('should set isCustom=false when switching from custom to predefined', () => {
      component.isCustom.set(true);
      service.setLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component.onLanguageChange('French');
      expect(component.isCustom()).toBe(false);
    });
  });

  describe('save flow — predefined', () => {
    beforeEach(() => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      MockMatSnackBar.reset();
      jest.clearAllMocks();
    });

    it('should transition saving signal during save', () => {
      // Build a manual observable so we can observe saving=true
      // before the response resolves.
      let capturedSavingDuringEmit: boolean | null = null;
      service.setLanguagePreference.mockImplementation(() => ({
        subscribe: (observer: { next: (v: { language: string }) => void }) => {
          capturedSavingDuringEmit = component.saving();
          observer.next({ language: 'French' });
        },
      }));

      component.onLanguageChange('French');

      expect(capturedSavingDuringEmit).toBe(true);
      expect(component.saving()).toBe(false);
    });

    it('should write localStorage on success', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component.onLanguageChange('French');
      expect(localStorageData[STORAGE_KEY]).toBe('French');
    });

    it('should show success snackbar', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component.onLanguageChange('French');
      expect(MockMatSnackBar.lastOpen).toEqual({
        message: 'Language preference set to French',
        action: 'Close',
        options: { duration: 3000, panelClass: 'success-snackbar' },
      });
    });

    it('should not overwrite localStorage with a failed-save value', () => {
      // Pre-populate localStorage so we can verify it is NOT replaced
      // by the failed-save value 'French'.
      localStorageData[STORAGE_KEY] = 'English';
      service.setLanguagePreference.mockReturnValue(throwError(() => new Error('Save failed')));
      component.onLanguageChange('French');
      expect(localStorageData[STORAGE_KEY]).toBe('English');
    });

    it('should show error snackbar on save failure', () => {
      service.setLanguagePreference.mockReturnValue(throwError(() => new Error('Save failed')));
      component.onLanguageChange('French');
      expect(MockMatSnackBar.lastOpen).toEqual({
        message: 'Failed to save language preference',
        action: 'Dismiss',
        options: { duration: 5000, panelClass: 'error-snackbar' },
      });
    });

    it('should set saving=false after success', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'French' }));
      component.onLanguageChange('French');
      expect(component.saving()).toBe(false);
    });

    it('should set saving=false after error', () => {
      service.setLanguagePreference.mockReturnValue(throwError(() => new Error('Save failed')));
      component.onLanguageChange('French');
      expect(component.saving()).toBe(false);
    });

    // W1: state sync on save success
    it('should sync selectedLanguage to the saved value on success', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'French' }));
      expect(component.selectedLanguage()).toBe('English');
      component.onLanguageChange('French');
      expect(component.selectedLanguage()).toBe('French');
    });

    // W1: revert on save failure
    it('should revert selectedLanguage to the previous value on failure', () => {
      // Start with English (loaded via API in beforeEach).
      expect(component.selectedLanguage()).toBe('English');
      service.setLanguagePreference.mockReturnValue(throwError(() => new Error('Save failed')));
      component.onLanguageChange('French');
      // Save was rejected, so the dropdown model should be restored.
      expect(component.selectedLanguage()).toBe('English');
    });
  });

  describe('saveCustom flow', () => {
    beforeEach(() => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      MockMatSnackBar.reset();
      jest.clearAllMocks();
    });

    it('should not save when custom input is empty', () => {
      component.isCustom.set(true);
      component.customLanguage.set('');
      component.saveCustom();
      expect(service.setLanguagePreference).not.toHaveBeenCalled();
    });

    it('should not save when custom input is whitespace only', () => {
      component.isCustom.set(true);
      component.customLanguage.set('   ');
      component.saveCustom();
      expect(service.setLanguagePreference).not.toHaveBeenCalled();
    });

    it('should trim and save when custom input has content', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'Thai' }));
      component.isCustom.set(true);
      component.customLanguage.set('  Thai  ');
      component.saveCustom();
      expect(service.setLanguagePreference).toHaveBeenCalledWith('Thai');
    });

    it('should persist trimmed custom value to localStorage on success', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'Thai' }));
      component.isCustom.set(true);
      component.customLanguage.set('  Thai  ');
      component.saveCustom();
      expect(localStorageData[STORAGE_KEY]).toBe('Thai');
    });

    it('should show success snackbar with trimmed value', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'Thai' }));
      component.isCustom.set(true);
      component.customLanguage.set('  Thai  ');
      component.saveCustom();
      expect(MockMatSnackBar.lastOpen?.message).toBe('Language preference set to Thai');
    });

    // Regression: dropping a raw custom value into selectedLanguage left the
    // mat-select with no matching <mat-option> and rendered unhighlighted.
    // After a successful custom save, selectedLanguage must hold the
    // CUSTOM_OPTION_VALUE sentinel (matching the "Other (custom)" option)
    // and customLanguage must hold the actual typed text.
    it('should sync selectedLanguage to CUSTOM_OPTION_VALUE after custom save', () => {
      service.setLanguagePreference.mockReturnValue(of({ language: 'Swedish' }));
      component.isCustom.set(true);
      component.customLanguage.set('Swedish');
      component.saveCustom();
      expect(component.selectedLanguage()).toBe(CUSTOM_OPTION_VALUE);
      expect(component.customLanguage()).toBe('Swedish');
      expect(component.isCustom()).toBe(true);
    });
  });

  describe('onCustomLanguageChange', () => {
    beforeEach(() => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
    });

    it('should update customLanguage signal from input event', () => {
      const event = { target: { value: 'Klingon' } } as unknown as Event;
      component.onCustomLanguageChange(event);
      expect(component.customLanguage()).toBe('Klingon');
    });
  });

  describe('editor preference — initialization', () => {
    it('should default to builtin with no API and no localStorage', () => {
      service.getLanguagePreference.mockReturnValue(throwError(() => new Error('Network error')));
      service.getEditorPreference.mockReturnValue(throwError(() => new Error('Network error')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedEditor()).toBe('builtin');
      expect(component.savedEditor()).toBe('builtin');
      expect(component.editorDirty()).toBe(false);
    });

    it('should call getEditorPreference on ngOnInit', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(service.getEditorPreference).toHaveBeenCalledTimes(1);
    });

    it('should populate signals from API response', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedEditor()).toBe('vscode');
      expect(component.savedEditor()).toBe('vscode');
      expect(component.editorDirty()).toBe(false);
    });

    it('should persist loaded editor to localStorage', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(localStorageData[EDITOR_STORAGE_KEY]).toBe('vscode');
    });

    it('should seed from localStorage when API is pending', () => {
      localStorageData[EDITOR_STORAGE_KEY] = 'vscode';
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      // Deferred observable — never emits synchronously
      service.getEditorPreference.mockReturnValue({
        subscribe: (_observer: unknown) => {
          // intentionally never emits
        },
      });
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      // Cached value is used as both selected and saved so the UI starts non-dirty
      expect(component.selectedEditor()).toBe('vscode');
      expect(component.savedEditor()).toBe('vscode');
    });

    it('should ignore invalid cached editor values', () => {
      localStorageData[EDITOR_STORAGE_KEY] = 'not-a-valid-editor';
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(throwError(() => new Error('Network')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      // Invalid cache value is treated as no cache — fallback to default on API error
      expect(component.selectedEditor()).toBe('builtin');
      expect(component.savedEditor()).toBe('builtin');
    });

    it('should fall back to default when API fails and no cache exists', () => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(throwError(() => new Error('Network')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedEditor()).toBe('builtin');
      expect(component.savedEditor()).toBe('builtin');
    });

    it('should preserve cached value when API fails', () => {
      localStorageData[EDITOR_STORAGE_KEY] = 'vscode';
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(throwError(() => new Error('Network')));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      expect(component.selectedEditor()).toBe('vscode');
      expect(component.savedEditor()).toBe('vscode');
    });

    it('should start polling status when loaded editor is vscode', () => {
      jest.useFakeTimers();
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      service.getVscodeStatus.mockReturnValue(
        of({ status: 'starting' }),
      );
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      // First immediate poll fires on subscribe
      expect(service.getVscodeStatus).toHaveBeenCalledTimes(1);
      // Advance timer to trigger interval-based poll
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(service.getVscodeStatus).toHaveBeenCalledTimes(2);
      jest.useRealTimers();
    });

    it('should not poll status when loaded editor is builtin', () => {
      jest.useFakeTimers();
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS * 5);
      expect(service.getVscodeStatus).not.toHaveBeenCalled();
      jest.useRealTimers();
    });
  });

  describe('editor preference — dirty tracking', () => {
    beforeEach(() => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      jest.clearAllMocks();
    });

    it('should set editorDirty=true when selecting a different editor', () => {
      component.onEditorSelectionChange('vscode');
      expect(component.editorDirty()).toBe(true);
      expect(component.selectedEditor()).toBe('vscode');
      expect(component.savedEditor()).toBe('builtin');
    });

    it('should set editorDirty=false when selecting the same editor as saved', () => {
      // First dirty it
      component.onEditorSelectionChange('vscode');
      expect(component.editorDirty()).toBe(true);
      // Now toggle back
      component.onEditorSelectionChange('builtin');
      expect(component.editorDirty()).toBe(false);
    });
  });

  describe('editor preference — save flow', () => {
    beforeEach(() => {
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      MockMatSnackBar.reset();
      jest.clearAllMocks();
    });

    it('should call workspaceService.setEditorMode on success', () => {
      const workspaceService = new MockWorkspaceService();
      component = new TestableSettingsComponent(service, snackBar, workspaceService);
      component.onEditorSelectionChange('vscode');
      service.setEditorPreference.mockReturnValue(of({ editor: 'vscode' }));

      component.saveEditor();

      expect(workspaceService.setEditorMode).toHaveBeenCalledWith('vscode');
    });

    it('should call setEditorPreference with the working selection', () => {
      service.setEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(service.setEditorPreference).toHaveBeenCalledWith('vscode');
    });


    it('should set applyingEditor=true during save', () => {
      let capturedApplyingDuringEmit: boolean | null = null;
      service.setEditorPreference.mockImplementation(() => ({
        subscribe: (observer: { next: (v: { editor: string }) => void }) => {
          capturedApplyingDuringEmit = component.applyingEditor();
          observer.next({ editor: 'vscode' });
        },
      }));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(capturedApplyingDuringEmit).toBe(true);
      expect(component.applyingEditor()).toBe(false);
    });

    it('should update savedEditor on success', () => {
      service.setEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(component.savedEditor()).toBe('vscode');
      expect(component.editorDirty()).toBe(false);
    });

    it('should persist saved editor to localStorage on success', () => {
      service.setEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(localStorageData[EDITOR_STORAGE_KEY]).toBe('vscode');
    });

    it('should show success snackbar on save', () => {
      service.setEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen).toEqual({
        message: 'Editor preference set to VS Code',
        action: 'Close',
        options: { duration: 3000, panelClass: 'success-snackbar' },
      });
    });

    it('should NOT update savedEditor on error', () => {
      service.setEditorPreference.mockReturnValue(throwError(() => new Error('Save failed')));
      component.onEditorSelectionChange('vscode');
      const previousSaved = component.savedEditor();
      component.saveEditor();
      expect(component.savedEditor()).toBe(previousSaved);
      expect(component.savedEditor()).toBe('builtin');
      expect(component.editorDirty()).toBe(true);
    });

    it('should set applyingEditor=false after error', () => {
      service.setEditorPreference.mockReturnValue(throwError(() => new Error('Save failed')));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show install hint snackbar on 503 with code-server binary not found', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'code-server binary not found', detail: 'shutil.which missed code-server in PATH' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code editor (code-server) is not installed. Install code-server and try again.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show backend explanation on 503 with VS Code server failed to start', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'VS Code server failed to start', detail: 'code-server exited with code 1' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe('code-server exited with code 1');
      expect(component.applyingEditor()).toBe(false);
    });

    // Regression: a code-server crash log surfaces as multi-line text (e.g.
    // "code-server exited (code=1)\n--- tail ---\nline1\nline2"). The CSS rule
    // in settings.component.scss depends on the snackbar still being tagged
    // `error-snackbar` AND the message preserving its newlines — if production
    // ever strips them, this test fails.
    it('should preserve newlines in the snackbar message and apply error-snackbar panel class', () => {
      const multilineDetail =
        'code-server exited (code=1)\n--- tail ---\nline1\nline2';
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'VS Code server failed to start', detail: multilineDetail } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(multilineDetail);
      expect(MockMatSnackBar.lastOpen?.options).toEqual({
        duration: 5000,
        panelClass: 'error-snackbar',
      });
    });

    it('should show generic failed-to-start hint when 503 detail omits explanation', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'VS Code server failed to start' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code server failed to start. Check server logs for details.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show generic failed-to-start hint when 503 detail.detail is an empty string', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'VS Code server failed to start', detail: '' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code server failed to start. Check server logs for details.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show generic failed-to-start hint when 503 detail.detail is whitespace only', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'VS Code server failed to start', detail: '   \t  ' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code server failed to start. Check server logs for details.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show restart-daemon hint on 503 with VS Code server manager not initialized', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'VS Code server manager not initialized' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code server manager not initialized. Try restarting the daemon.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should fall back to generic install hint on 503 with malformed detail', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({ status: 503, message: 'Service Unavailable' })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code editor is not installed. Install code-server and try again.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show restart-daemon hint on 503 with Project repository not initialized', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'Project repository not initialized' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code settings cannot be saved — project repository is not initialized. Restart the daemon.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should fall back to generic install hint on 503 with unexpected detail.error', () => {
      service.setEditorPreference.mockReturnValue(
        throwError(() => ({
          status: 503,
          error: { detail: { error: 'some unexpected string' } },
        })),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe(
        'VS Code editor is not installed. Install code-server and try again.',
      );
      expect(component.applyingEditor()).toBe(false);
    });

    it('should show generic error snackbar on non-503 error', () => {
      service.setEditorPreference.mockReturnValue(throwError(() => ({ status: 500 })));
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      expect(MockMatSnackBar.lastOpen?.message).toBe('Failed to save editor preference');
    });

    it('should start status polling after saving vscode preference', () => {
      jest.useFakeTimers();
      service.setEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      service.getVscodeStatus.mockReturnValue(
        of({ status: 'starting' }),
      );
      component.onEditorSelectionChange('vscode');
      component.saveEditor();
      // Immediate poll fires on save success
      expect(service.getVscodeStatus).toHaveBeenCalledTimes(1);
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(service.getVscodeStatus).toHaveBeenCalledTimes(2);
      jest.useRealTimers();
    });

    it('should stop status polling and clear status when switching to builtin', () => {
      jest.useFakeTimers();
      // Start in vscode state with active polling
      service.getVscodeStatus.mockReturnValue(
        of({ status: 'starting' }),
      );
      service.setEditorPreference.mockReturnValue(of({ editor: 'builtin' }));
      component.onEditorSelectionChange('builtin');
      component.saveEditor();
      // Polling was never started (builtin initially), so status should be null
      expect(component.vscodeStatus()).toBeNull();
      // No polling timer should be active
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS * 5);
      jest.useRealTimers();
    });
  });

  describe('editor preference — status polling', () => {
    beforeEach(() => {
      jest.useFakeTimers();
      service.getLanguagePreference.mockReturnValue(of({ language: 'English' }));
      service.getEditorPreference.mockReturnValue(of({ editor: 'vscode' }));
      component = new TestableSettingsComponent(service, snackBar);
      component.ngOnInit();
      jest.clearAllMocks();
    });

    afterEach(() => {
      jest.useRealTimers();
    });

    it('should populate vscodeStatus from a poll response', () => {
      service.getVscodeStatus.mockReturnValue(of({ status: 'starting' }));
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(component.vscodeStatus()).toEqual({ status: 'starting' });
      expect(component.vscodeStatusClass()).toBe('starting');
    });

    it('should continue polling while status is starting', () => {
      service.getVscodeStatus.mockReturnValue(of({ status: 'starting' }));
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      const callsBefore = service.getVscodeStatus.mock.calls.length;
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(service.getVscodeStatus.mock.calls.length).toBe(callsBefore + 1);
    });

    it('should continue polling while status is stopping', () => {
      service.getVscodeStatus.mockReturnValue(of({ status: 'stopping' }));
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      const callsBefore = service.getVscodeStatus.mock.calls.length;
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(service.getVscodeStatus.mock.calls.length).toBe(callsBefore + 1);
    });

    it.each([
      ['running', 'Running', 'running'],
      ['starting', 'Starting...', 'starting'],
      ['stopping', 'Stopping...', 'stopping'],
      ['stopped', 'Stopped', 'stopped'],
      ['crashed', 'Crashed', 'crashed'],
    ])('should label and classify status=%s', (status, label, statusClass) => {
      component.vscodeStatus.set({ status });
      expect(component.vscodeStatusLabel()).toBe(label);
      expect(component.vscodeStatusClass()).toBe(statusClass);
    });

    it('should return Not started when no status has been fetched', () => {
      component.vscodeStatus.set(null);
      expect(component.vscodeStatusLabel()).toBe('Not started');
      expect(component.vscodeStatusClass()).toBe('');
    });

    it('should mark terminal running status and stop polling', () => {
      service.getVscodeStatus.mockReturnValue(of({ status: 'running' }));
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(component.vscodeStatus()).toEqual({ status: 'running' });
      expect(component.vscodeStatusLabel()).toBe('Running');
      expect(component.vscodeStatusClass()).toBe('running');
      const callsBefore = service.getVscodeStatus.mock.calls.length;
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS * 5);
      expect(service.getVscodeStatus.mock.calls.length).toBe(callsBefore);
    });

    it('should stop polling for stopped and crashed statuses', () => {
      for (const status of ['stopped', 'crashed']) {
        component.ngOnDestroy();
        service.getVscodeStatus.mockReturnValue(of({ status }));
        component = new TestableSettingsComponent(service, snackBar);
        component.ngOnInit();
        const callsBefore = service.getVscodeStatus.mock.calls.length;
        jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS * 2);
        expect(service.getVscodeStatus.mock.calls.length).toBe(callsBefore);
      }
    });

    it('should fall back to stopped status on poll error', () => {
      service.getVscodeStatus.mockReturnValue(throwError(() => new Error('Status failed')));
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      expect(component.vscodeStatus()).toEqual({ status: 'stopped' });
    });

    it('should clear polling interval on ngOnDestroy', () => {
      service.getVscodeStatus.mockReturnValue(
        of({ status: 'starting' }),
      );
      // Confirm polling is active
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS);
      const callsBefore = service.getVscodeStatus.mock.calls.length;
      component.ngOnDestroy();
      // Advance timer — no new polls should fire because the interval was cleared
      jest.advanceTimersByTime(STATUS_POLL_INTERVAL_MS * 5);
      expect(service.getVscodeStatus.mock.calls.length).toBe(callsBefore);
    });
  });
});

// ═══════════════════════════════════════════════════════════════════
// Timezone preference (user-timezone-setting feature)
//
// Mirrors the language preference flow:
//   (a) picker renders zones with offsets; Auto option is the unset sentinel
//   (b) save flow — optimistic update + revert-on-failure
//   (c) Auto selection clears the preference (sends null)
//   (d) hint line is visible when unset
//   (e) fallback text input renders when Intl.supportedValuesOf is missing
//
// `Intl.supportedValuesOf` is monkey-patched per test for the picker scenarios;
// we restore the original implementation in afterEach so other specs aren't
// affected.
// ═══════════════════════════════════════════════════════════════════

const TZ_AUTO_VALUE = '__tz_auto__';
const TZ_STORAGE_KEY = 'settings-timezone-preference';

type SupportedValuesOfFn = (kind: string) => string[] | number[];

class TimezoneTestBedService {
  getLanguagePreference = jest.fn().mockReturnValue(of({ language: 'Auto' }));
  setLanguagePreference = jest.fn();
  getEditorPreference = jest.fn().mockReturnValue(of({ editor: 'builtin' }));
  setEditorPreference = jest.fn().mockReturnValue(of({ editor: 'builtin' }));
  getVscodeStatus = jest.fn().mockReturnValue(of({ status: 'starting' }));
  startVscodeServer = jest.fn();
  stopVscodeServer = jest.fn();
  getBlueprintPeakHours = jest
    .fn()
    .mockReturnValue(of({ start: 12, end: 20, tz_offset: 7 }));
  setBlueprintPeakHours = jest.fn();
  getTimezonePreference = jest
    .fn()
    .mockReturnValue(of({ timezone: null, utc_offset: null }));
  setTimezonePreference = jest
    .fn()
    .mockReturnValue(of({ timezone: null, utc_offset: null }));
  getTimezoneOptions = jest.fn().mockReturnValue(of({ timezones: [] }));
  // Read-only "Ari is managing Empyrea" flag — OFF by default.
  getAriManagingEmpyrea = jest.fn().mockReturnValue(of({ enabled: false }));
  // Daemon runtime settings (db-backed-settings P3) — safe defaults so
  // specs that don't care about the section still satisfy the
  // component's ngOnInit load.
  getDaemonSettings = jest
    .fn()
    .mockReturnValue(of({ settings: [daemonEntry()], restart_required: false }));
  putDaemonSetting = jest.fn();
  deleteDaemonSetting = jest.fn();
}

class TimezoneTestBedWorkspaceService {
  setEditorMode = jest.fn();
}

const TIMEZONE_ZONES = ['Asia/Bangkok', 'America/New_York', 'UTC'];

function patchIntlSupportedValuesOf(zones: readonly string[] | null): jest.Mock | null {
  const intlAny = Intl as unknown as { supportedValuesOf?: SupportedValuesOfFn };
  const original = intlAny.supportedValuesOf;
  if (zones === null) {
    delete intlAny.supportedValuesOf;
    return null;
  }
  const mock = jest.fn((kind: string) => {
    if (kind === 'timeZone') {
      return [...zones];
    }
    return original ? original(kind) : [];
  }) as unknown as jest.Mock;
  intlAny.supportedValuesOf = mock;
  return mock;
}

function restoreIntlSupportedValuesOf(mock: jest.Mock | null): void {
  const intlAny = Intl as unknown as { supportedValuesOf?: SupportedValuesOfFn };
  if (mock === null) {
    delete intlAny.supportedValuesOf;
    return;
  }
  intlAny.supportedValuesOf = mock as unknown as SupportedValuesOfFn;
}

/**
 * The CURRENT UTC offset of an IANA zone, rendered in the picker's label
 * form ("UTC-05:00", "UTC+07:00", "UTC+00:00").
 *
 * WHY THIS IS DERIVED AND NOT LITERAL: a zone's offset is DATE-DEPENDENT.
 * `America/New_York` is `UTC-04:00` under EDT (summer) and `UTC-05:00`
 * under EST (winter), so a hardcoded literal is a date bomb that only
 * passes between roughly March and November. Deriving the expectation from
 * the runtime keeps the assertion correct in ANY month, with no frozen
 * clock and no fake timers.
 *
 * WHY IT IS NOT THE COMPONENT'S OWN HELPER: the expectation is computed on
 * a SECOND, independent path (`Intl.DateTimeFormat` + `longOffset`) rather
 * than by importing `formatTimezoneOffset` from `utils/timezone-format`.
 * If the product rendered a wrong offset (or its normalizer drifted), the
 * assertion must be able to FAIL — sharing the implementation would make
 * the expectation agree with the product by construction.
 *
 * (Both the component and this helper read the wall clock, so the only
 * divergence window is the millisecond in which a DST switch happens.)
 */
function currentUtcOffsetLabel(zone: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    timeZoneName: 'longOffset',
  }).formatToParts(new Date());
  const raw = parts.find((p) => p.type === 'timeZoneName')?.value ?? '';
  if (raw === 'GMT' || raw === 'UTC' || raw === 'Z') return 'UTC+00:00';
  const match = raw.match(/^(?:GMT|UTC)([+-])(\d{1,2})(?::?(\d{0,2}))?$/);
  if (!match) {
    throw new Error(`unrecognised UTC offset "${raw}" for zone "${zone}"`);
  }
  const [, sign, hh, mm] = match;
  return `UTC${sign}${hh.padStart(2, '0')}:${(mm ?? '00').padStart(2, '0')}`;
}

describe('Timezone preference (user-timezone-setting)', () => {
  let service: TimezoneTestBedService;
  let workspaceService: TimezoneTestBedWorkspaceService;
  let fixture: ComponentFixture<SettingsComponent>;
  let component: SettingsComponent;
  let supportedMock: jest.Mock | null;

  const timezoneSection = (): HTMLElement | undefined => {
    const sections = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('section'),
    );
    return sections.find((s) =>
      s.querySelector('h2')?.textContent?.includes('Timezone'),
    );
  };

  beforeEach(async () => {
    service = new TimezoneTestBedService();
    workspaceService = new TimezoneTestBedWorkspaceService();
    // Each test seeds a deterministic IANA list; per-test override available.
    supportedMock = patchIntlSupportedValuesOf(TIMEZONE_ZONES);
    await TestBed.configureTestingModule({
      imports: [SettingsComponent],
      providers: [
        provideNoopAnimations(),
        { provide: SettingsService, useValue: service },
        { provide: WorkspaceService, useValue: workspaceService },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(SettingsComponent);
    component = fixture.componentInstance;
  });

  afterEach(() => {
    fixture.destroy();
    restoreIntlSupportedValuesOf(supportedMock);
  });

  // ── (a) picker renders zones with offsets ─────────────────────────
  it('renders the timezone section with the native picker when Intl.supportedValuesOf is available', () => {
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    const section = timezoneSection();
    expect(section).toBeDefined();

    const labels: string[] = component
      .timezoneOptions()
      .map((o) => o.label);
    // Auto / not set is the sentinel entry.
    expect(labels).toContain('Auto / not set');
    // Each zone is rendered with a UTC offset suffix. Node 22 produces
    // `GMT+7` / `GMT-4` / `GMT+0` for shortOffset which the component
    // normalizes to ±HH:MM. Verify the labels include both the IANA name
    // and a non-empty offset.
    expect(labels).toContain('Asia/Bangkok (UTC+07:00)');
    expect(labels).toContain(
      `America/New_York (${currentUtcOffsetLabel('America/New_York')})`,
    );
    expect(labels).toContain('UTC (UTC+00:00)');

    // The Auto sentinel is the first option in the list.
    expect(component.timezoneOptions()[0].value).toBe(TZ_AUTO_VALUE);
  });

  it('falls back to a plain text input when Intl.supportedValuesOf is missing', () => {
    // Override per-test — the beforeEach seeded it.
    restoreIntlSupportedValuesOf(supportedMock);
    supportedMock = patchIntlSupportedValuesOf(null);
    // API list is the default empty mock — both sources gone.
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    // No IANA zones from either source — only the Auto sentinel is
    // present in the computed (the picker hides via
    // isTzNativeSupported() so the Auto sentinel is moot; the
    // text-input row renders instead).
    const values = component.timezoneOptions().map((o) => o.value);
    expect(values).toEqual([TZ_AUTO_VALUE]);
    expect(component.isTzNativeSupported()).toBe(false);

    const section = timezoneSection();
    expect(section).toBeDefined();
    // The fallback row is the only input affordance in the template.
    expect(section!.querySelector('.custom-tz-row')).not.toBeNull();
    // No <app-searchable-select> rendered for the timezone section.
    expect(
      section!.querySelector('app-searchable-select'),
    ).toBeNull();
  });

  // ── (b) save flow — optimistic + revert-on-failure ───────────────
  it('saveTimezone persists the chosen zone and updates the selected signal optimistically', () => {
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    service.setTimezonePreference.mockReturnValue(
      of({ timezone: 'Asia/Bangkok', utc_offset: '+07:00' }),
    );
    fixture.detectChanges();

    expect(component.selectedTimezone()).toBe(TZ_AUTO_VALUE);

    component.onTimezoneChange('Asia/Bangkok');
    // Optimistic: signal flips immediately, even before the response lands.
    expect(component.selectedTimezone()).toBe('Asia/Bangkok');

    expect(service.setTimezonePreference).toHaveBeenCalledTimes(1);
    expect(service.setTimezonePreference).toHaveBeenCalledWith('Asia/Bangkok');

    // After the response, the signal still reflects the chosen zone.
    expect(component.selectedTimezone()).toBe('Asia/Bangkok');
    expect(component.savingTimezone()).toBe(false);
    // localStorage cache is written with the raw IANA name.
    expect(localStorageData[TZ_STORAGE_KEY]).toBe('Asia/Bangkok');
  });

  it('saveTimezone reverts the selected signal when the server rejects the value', () => {
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    // Use a Subject so the optimistic state is observable BEFORE the
    // error fires. A synchronous `throwError` collapses both set + revert
    // into a single tick, defeating the assertion.
    const subject = new Subject<{ timezone: string | null; utc_offset: string | null }>();
    service.setTimezonePreference.mockReturnValue(subject.asObservable());
    fixture.detectChanges();

    component.onTimezoneChange('Asia/Bangkok');
    // Optimistic state landed — selectedTimezone flipped before the API
    // response, while the saving flag is still true.
    expect(component.selectedTimezone()).toBe('Asia/Bangkok');
    expect(component.savingTimezone()).toBe(true);

    // Fire the error after the optimistic state is captured.
    subject.error({ status: 422 });

    // The error path reverts the signal back to the previous selection.
    expect(component.selectedTimezone()).toBe(TZ_AUTO_VALUE);
    expect(component.savingTimezone()).toBe(false);
    // localStorage is NOT updated with a failed-save value.
    expect(localStorageData[TZ_STORAGE_KEY]).toBeUndefined();
  });

  // ── (c) Auto option clears (sends null) ───────────────────────────
  it('selecting the Auto option clears the preference (sends null to the API)', () => {
    // Seed the picker with a stored zone so the Auto selection is a
    // genuine transition rather than a no-op.
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: 'Asia/Bangkok', utc_offset: '+07:00' }),
    );
    service.setTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();
    expect(component.selectedTimezone()).toBe('Asia/Bangkok');

    component.onTimezoneChange(TZ_AUTO_VALUE);

    expect(service.setTimezonePreference).toHaveBeenCalledTimes(1);
    expect(service.setTimezonePreference).toHaveBeenCalledWith(null);
    // After the response, the signal flips back to the Auto sentinel.
    expect(component.selectedTimezone()).toBe(TZ_AUTO_VALUE);
    expect(component.isTimezoneUnset()).toBe(true);
    // localStorage is cleared on Auto.
    expect(localStorageData[TZ_STORAGE_KEY]).toBeUndefined();
  });

  // ── (d) hint line is visible when unset ───────────────────────────
  it('shows the unset hint line when the preference is null/Auto', () => {
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    const section = timezoneSection();
    expect(section).toBeDefined();
    const hint = section!.querySelector('.setting-hint');
    expect(hint).not.toBeNull();
    expect(hint!.textContent).toContain('Without a timezone set');
  });

  it('hides the unset hint line when a zone is saved', () => {
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: 'Asia/Bangkok', utc_offset: '+07:00' }),
    );
    fixture.detectChanges();

    const hint = timezoneSection()!.querySelector('.setting-hint');
    expect(hint).toBeNull();
  });

  // ── (e) initialization loads the cached/stored value ─────────────
  it('loads a stored timezone from the API on init and updates the selected signal', () => {
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: 'Asia/Bangkok', utc_offset: '+07:00' }),
    );
    fixture.detectChanges();

    expect(service.getTimezonePreference).toHaveBeenCalledTimes(1);
    expect(component.selectedTimezone()).toBe('Asia/Bangkok');
    expect(component.isTimezoneUnset()).toBe(false);
    expect(localStorageData[TZ_STORAGE_KEY]).toBe('Asia/Bangkok');
  });

  it('falls back to the Auto sentinel when the API errors and no cached value exists', () => {
    service.getTimezonePreference.mockReturnValue(
      throwError(() => new Error('boom')),
    );
    fixture.detectChanges();

    expect(component.selectedTimezone()).toBe(TZ_AUTO_VALUE);
    expect(component.isTimezoneUnset()).toBe(true);
  });

  it('preserves the localStorage-cached zone when the API errors', () => {
    localStorageData[TZ_STORAGE_KEY] = 'Asia/Bangkok';
    service.getTimezonePreference.mockReturnValue(
      throwError(() => new Error('boom')),
    );
    fixture.detectChanges();

    expect(component.selectedTimezone()).toBe('Asia/Bangkok');
  });

  // ── (f) fallback text input save + clear ─────────────────────────
  it('fallback saveCustomTimezone sends the typed IANA name to the API', () => {
    restoreIntlSupportedValuesOf(supportedMock);
    supportedMock = patchIntlSupportedValuesOf(null);
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    service.setTimezonePreference.mockReturnValue(
      of({ timezone: 'Asia/Bangkok', utc_offset: '+07:00' }),
    );
    fixture.detectChanges();

    component.onCustomTimezoneChange({
      target: { value: 'Asia/Bangkok' },
    } as unknown as Event);
    component.saveCustomTimezone();

    expect(service.setTimezonePreference).toHaveBeenCalledWith('Asia/Bangkok');
  });

  it('fallback saveCustomTimezone ignores empty / whitespace-only input', () => {
    restoreIntlSupportedValuesOf(supportedMock);
    supportedMock = patchIntlSupportedValuesOf(null);
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    component.onCustomTimezoneChange({
      target: { value: '   ' },
    } as unknown as Event);
    component.saveCustomTimezone();

    expect(service.setTimezonePreference).not.toHaveBeenCalled();
  });

  // ── (g) server-sourced IANA list (preferred source) ───────────────
  // The picker's authoritative source is the backend's GET /api/settings/timezones
  // (derived from zoneinfo.available_timezones()). These tests cover the new path:
  // the API list is preferred over Intl, and the canonical Asia/Ho_Chi_Minh zone
  // (missing from older Intl.supportedValuesOf) reaches the picker.
  it('uses the API list when the GET /api/settings/timezones response is non-empty', () => {
    // Seed a list that Intl does NOT include — simulates the drift
    // (Asia/Ho_Chi_Minh missing on older ICU) the spec fixes.
    service.getTimezoneOptions.mockReturnValue(
      of({
        timezones: [
          'Asia/Ho_Chi_Minh',
          'Asia/Bangkok',
          'America/New_York',
          'UTC',
        ],
      }),
    );
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    const labels: string[] = component
      .timezoneOptions()
      .map((o) => o.label);
    // The API list drives the picker — every zone from the API is
    // rendered with the standard "<zone> (UTC±HH:MM)" label.
    expect(labels).toContain('Asia/Ho_Chi_Minh (UTC+07:00)');
    expect(labels).toContain('Asia/Bangkok (UTC+07:00)');
    expect(labels).toContain(
      `America/New_York (${currentUtcOffsetLabel('America/New_York')})`,
    );
    expect(labels).toContain('UTC (UTC+00:00)');
    // Picker is shown (the API list was non-empty).
    expect(component.isTzNativeSupported()).toBe(true);
  });

  it('falls back to Intl.supportedValuesOf when the GET /api/settings/timezones response is empty', () => {
    // API returned an empty list — degrade gracefully to Intl.
    service.getTimezoneOptions.mockReturnValue(of({ timezones: [] }));
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    const labels: string[] = component
      .timezoneOptions()
      .map((o) => o.label);
    // Intl list is still rendered when the API list is empty.
    expect(labels).toContain('Asia/Bangkok (UTC+07:00)');
    expect(component.isTzNativeSupported()).toBe(true);
  });

  it('falls back to Intl.supportedValuesOf when the GET /api/settings/timezones call errors', () => {
    service.getTimezoneOptions.mockReturnValue(
      throwError(() => new Error('boom')),
    );
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    const labels: string[] = component
      .timezoneOptions()
      .map((o) => o.label);
    // Intl list takes over — picker is still shown, no text-input row.
    expect(labels).toContain('Asia/Bangkok (UTC+07:00)');
    expect(component.isTzNativeSupported()).toBe(true);
  });

  it('surfaces the text-input row only when both API and Intl are unavailable', () => {
    // Both sources gone: API errors, Intl returns null.
    service.getTimezoneOptions.mockReturnValue(
      throwError(() => new Error('boom')),
    );
    restoreIntlSupportedValuesOf(supportedMock);
    supportedMock = patchIntlSupportedValuesOf(null);
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    // Only the Auto sentinel — the picker hides, the text-input row renders.
    expect(component.timezoneOptions().map((o) => o.value)).toEqual([
      TZ_AUTO_VALUE,
    ]);
    expect(component.isTzNativeSupported()).toBe(false);
    const section = timezoneSection();
    expect(section!.querySelector('.custom-tz-row')).not.toBeNull();
    expect(section!.querySelector('app-searchable-select')).toBeNull();
  });

  // Regression pin for 745afb13: an Intl probe that IS callable but
  // returns [] must be treated the same as "Intl missing" — the picker
  // would otherwise render a zone-less dropdown with the text-input row
  // hidden (a dead end with no way to enter a custom zone).
  it('shows the plain text input when the API errors and Intl returns an empty list', () => {
    // API errors (leaves apiTimezones = null); Intl IS callable but
    // yields [] — this is the new failure mode the 745afb13 fix targets.
    service.getTimezoneOptions.mockReturnValue(
      throwError(() => new Error('boom')),
    );
    restoreIntlSupportedValuesOf(supportedMock);
    supportedMock = patchIntlSupportedValuesOf([]);
    service.getTimezonePreference.mockReturnValue(
      of({ timezone: null, utc_offset: null }),
    );
    fixture.detectChanges();

    // Same observable result as the both-unavailable case: only the
    // Auto sentinel, picker hides, text-input row renders.
    expect(component.timezoneOptions().map((o) => o.value)).toEqual([
      TZ_AUTO_VALUE,
    ]);
    expect(component.isTzNativeSupported()).toBe(false);
    const section = timezoneSection();
    expect(section).toBeDefined();
    expect(section!.querySelector('.custom-tz-row')).not.toBeNull();
    expect(section!.querySelector('app-searchable-select')).toBeNull();
  });
});

// ===========================================================================
// Settings-clean regression (snapshot-uiux v1 — fe-plan §8.2)
//
// The Agent Snapshots toggle and the Snapshot Usage Metrics block have been
// relocated to the new /snapshots page. The settings page must no longer
// render either section. This test guards the deletion in settings.component.html
// and the deleted members in settings.component.ts from accidental re-merge.
// ===========================================================================

describe('Settings page does not render relocated snapshot blocks', () => {
  let fixture: ComponentFixture<SettingsComponent>;

  beforeEach(async () => {
    const settingsServiceMock = {
      getLanguagePreference: jest.fn().mockReturnValue(of({ language: 'Auto' })),
      setLanguagePreference: jest.fn().mockReturnValue(of({ language: 'Auto' })),
      getTimezonePreference: jest
        .fn()
        .mockReturnValue(of({ timezone: null, utc_offset: null })),
      setTimezonePreference: jest
        .fn()
        .mockReturnValue(of({ timezone: null, utc_offset: null })),
      getTimezoneOptions: jest.fn().mockReturnValue(of({ timezones: [] })),
      // Read-only "Ari is managing Empyrea" flag — OFF by default.
      getAriManagingEmpyrea: jest.fn().mockReturnValue(of({ enabled: false })),
      getEditorPreference: jest.fn().mockReturnValue(of({ editor: 'builtin' })),
      setEditorPreference: jest.fn().mockReturnValue(of({ editor: 'builtin' })),
      getVscodeStatus: jest.fn().mockReturnValue(of({ status: 'starting' })),
      startVscodeServer: jest.fn().mockReturnValue(of({})),
      stopVscodeServer: jest.fn().mockReturnValue(of({})),
      getBlueprintPeakHours: jest
        .fn()
        .mockReturnValue(of({ start: 12, end: 20, tz_offset: 7 })),
      setBlueprintPeakHours: jest
        .fn()
        .mockReturnValue(of({ start: 12, end: 20, tz_offset: 7 })),
      // Daemon runtime settings (db-backed-settings P3) — safe default
      // so the section loads without interfering with these assertions.
      getDaemonSettings: jest
        .fn()
        .mockReturnValue(of({ settings: [daemonEntry()], restart_required: false })),
      putDaemonSetting: jest.fn(),
      deleteDaemonSetting: jest.fn(),
    };
    const workspaceServiceMock = { setEditorMode: jest.fn() };

    await TestBed.configureTestingModule({
      imports: [SettingsComponent],
      providers: [
        provideNoopAnimations(),
        { provide: SettingsService, useValue: settingsServiceMock },
        { provide: WorkspaceService, useValue: workspaceServiceMock },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(SettingsComponent);
    fixture.detectChanges();
  });

  afterEach(() => fixture.destroy());

  it('does not render the Agent Snapshots section (R15 relocated to /snapshots)', () => {
    const compiled = fixture.nativeElement as HTMLElement;
    const headings = Array.from(compiled.querySelectorAll('h2')).map((h) =>
      h.textContent?.trim() ?? '',
    );
    expect(headings).not.toContain('Agent Snapshots');
  });

  it('does not render the Snapshot Usage Metrics section (R16 relocated to /snapshots)', () => {
    const compiled = fixture.nativeElement as HTMLElement;
    const headings = Array.from(compiled.querySelectorAll('h2')).map((h) =>
      h.textContent?.trim() ?? '',
    );
    expect(headings).not.toContain('Snapshot Usage Metrics');
  });
});

// ═══════════════════════════════════════════════════════════════════
// Daemon settings section (db-backed-settings P3)
//
// The fifth settings section, data-driven over the P2-frozen
// GET /api/settings/daemon payload. Binding acceptance under test:
//   (a) renders from the mocked payload (registry-driven, no new
//       markup per future key)
//   (b) validation — 0 / empty / non-integer drafts disable Save
//   (c) "Requires restart" badge present when requires_restart:true
//   (d) tier chip reflects source exactly (one case per tier)
//   (e) DIVERGENCE — value (boot-applied running truth) and source
//       (live tier) render as SEPARATE visible fields after a
//       server-side DELETE; never collapsed into one number
//   (f) save → putDaemonSetting; reset → deleteDaemonSetting; both
//       re-fetch the effective state
//   (g) regression guard — the four existing sections still render
// ═══════════════════════════════════════════════════════════════════

const DAEMON_KEY = 'limits.llm_concurrency';

function daemonEntry(overrides: Partial<DaemonSettingEntry> = {}): DaemonSettingEntry {
  return {
    key: DAEMON_KEY,
    value: 4,
    source: 'default',
    default: 4,
    requires_restart: true,
    sensitive: false,
    description: 'Maximum concurrent LLM-bound agent graphs.',
    ...overrides,
  };
}

class DaemonTestBedService {
  getLanguagePreference = jest.fn().mockReturnValue(of({ language: 'Auto' }));
  setLanguagePreference = jest.fn();
  getEditorPreference = jest.fn().mockReturnValue(of({ editor: 'builtin' }));
  setEditorPreference = jest.fn().mockReturnValue(of({ editor: 'builtin' }));
  getVscodeStatus = jest.fn().mockReturnValue(of({ status: 'starting' }));
  startVscodeServer = jest.fn();
  stopVscodeServer = jest.fn();
  getBlueprintPeakHours = jest
    .fn()
    .mockReturnValue(of({ start: 12, end: 20, tz_offset: 7 }));
  setBlueprintPeakHours = jest.fn();
  getTimezonePreference = jest
    .fn()
    .mockReturnValue(of({ timezone: null, utc_offset: null }));
  setTimezonePreference = jest
    .fn()
    .mockReturnValue(of({ timezone: null, utc_offset: null }));
  getTimezoneOptions = jest.fn().mockReturnValue(of({ timezones: [] }));
  // Read-only "Ari is managing Empyrea" flag — OFF by default.
  getAriManagingEmpyrea = jest.fn().mockReturnValue(of({ enabled: false }));
  getDaemonSettings = jest.fn();
  putDaemonSetting = jest.fn();
  deleteDaemonSetting = jest.fn();
}

describe('Daemon settings section (db-backed-settings P3)', () => {
  let service: DaemonTestBedService;
  let fixture: ComponentFixture<SettingsComponent>;
  let component: SettingsComponent;

  const section = (): HTMLElement | undefined => {
    const sections = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('section'),
    );
    return sections.find((s) =>
      s.querySelector('h2')?.textContent?.includes('Daemon'),
    );
  };

  const keyRow = (): HTMLElement | null =>
    section()?.querySelector(`.daemon-key-row[data-key="${DAEMON_KEY}"]`) ?? null;

  const saveButton = (): HTMLButtonElement =>
    keyRow()!.querySelector<HTMLButtonElement>('.daemon-save-btn')!;

  const resetButton = (): HTMLButtonElement =>
    keyRow()!.querySelector<HTMLButtonElement>('.daemon-reset-btn')!;

  const valueInput = (): HTMLInputElement =>
    keyRow()!.querySelector<HTMLInputElement>('.daemon-input input')!;

  const typeDraft = (raw: string): void => {
    const input = valueInput();
    input.value = raw;
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
  };

  const mockGet = (entry: DaemonSettingEntry): void => {
    service.getDaemonSettings.mockReturnValue(
      of({ settings: [entry], restart_required: false }),
    );
  };

  beforeEach(async () => {
    service = new DaemonTestBedService();
    await TestBed.configureTestingModule({
      imports: [SettingsComponent],
      providers: [
        provideNoopAnimations(),
        { provide: SettingsService, useValue: service },
        { provide: WorkspaceService, useValue: { setEditorMode: jest.fn() } },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(SettingsComponent);
    component = fixture.componentInstance;
  });

  afterEach(() => fixture.destroy());

  // ── (a) renders from the mocked GET payload ──────────────────────
  it('renders the Daemon section from the mocked getDaemonSettings payload', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();

    expect(component.daemonSettings().length).toBe(1);
    const row = keyRow();
    expect(row).not.toBeNull();
    expect(row!.querySelector('.daemon-key')!.textContent).toContain(DAEMON_KEY);
    expect(row!.querySelector('.daemon-effective-value')!.textContent!.trim()).toBe('4');
    expect(row!.textContent).toContain('Maximum concurrent LLM-bound agent graphs.');
  });

  // ── (b) validation — invalid drafts disable Save ─────────────────
  it('disables Save when the draft is 0 (below the minimum of 1)', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();
    typeDraft('0');
    expect(saveButton().disabled).toBe(true);
  });

  it('disables Save when the draft is empty', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();
    typeDraft('');
    expect(saveButton().disabled).toBe(true);
  });

  it('disables Save when the draft is a non-integer', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();
    typeDraft('3.5');
    expect(saveButton().disabled).toBe(true);
  });

  it('enables Save for a valid dirty integer draft', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();
    typeDraft('8');
    expect(saveButton().disabled).toBe(false);
  });

  // ── (c) restart badge — present exactly when requires_restart ────
  it('shows the Requires restart badge when requires_restart is true', () => {
    mockGet(daemonEntry({ requires_restart: true }));
    fixture.detectChanges();
    const badge = keyRow()!.querySelector('.restart-badge');
    expect(badge).not.toBeNull();
    expect(badge!.textContent).toContain('Requires restart');
  });

  it('omits the restart badge when requires_restart is false', () => {
    mockGet(daemonEntry({ requires_restart: false }));
    fixture.detectChanges();
    expect(keyRow()!.querySelector('.restart-badge')).toBeNull();
  });

  // ── (d) tier chip — one case per source tier ─────────────────────
  it.each(['db', 'env', 'yaml', 'default'] as const)(
    'renders the tier chip reflecting source=%s exactly',
    (src) => {
      mockGet(daemonEntry({ source: src }));
      fixture.detectChanges();
      const chip = keyRow()!.querySelector('.tier-chip')!;
      expect(chip.textContent!.trim()).toBe(src.toUpperCase());
      expect(chip.classList.contains(`tier-${src}`)).toBe(true);
    },
  );

  // ── (e) DIVERGENCE — value and source render distinctly ──────────
  it('renders boot-applied value AND the new source tier distinctly after a reset (divergence)', () => {
    // Post-DELETE payload: the override row is gone (source fell back
    // to env = 4), but the daemon still RUNS the boot-applied value 8.
    mockGet(daemonEntry({ value: 8, source: 'env', env_value: 4, default: 4 }));
    fixture.detectChanges();

    const row = keyRow()!;
    const valueEl = row.querySelector('.daemon-effective-value')!;
    const chipEl = row.querySelector('.tier-chip')!;

    // BOTH rendered, as separate elements — never one collapsed number.
    expect(valueEl).not.toBeNull();
    expect(chipEl).not.toBeNull();
    expect(valueEl.textContent!.trim()).toBe('8');
    expect(chipEl.textContent!.trim()).toBe('ENV');
    expect(valueEl.textContent!.trim()).not.toBe(chipEl.textContent!.trim());

    // The divergence hint surfaces the pending tier value.
    expect(row.querySelector('.daemon-divergence')!.textContent).toContain('4');
    // Lower-tier read-only detail is present too.
    expect(row.querySelector('.daemon-tier-details')!.textContent).toContain('ENV: 4');
  });

  // ── (f) save → PUT, reset → DELETE, both re-fetch ────────────────
  it('save calls putDaemonSetting with the draft value and re-fetches effective state', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();
    expect(service.getDaemonSettings).toHaveBeenCalledTimes(1);

    service.putDaemonSetting.mockReturnValue(
      of(daemonEntry({ source: 'db', db_override: 8 })),
    );
    typeDraft('8');
    saveButton().click();
    fixture.detectChanges();

    expect(service.putDaemonSetting).toHaveBeenCalledWith(DAEMON_KEY, 8);
    expect(service.getDaemonSettings).toHaveBeenCalledTimes(2);
    // Restart-semantics wording — never a live-apply pretense.
    expect(keyRow()!.querySelector('.daemon-action-note')!.textContent).toContain(
      'Saved — takes effect after daemon restart',
    );
    // Badge persists after save (still requires a restart).
    expect(keyRow()!.querySelector('.restart-badge')).not.toBeNull();
  });

  it('reset calls deleteDaemonSetting and re-fetches effective state', () => {
    mockGet(daemonEntry({ source: 'db', db_override: 8 }));
    fixture.detectChanges();
    expect(service.getDaemonSettings).toHaveBeenCalledTimes(1);

    service.deleteDaemonSetting.mockReturnValue(
      of(daemonEntry({ value: 8, source: 'env', env_value: 4 })),
    );
    resetButton().click();
    fixture.detectChanges();

    expect(service.deleteDaemonSetting).toHaveBeenCalledWith(DAEMON_KEY);
    expect(service.getDaemonSettings).toHaveBeenCalledTimes(2);
    expect(keyRow()!.querySelector('.daemon-action-note')!.textContent).toContain(
      'Override cleared — file/env/default applies after restart',
    );
  });

  // ── (g) regression guard — existing sections still render ────────
  it('still renders the four existing sections alongside the Daemon section', () => {
    mockGet(daemonEntry());
    fixture.detectChanges();
    const headings = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('h2'),
    ).map((h) => h.textContent?.trim() ?? '');
    expect(headings).toContain('Language Preference');
    expect(headings).toContain('Timezone');
    expect(headings).toContain('Editor');
    expect(headings).toContain('Blueprint Peak Hours');
    expect(headings).toContain('Daemon');
  });
});

// ═══════════════════════════════════════════════════════════════════
// Daemon settings service contract (db-backed-settings P3)
//
// Contract-shape assertions against the P2-FROZEN API: the service
// hits /api/settings/daemon[/{key}] and mirrors the frozen schema
// (bare DaemonSettingEntry write responses — never wrapped).
// Same HttpTestingController idiom as settings.service.spec.ts.
// ═══════════════════════════════════════════════════════════════════

describe('Daemon settings service contract (db-backed-settings P3)', () => {
  let service: SettingsService;
  let httpTesting: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(SettingsService);
    httpTesting = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpTesting.verify();
  });

  it('GET /api/settings/daemon returns the frozen DaemonSettingsResponse shape', (done) => {
    const payload: DaemonSettingsResponse = {
      settings: [daemonEntry()],
      restart_required: false,
    };

    service.getDaemonSettings().subscribe({
      next: (resp) => {
        expect(resp).toEqual(payload);
        expect(Array.isArray(resp.settings)).toBe(true);
        expect(resp.settings[0].key).toBe(DAEMON_KEY);
        expect(resp.settings[0].source).toBe('default');
        expect(resp.restart_required).toBe(false);
        done();
      },
      error: done.fail,
    });

    const req = httpTesting.expectOne('/api/settings/daemon');
    expect(req.request.method).toBe('GET');
    req.flush(payload);
  });

  it('PUT /api/settings/daemon/{key} sends {value} and returns the BARE refreshed entry', (done) => {
    const refreshed = daemonEntry({ source: 'db', db_override: 8 });

    service.putDaemonSetting(DAEMON_KEY, 8).subscribe({
      next: (resp) => {
        // Bare entry — frozen write shape: no DaemonSettingsResponse
        // wrapper, no top-level restart_required on writes.
        expect(resp).toEqual(refreshed);
        expect('settings' in resp).toBe(false);
        expect('restart_required' in resp).toBe(false);
        expect(resp.source).toBe('db');
        expect(resp.db_override).toBe(8);
        done();
      },
      error: done.fail,
    });

    const req = httpTesting.expectOne(`/api/settings/daemon/${DAEMON_KEY}`);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual({ value: 8 });
    req.flush(refreshed);
  });

  it('DELETE /api/settings/daemon/{key} returns the BARE refreshed entry', (done) => {
    const refreshed = daemonEntry({ value: 8, source: 'env', env_value: 4 });

    service.deleteDaemonSetting(DAEMON_KEY).subscribe({
      next: (resp) => {
        expect(resp).toEqual(refreshed);
        expect('settings' in resp).toBe(false);
        expect(resp.source).toBe('env');
        expect(resp.db_override).toBeUndefined();
        done();
      },
      error: done.fail,
    });

    const req = httpTesting.expectOne(`/api/settings/daemon/${DAEMON_KEY}`);
    expect(req.request.method).toBe('DELETE');
    expect(req.request.body).toBeNull();
    req.flush(refreshed);
  });
});

// ═══════════════════════════════════════════════════════════════════
// "Ari is managing Empyrea" row (read-only server truth)
//
// Binding acceptance under test:
//   (a) flag OFF ⇒ the row is ABSENT from the DOM — not rendered, not
//       greyed out, not disabled, no placeholder — while the service
//       WAS still consulted (server truth per load)
//   (b) flag ON ⇒ the row is PRESENT with the exact display text and
//       carries NO edit control at all (no input/button/textarea/
//       select/mat-slide-toggle/mat-checkbox descendant)
//   (c) SERVER TRUTH PER LOAD — a first load with the server ON shows
//       the row; a FRESH component instance with the server OFF shows
//       NO row ⇒ no stale client cache can keep "on" alive
//
// The row is informational only: the FE never writes the flag, and the
// read failure path is silent (absence is the safe default).
// ═══════════════════════════════════════════════════════════════════

const ARI_EMPYREA_LABEL = 'Ari is managing Empyrea';

class EmpyreaTestBedService {
  getLanguagePreference = jest.fn().mockReturnValue(of({ language: 'Auto' }));
  setLanguagePreference = jest.fn();
  getEditorPreference = jest.fn().mockReturnValue(of({ editor: 'builtin' }));
  setEditorPreference = jest.fn().mockReturnValue(of({ editor: 'builtin' }));
  getVscodeStatus = jest.fn().mockReturnValue(of({ status: 'starting' }));
  startVscodeServer = jest.fn();
  stopVscodeServer = jest.fn();
  getBlueprintPeakHours = jest
    .fn()
    .mockReturnValue(of({ start: 12, end: 20, tz_offset: 7 }));
  setBlueprintPeakHours = jest.fn();
  getTimezonePreference = jest
    .fn()
    .mockReturnValue(of({ timezone: null, utc_offset: null }));
  setTimezonePreference = jest
    .fn()
    .mockReturnValue(of({ timezone: null, utc_offset: null }));
  getTimezoneOptions = jest.fn().mockReturnValue(of({ timezones: [] }));
  getDaemonSettings = jest
    .fn()
    .mockReturnValue(of({ settings: [], restart_required: false }));
  putDaemonSetting = jest.fn();
  deleteDaemonSetting = jest.fn();
  // The flag under test — OFF by default so an unconfigured spec sees
  // the row ABSENT.
  getAriManagingEmpyrea = jest.fn().mockReturnValue(of({ enabled: false }));
}

describe('"Ari is managing Empyrea" row (read-only server truth)', () => {
  let service: EmpyreaTestBedService;
  let fixture: ComponentFixture<SettingsComponent>;
  let component: SettingsComponent;

  const compiled = (): HTMLElement => fixture.nativeElement as HTMLElement;

  const row = (): HTMLElement | null =>
    compiled().querySelector('[data-testid="ari-managing-empyrea-row"]');

  beforeEach(async () => {
    service = new EmpyreaTestBedService();
    await TestBed.configureTestingModule({
      imports: [SettingsComponent],
      providers: [
        provideNoopAnimations(),
        { provide: SettingsService, useValue: service },
        { provide: WorkspaceService, useValue: { setEditorMode: jest.fn() } },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(SettingsComponent);
    component = fixture.componentInstance;
  });

  afterEach(() => fixture.destroy());

  // ── (a) flag OFF ⇒ the row is ABSENT ─────────────────────────────
  it('renders NO row (not even a placeholder) when the server says the flag is off', () => {
    service.getAriManagingEmpyrea.mockReturnValue(of({ enabled: false }));
    fixture.detectChanges();

    // The server WAS consulted on this page load.
    expect(service.getAriManagingEmpyrea).toHaveBeenCalledTimes(1);

    // Nothing of the row is in the DOM: no testid element, no label
    // text, no "Empyrea" heading.
    expect(row()).toBeNull();
    expect(compiled().textContent).not.toContain(ARI_EMPYREA_LABEL);
    const headings = Array.from(compiled().querySelectorAll('h2')).map((h) =>
      h.textContent?.trim() ?? '',
    );
    expect(headings).not.toContain('Empyrea');
  });

  it('keeps the row absent when the read fails (fail closed, no snackbar)', () => {
    service.getAriManagingEmpyrea.mockReturnValue(
      throwError(() => new Error('boom')),
    );
    const snackBar = TestBed.inject(MatSnackBar);
    fixture.detectChanges();

    expect(row()).toBeNull();
    expect(compiled().textContent).not.toContain(ARI_EMPYREA_LABEL);
    // A missing optional read surface must not nag the user.
    expect(snackBar.open).not.toHaveBeenCalled();
  });

  // ── (b) flag ON ⇒ row PRESENT and read-only ──────────────────────
  it('renders the row with the exact text when the server says the flag is on', () => {
    service.getAriManagingEmpyrea.mockReturnValue(of({ enabled: true }));
    fixture.detectChanges();

    expect(service.getAriManagingEmpyrea).toHaveBeenCalledTimes(1);
    expect(component.ariManagingEmpyreaEnabled()).toBe(true);

    const rowEl = row();
    expect(rowEl).not.toBeNull();
    expect(rowEl!.textContent).toContain(ARI_EMPYREA_LABEL);
    // The label element carries the exact display string.
    expect(rowEl!.querySelector('.ari-managing-empyrea-label')!.textContent).toBe(
      ARI_EMPYREA_LABEL,
    );
  });

  it('renders the row with NO edit control of any kind (read-only)', () => {
    service.getAriManagingEmpyrea.mockReturnValue(of({ enabled: true }));
    fixture.detectChanges();

    const rowEl = row()!;
    expect(rowEl).not.toBeNull();
    // The edit control is ABSENT — not merely inert/disabled.
    expect(
      rowEl.querySelector(
        'input, button, textarea, select, mat-slide-toggle, mat-checkbox',
      ),
    ).toBeNull();
    expect(rowEl.querySelector('mat-form-field')).toBeNull();
    // Text + value only.
    expect(rowEl.querySelector('.ari-managing-empyrea-value')!.textContent!.trim()).toBe(
      'Enabled',
    );
  });

  // ── (c) server truth per load — no stale client cache ────────────
  it('re-reads the server on every load: a fresh instance with the flag OFF shows NO row', () => {
    // First load: the server says ON → the row renders.
    service.getAriManagingEmpyrea.mockReturnValue(of({ enabled: true }));
    fixture.detectChanges();
    expect(row()).not.toBeNull();
    expect(compiled().textContent).toContain(ARI_EMPYREA_LABEL);

    // The flag goes off server-side.
    service.getAriManagingEmpyrea.mockReturnValue(of({ enabled: false }));

    // A FRESH component instance (fresh page load) must read the
    // server again — the previous "on" must not survive anywhere.
    fixture.destroy();
    fixture = TestBed.createComponent(SettingsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();

    expect(service.getAriManagingEmpyrea).toHaveBeenCalledTimes(2);
    expect(component.ariManagingEmpyreaEnabled()).toBe(false);
    expect(row()).toBeNull();
    expect(compiled().textContent).not.toContain(ARI_EMPYREA_LABEL);
  });

  it('never persists the flag client-side (no localStorage / sessionStorage cache)', () => {
    service.getAriManagingEmpyrea.mockReturnValue(of({ enabled: true }));
    fixture.detectChanges();
    expect(row()).not.toBeNull();

    // The mock localStorage of this spec file must hold no trace of
    // the flag; likewise the real sessionStorage.
    expect(Object.keys(localStorageData)).not.toContain(
      'settings-ari-managing-empyrea',
    );
    expect(JSON.stringify(localStorageData)).not.toContain('empyrea');
    expect(sessionStorage.length).toBe(0);
  });
});
