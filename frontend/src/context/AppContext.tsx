import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { storage } from "../lib/storage";
import { applyThemeMode, resolveEffectiveTheme, type ThemeMode } from "../lib/theme";

interface AppContextValue {
  themeMode: ThemeMode;
  setThemeMode: (mode: ThemeMode) => void;
  sidebarCollapsed: boolean;
  setSidebarCollapsed: (on: boolean) => void;
  pinnedThreadIds: string[];
  togglePinThread: (id: string) => void;
  removePinnedThreadId: (id: string) => void;
  setPinnedThreadIds: (ids: string[]) => void;
  clearPinnedThreadIds: () => void;
  settingsOpen: boolean;
  setSettingsOpen: (open: boolean) => void;
  toast: string | null;
  showToast: (message: string) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [themeMode, setThemeModeState] = useState<ThemeMode>(() => storage.getThemeMode());
  const [effectiveDark, setEffectiveDark] = useState(
    () => resolveEffectiveTheme(storage.getThemeMode()) === "dark",
  );
  const [sidebarCollapsed, setSidebarCollapsedState] = useState(() => {
    if (typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches) {
      return true;
    }
    return storage.getSidebarCollapsed();
  });
  const [pinnedThreadIds, setPinnedThreadIdsState] = useState<string[]>(() =>
    storage.getPinnedThreadIds(),
  );
  const [settingsOpen, setSettingsOpenState] = useState(() => storage.getSettingsOpen());

  const setSettingsOpen = useCallback((open: boolean) => {
    storage.setSettingsOpen(open);
    setSettingsOpenState(open);
  }, []);
  const [toast, setToast] = useState<string | null>(null);

  const setThemeMode = useCallback((mode: ThemeMode) => {
    storage.setThemeMode(mode);
    setThemeModeState(mode);
    setEffectiveDark(applyThemeMode(mode) === "dark");
  }, []);

  useEffect(() => {
    if (themeMode !== "system") return;

    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const sync = () => {
      setEffectiveDark(applyThemeMode("system") === "dark");
    };
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, [themeMode]);

  const setSidebarCollapsed = useCallback((on: boolean) => {
    storage.setSidebarCollapsed(on);
    setSidebarCollapsedState(on);
  }, []);

  const togglePinThread = useCallback((id: string) => {
    setPinnedThreadIdsState((prev) => {
      const next = prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id];
      storage.setPinnedThreadIds(next);
      return next;
    });
  }, []);

  const removePinnedThreadId = useCallback((id: string) => {
    const next = storage.removePinnedThreadId(id);
    setPinnedThreadIdsState(next);
  }, []);

  const setPinnedThreadIds = useCallback((ids: string[]) => {
    storage.setPinnedThreadIds(ids);
    setPinnedThreadIdsState(ids);
  }, []);

  const clearPinnedThreadIds = useCallback(() => {
    storage.setPinnedThreadIds([]);
    setPinnedThreadIdsState([]);
  }, []);

  const showToast = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(null), 2800);
  }, []);

  const value = useMemo(
    () => ({
      themeMode,
      setThemeMode,
      sidebarCollapsed,
      setSidebarCollapsed,
      pinnedThreadIds,
      togglePinThread,
      removePinnedThreadId,
      setPinnedThreadIds,
      clearPinnedThreadIds,
      settingsOpen,
      setSettingsOpen,
      toast,
      showToast,
    }),
    [
      themeMode,
      setThemeMode,
      effectiveDark,
      sidebarCollapsed,
      setSidebarCollapsed,
      pinnedThreadIds,
      togglePinThread,
      removePinnedThreadId,
      setPinnedThreadIds,
      clearPinnedThreadIds,
      settingsOpen,
      setSettingsOpen,
      toast,
      showToast,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used within AppProvider");
  return ctx;
}
