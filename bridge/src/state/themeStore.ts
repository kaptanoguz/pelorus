import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { THEME_COLOR, type ThemeName } from "../theme/tokens.js";

export const THEMES: readonly ThemeName[] = ["day", "twilight", "night"];

export const THEME_LABEL: Record<ThemeName, string> = {
  day: "Day",
  twilight: "Twilight",
  night: "Night",
};

interface ThemeState {
  theme: ThemeName;
  setTheme: (theme: ThemeName) => void;
  /** Day -> Twilight -> Night -> Day, for a single hardware or keyboard key. */
  cycle: () => void;
}

// The storage key is read by the inline script in index.html before first paint.
export const THEME_STORAGE_KEY = "pelorus.theme";

export const useThemeStore = create<ThemeState>()(
  persist(
    (set, get) => ({
      // Night until someone chooses otherwise; see index.html.
      theme: "night",
      setTheme: (theme) => set({ theme }),
      cycle: () => {
        const i = THEMES.indexOf(get().theme);
        set({ theme: THEMES[(i + 1) % THEMES.length] ?? "night" });
      },
    }),
    {
      name: THEME_STORAGE_KEY,
      storage: createJSONStorage(() => localStorage),
      partialize: (s) => ({ theme: s.theme }),
    },
  ),
);

/** Puts the theme on <html> and the browser chrome. Every colour follows from that attribute. */
export function applyTheme(theme: ThemeName, doc: Document = document): void {
  doc.documentElement.dataset.theme = theme;
  doc.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLOR[theme]);
}

/** Keeps <html data-theme> in step with the store. Returns the unsubscribe function. */
export function bindThemeToDocument(doc: Document = document): () => void {
  applyTheme(useThemeStore.getState().theme, doc);
  return useThemeStore.subscribe((s, prev) => {
    if (s.theme !== prev.theme) applyTheme(s.theme, doc);
  });
}
