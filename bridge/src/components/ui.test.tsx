import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProgressBar, SegmentedControl, StateBlock, StatusBadge } from "./ui";

describe("status vocabulary", () => {
  it("StatusBadge always carries a word, not just a colour", () => {
    render(<StatusBadge health="alarm">Offline</StatusBadge>);
    expect(screen.getByText("Offline")).toBeTruthy();
  });

  it("StateBlock tells loading, no data, offline and error apart, and offers Retry", () => {
    const retry = vi.fn();
    const { rerender } = render(<StateBlock kind="offline" title="Unable to retrieve watch tasks." onRetry={retry} lastKnown="10:31 UTC" />);
    expect(screen.getByText("Offline")).toBeTruthy();
    expect(screen.getByText(/10:31 UTC/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Retry/ }));
    expect(retry).toHaveBeenCalled();
    rerender(<StateBlock kind="nodata" title="No watch tasks scheduled." />);
    expect(screen.getByText("No data")).toBeTruthy();
    rerender(<StateBlock kind="error" title="Unable to load data." />);
    expect(screen.getByText("Error")).toBeTruthy();
  });

  it("SegmentedControl and ProgressBar expose their value", () => {
    const change = vi.fn();
    render(
      <>
        <SegmentedControl label="Mode" value="a" onChange={change} options={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} />
        <ProgressBar percent={78.2} label="Level" />
      </>,
    );
    fireEvent.click(screen.getByRole("radio", { name: "B" }));
    expect(change).toHaveBeenCalledWith("b");
    expect(screen.getByRole("progressbar", { name: "Level" }).getAttribute("aria-valuenow")).toBe("78");
  });
});
