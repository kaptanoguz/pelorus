import { THEMES, THEME_LABEL, useThemeStore } from "../state/themeStore";

/** Day / Twilight / Night. Three large segments, usable with gloves. */
export function ThemeToggle() {
  const theme = useThemeStore((s) => s.theme);
  const setTheme = useThemeStore((s) => s.setTheme);

  return (
    <div role="radiogroup" aria-label="Display mode" className="flex gap-1 rounded-xl border border-line bg-raised p-1">
      {THEMES.map((t) => {
        const active = t === theme;
        return (
          <button
            key={t}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => setTheme(t)}
            className={`min-h-[2.75rem] min-w-[4.75rem] rounded-lg px-3 text-sm font-medium ${
              active
                ? // At night a solid fill is too bright: outline the choice instead.
                  "bg-surface text-accent shadow-card night:bg-transparent night:shadow-[inset_0_0_0_1px_currentColor]"
                : "text-muted hover:text-ink"
            }`}
          >
            {THEME_LABEL[t]}
          </button>
        );
      })}
    </div>
  );
}
