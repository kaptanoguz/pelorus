import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useThemeStore } from "../state/themeStore";
import { ThemeToggle } from "./ThemeToggle";

describe("ThemeToggle", () => {
  it("switches the display mode", () => {
    useThemeStore.setState({ theme: "night" });
    render(<ThemeToggle />);
    fireEvent.click(screen.getByRole("radio", { name: "Day" }));
    expect(useThemeStore.getState().theme).toBe("day");
    expect(screen.getByRole("radio", { name: "Day" }).getAttribute("aria-checked")).toBe("true");
  });
});
