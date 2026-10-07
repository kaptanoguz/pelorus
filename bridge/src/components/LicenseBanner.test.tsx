import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { LicenseStatus } from "../api/types";

const status = vi.hoisted(() => ({ current: null as unknown }));
vi.mock("../api/queries", () => ({ useLicenseStatus: () => ({ data: status.current }) }));
import { LicenseBanner } from "./LicenseBanner";

const base: LicenseStatus = {
  state: "active", writable: true, reason: null, message: "Licensed.", expires_at: null, grace_ends_at: null, days_left: 90, clock_rollback: false,
};
const show = (s: LicenseStatus | undefined) => {
  status.current = s;
  return render(<QueryClientProvider client={new QueryClient()}><LicenseBanner /></QueryClientProvider>);
};

describe("LicenseBanner", () => {
  it("is silent while licensed", () => {
    const { container } = show(base);
    expect(container.textContent).toBe("");
  });
  it("warns before the end, still writable", () => {
    show({ ...base, state: "expiring", message: "Licence expires 2026-11-01 (20 days)." });
    expect(screen.getByRole("status").textContent).toContain("expires 2026-11-01");
  });
  it("marks a development bypass loudly", () => {
    show({ ...base, state: "bypass", message: "LICENCE BYPASS (dev)" });
    expect(screen.getByRole("alert").textContent).toMatch(/LICENCE BYPASS \(dev\)/);
  });
  it("says read-only and that reading and PDFs remain", () => {
    show({ ...base, state: "read_only", writable: false, reason: "expired", message: "Read-only: licence expired" });
    expect(screen.getByRole("alert").textContent).toMatch(/READ-ONLY/);
    expect(screen.getByRole("alert").textContent).toMatch(/inspector PDFs stay available/);
  });
});
