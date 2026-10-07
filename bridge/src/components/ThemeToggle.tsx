import { THEMES, THEME_LABEL, useThemeStore } from "../state/themeStore";

/** Day / Twilight / Night. Three large segments, usable with gloves. */
export function ThemeToggle() {
  const theme = useThemeStore((s) => s.theme);
  const setTheme = useThemeStore((s) => s.setTheme);

  return (
    <div role="radiogroup" aria-label="Display mode" className="flex border border-line">
      {THEMES.map((t) => {
        const active = t === theme;
        return (
          <button
            key={t}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => setTheme(t)}
            className={`min-h-touch min-w-touch-lg border-line px-4 text-sm font-medium uppercase tracking-wider [&:not(:first-child)]:border-l ${
              active
                ? // At night a solid red block is too bright: outline the choice instead.
                  "bg-accent text-on-accent night:bg-raised night:text-accent night:shadow-[inset_0_-3px_0_0_currentColor]"
                : "bg-raised text-muted hover:text-ink"
            }`}
          >
            {THEME_LABEL[t]}
          </button>
        );
      })}
    </div>
  );
}
