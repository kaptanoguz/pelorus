import { beforeEach, describe, expect, it } from "vitest";
import { THEME_STORAGE_KEY, applyTheme, bindThemeToDocument, useThemeStore } from "./themeStore";

beforeEach(() => {
  useThemeStore.setState({ theme: "night" });
  document.head.innerHTML = '<meta name="theme-color" content="#000000">';
});

describe("theme store", () => {
  it("starts in night mode", () => {
    expect(useThemeStore.getInitialState().theme).toBe("night");
  });

  it("cycles day -> twilight -> night -> day", () => {
    useThemeStore.getState().setTheme("day");
    const seen = [];
    for (let i = 0; i < 3; i++) {
      useThemeStore.getState().cycle();
      seen.push(useThemeStore.getState().theme);
    }
    expect(seen).toEqual(["twilight", "night", "day"]);
  });

  it("persists the choice under the key index.html reads before first paint", () => {
    useThemeStore.getState().setTheme("twilight");
    const saved = JSON.parse(localStorage.getItem(THEME_STORAGE_KEY) ?? "null");
    expect(saved.state.theme).toBe("twilight");
  });

  it("puts the theme on <html> and the browser chrome colour", () => {
    applyTheme("day");
    expect(document.documentElement.dataset.theme).toBe("day");
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute("content")).toBe("#e9ecef");
  });

  it("follows store changes once bound", () => {
    const unbind = bindThemeToDocument();
    expect(document.documentElement.dataset.theme).toBe("night");
    useThemeStore.getState().setTheme("twilight");
    expect(document.documentElement.dataset.theme).toBe("twilight");
    unbind();
  });
});
