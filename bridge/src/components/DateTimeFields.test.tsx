import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DateTimeFields } from "./DateTimeFields";

function Harness({ initial = "", today = "2026-10-11", seen }: { initial?: string; today?: string; seen: string[] }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <DateTimeFields
        id="t"
        label="Departure"
        value={value}
        onChange={(v) => {
          seen.push(v);
          setValue(v);
        }}
        today={today}
      />
      <button type="button" onClick={() => setValue("")}>
        reset
      </button>
    </>
  );
}
const time = () => screen.getByLabelText("Departure: time") as HTMLInputElement;
const date = () => screen.getByLabelText("Departure: date") as HTMLInputElement;
const type = (text: string) => fireEvent.change(time(), { target: { value: text } });

describe("date and time as two fields", () => {
  it("keeps a date field and a time field apart", () => {
    render(<Harness seen={[]} />);
    expect(date().type).toBe("date");
    expect(time().type).toBe("text");
    expect(time().placeholder).toBe("HH:MM");
  });

  it.each(["2210", "22.10", "22:10"])("turns %s into 22:10 when the officer leaves the field", (typed) => {
    const seen: string[] = [];
    render(<Harness seen={seen} />);
    fireEvent.change(date(), { target: { value: "2026-10-10" } });
    type(typed);
    expect(seen.at(-1)).toBe("2026-10-10T22:10");
    fireEvent.blur(time());
    expect(time().value).toBe("22:10");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not rewrite the field while it is being typed", () => {
    render(<Harness seen={[]} />);
    type("2");
    expect(time().value).toBe("2");
    type("22");
    expect(time().value).toBe("22");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("takes today's date for a time typed with no date, and shows it", () => {
    const seen: string[] = [];
    render(<Harness seen={seen} today="2026-10-11" />);
    type("0645");
    expect(seen.at(-1)).toBe("2026-10-11T06:45");
    expect(date().value).toBe("");
    fireEvent.blur(time());
    expect(date().value).toBe("2026-10-11");
    expect(time().value).toBe("06:45");
  });

  it("marks a time that is not one and passes it up unchanged so the form refuses it", () => {
    const seen: string[] = [];
    render(<Harness seen={seen} />);
    fireEvent.change(date(), { target: { value: "2026-10-10" } });
    type("2575");
    fireEvent.blur(time());
    expect(screen.getByRole("alert").textContent).toMatch(/HH:MM/);
    expect(time().getAttribute("aria-invalid")).toBe("true");
    expect(time().value).toBe("2575");
    expect(seen.at(-1)).toBe("2026-10-10T2575");
    expect(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(seen.at(-1)!)).toBe(false);
    // typing again clears the warning until the next blur
    type("2230");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("is empty when both fields are empty, and a date alone is not a complete value", () => {
    const seen: string[] = [];
    render(<Harness seen={seen} />);
    fireEvent.change(date(), { target: { value: "2026-10-10" } });
    expect(seen.at(-1)).toBe("2026-10-10T");
    fireEvent.change(date(), { target: { value: "" } });
    expect(seen.at(-1)).toBe("");
  });

  it("shows a value it is given and follows a reset from outside", () => {
    render(<Harness seen={[]} initial="2026-10-09T04:05" />);
    expect(date().value).toBe("2026-10-09");
    expect(time().value).toBe("04:05");
    fireEvent.click(screen.getByText("reset"));
    expect(date().value).toBe("");
    expect(time().value).toBe("");
  });
});
