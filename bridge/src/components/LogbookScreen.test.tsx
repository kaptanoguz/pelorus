import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { makeQueryClient } from "../api/queries";
import { FILLING_INSTRUCTIONS } from "../content/fillingInstructions";
import { useViewStore } from "../state/viewStore";
import { BOOKS } from "./CountersignPanel";
import { LogbookScreen } from "./LogbookScreen";

beforeEach(() => useViewStore.setState({ book: "deck", daysBack: 0 }));

describe("Logbook screen", () => {
  it("has a button for every record book and switches the book", () => {
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <LogbookScreen />
      </QueryClientProvider>,
    );
    const bar = screen.getByRole("navigation", { name: "Record books" });
    expect(bar.querySelectorAll("button").length).toBe(BOOKS.length);
    fireEvent.click(screen.getByRole("button", { name: "Garbage Record Book" }));
    expect(useViewStore.getState().book).toBe("garbage");
    expect(screen.getByText(/Filling instructions: Garbage Record Book/)).toBeTruthy();
  });

  it("has filling instructions for every book, each line with its basis", () => {
    for (const b of BOOKS) {
      const info = FILLING_INSTRUCTIONS[b];
      expect(info.rules.length, b).toBeGreaterThan(0);
      for (const r of info.rules) expect(r.basis, `${b}: ${r.text}`).not.toBe("");
    }
  });
});
