import {
  normalizeScope,
  scopeIncludesDocument,
  type ThreadScope,
} from "./threadScope";
import type { ThemeMode } from "./theme";

export type SettingsView =
  | "main"
  | "account"
  | "appearance"
  | "connections"
  | "advanced"
  | "data";

const SETTINGS_VIEWS = new Set<SettingsView>([
  "main",
  "account",
  "appearance",
  "connections",
  "advanced",
  "data",
]);

const KEYS = {
  darkMode: "llmops_dark_mode",
  themeMode: "llmops_theme_mode",
  sidebarCollapsed: "llmops_sidebar_collapsed",
  activeThreadId: "llmops_active_thread",
  pinnedThreadIds: "llmops_pinned_threads",
  threadScopes: "llmops_thread_scopes",
  threadScopeReady: "llmops_thread_scope_ready",
  settingsOpen: "llmops_settings_open",
  settingsView: "llmops_settings_view",
} as const;

type ThreadScopeMap = Record<string, ThreadScope>;

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    if (raw == null) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function writeJson(key: string, value: unknown): void {
  localStorage.setItem(key, JSON.stringify(value));
}

function parseThemeMode(raw: string | null): ThemeMode | null {
  if (raw === "system" || raw === "light" || raw === "dark") return raw;
  return null;
}

function parseSettingsView(raw: string | null): SettingsView {
  if (raw && SETTINGS_VIEWS.has(raw as SettingsView)) return raw as SettingsView;
  return "main";
}

export const storage = {
  getThemeMode: (): ThemeMode => {
    const stored = parseThemeMode(localStorage.getItem(KEYS.themeMode));
    if (stored) return stored;
    return localStorage.getItem(KEYS.darkMode) === "1" ? "dark" : "light";
  },

  setThemeMode: (mode: ThemeMode) => {
    localStorage.setItem(KEYS.themeMode, mode);
    localStorage.setItem(KEYS.darkMode, mode === "dark" ? "1" : "0");
  },

  getSidebarCollapsed: () => localStorage.getItem(KEYS.sidebarCollapsed) === "1",
  setSidebarCollapsed: (on: boolean) =>
    localStorage.setItem(KEYS.sidebarCollapsed, on ? "1" : "0"),

  getSettingsOpen: () => localStorage.getItem(KEYS.settingsOpen) === "1",
  setSettingsOpen: (open: boolean) => {
    localStorage.setItem(KEYS.settingsOpen, open ? "1" : "0");
    if (!open) localStorage.setItem(KEYS.settingsView, "main");
  },

  getSettingsView: () => parseSettingsView(localStorage.getItem(KEYS.settingsView)),
  setSettingsView: (view: SettingsView) => {
    localStorage.setItem(KEYS.settingsView, view);
  },

  getActiveThreadId: () => localStorage.getItem(KEYS.activeThreadId),
  setActiveThreadId: (id: string | null) => {
    if (id) localStorage.setItem(KEYS.activeThreadId, id);
    else localStorage.removeItem(KEYS.activeThreadId);
  },

  getPinnedThreadIds: () => readJson<string[]>(KEYS.pinnedThreadIds, []),
  setPinnedThreadIds: (ids: string[]) => writeJson(KEYS.pinnedThreadIds, ids),

  getThreadScopes: () => readJson<ThreadScopeMap>(KEYS.threadScopes, {}),

  findThreadIdForDocument: (documentId: string): string | null => {
    const scopes = readJson<Record<string, unknown>>(KEYS.threadScopes, {});
    for (const [threadId, raw] of Object.entries(scopes)) {
      const scope = normalizeScope(raw);
      if (
        storage.isThreadScopeReady(threadId) &&
        scope.mode === "documents" &&
        scope.documents.length === 1 &&
        scope.documents[0].id === documentId
      ) {
        return threadId;
      }
    }
    return null;
  },
  getThreadScope: (threadId: string): ThreadScope | null => {
    const map = readJson<Record<string, unknown>>(KEYS.threadScopes, {});
    const raw = map[threadId];
    return raw ? normalizeScope(raw) : null;
  },
  setThreadScope: (threadId: string, scope: ThreadScope) => {
    const map = readJson<ThreadScopeMap>(KEYS.threadScopes, {});
    map[threadId] = scope;
    writeJson(KEYS.threadScopes, map);
  },
  removeThreadScope: (threadId: string) => {
    const map = readJson<ThreadScopeMap>(KEYS.threadScopes, {});
    delete map[threadId];
    writeJson(KEYS.threadScopes, map);
  },
  removeThreadScopeData: (threadId: string) => {
    const scopeMap = readJson<ThreadScopeMap>(KEYS.threadScopes, {});
    delete scopeMap[threadId];
    writeJson(KEYS.threadScopes, scopeMap);
    const readyMap = readJson<Record<string, boolean>>(KEYS.threadScopeReady, {});
    delete readyMap[threadId];
    writeJson(KEYS.threadScopeReady, readyMap);
  },
  pruneScopesForDocument: (documentId: string) => {
    const scopeMap = readJson<Record<string, unknown>>(KEYS.threadScopes, {});
    const readyMap = readJson<Record<string, boolean>>(KEYS.threadScopeReady, {});
    for (const [threadId, raw] of Object.entries(scopeMap)) {
      const scope = normalizeScope(raw);
      if (!scopeIncludesDocument(scope, documentId)) continue;

      if (scope.mode === "documents" && scope.documents.length === 1) {
        delete scopeMap[threadId];
        delete readyMap[threadId];
        continue;
      }

      if (scope.mode === "documents") {
        const documents = scope.documents.filter((d) => d.id !== documentId);
        if (documents.length === 0) {
          delete scopeMap[threadId];
          delete readyMap[threadId];
        } else {
          scopeMap[threadId] = { mode: "documents", documents };
        }
      }
    }
    writeJson(KEYS.threadScopes, scopeMap);
    writeJson(KEYS.threadScopeReady, readyMap);
  },
  removePinnedThreadId: (threadId: string) => {
    const next = readJson<string[]>(KEYS.pinnedThreadIds, []).filter((id) => id !== threadId);
    writeJson(KEYS.pinnedThreadIds, next);
    return next;
  },
  clearThreadScopes: () => {
    localStorage.removeItem(KEYS.threadScopes);
    localStorage.removeItem(KEYS.threadScopeReady);
  },

  clearSessionData: () => {
    localStorage.removeItem(KEYS.activeThreadId);
    localStorage.removeItem(KEYS.threadScopes);
    localStorage.removeItem(KEYS.threadScopeReady);
    writeJson(KEYS.pinnedThreadIds, []);
    localStorage.removeItem(KEYS.settingsOpen);
    localStorage.removeItem(KEYS.settingsView);
  },

  isThreadScopeReady: (threadId: string): boolean => {
    const readyMap = readJson<Record<string, boolean>>(KEYS.threadScopeReady, {});
    return readyMap[threadId] === true;
  },
  setThreadScopeReady: (threadId: string, ready: boolean) => {
    const map = readJson<Record<string, boolean>>(KEYS.threadScopeReady, {});
    map[threadId] = ready;
    writeJson(KEYS.threadScopeReady, map);
  },
};
