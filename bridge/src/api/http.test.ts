import { describe, expect, it, vi } from "vitest";
import { AccountLocked, PinRejected, ShipServerFault, ShipServerUnreachable, SignRefused, StaleRevision, ValidationRejected } from "./client";
import { httpEntriesApi } from "./http";
import { makeBridgeApi } from "./queries";
import { mockBridgeApi } from "./mock";

const reply = (status: number, body: unknown) =>
  vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const req = { entry_id: "e 1", revision: 2, signer_id: "2O-ALTUN", pin: "258014" };

describe("ship server entries API", () => {
  it("posts the sign request to /v1/entries/{id}/sign", async () => {
    const fetcher = reply(200, { status: "signed" });
    await httpEntriesApi("http://ship:8080/", fetcher).signEntry(req);
    const [url, init] = fetcher.mock.calls[0]!;
    expect(url).toBe("http://ship:8080/v1/entries/e%201/sign");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ revision: 2, signer_id: "2O-ALTUN", pin: "258014" });
  });

  it("401 invalid_pin carries the attempts left", async () => {
    const api = httpEntriesApi("http://ship", reply(401, { detail: { error: "invalid_pin", message: "invalid user or PIN", attempts_left: 2 } }));
    const err = await api.signEntry(req).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(PinRejected);
    expect((err as PinRejected).attemptsLeft).toBe(2);
  });

  it("423 locked carries the time the lock ends", async () => {
    const api = httpEntriesApi("http://ship", reply(423, { detail: { error: "locked", locked_until: "2026-10-07T13:05:00+00:00" } }));
    const err = await api.signEntry(req).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(AccountLocked);
    expect((err as AccountLocked).lockedUntil?.toISOString()).toBe("2026-10-07T13:05:00.000Z");
  });

  it("409 stale_revision and other refusals", async () => {
    const stale = httpEntriesApi("http://ship", reply(409, { detail: { error: "stale_revision", message: "read it again" } }));
    expect(await stale.signEntry(req).catch((e: unknown) => e)).toBeInstanceOf(StaleRevision);
    const role = httpEntriesApi("http://ship", reply(403, { detail: { error: "not_authorized", message: "the chief_engineer role may not sign the deck book" } }));
    const err = await role.signEntry(req).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(SignRefused);
    expect((err as Error).message).toContain("may not sign the deck book");
  });

  it("422 validation_failed carries the issues and blocks the signature", async () => {
    const issues = [{ severity: "error", code: "negative_quantity", message: "ballast_m3 must not be negative (-5 m3)", field: "ballast_m3" }];
    const api = httpEntriesApi("http://ship", reply(422, { detail: { error: "validation_failed", message: issues[0]!.message, issues } }));
    const err = await api.signEntry(req).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ValidationRejected);
    expect(err).toBeInstanceOf(SignRefused);
    expect((err as ValidationRejected).issues).toEqual(issues);
    expect((err as ValidationRejected).acknowledgementRequired).toBe(false);
  });

  it("validate posts to /validate; approve sends the late entry reason", async () => {
    const fetcher = reply(200, { issues: [] });
    const api = httpEntriesApi("http://ship", fetcher);
    await api.validateEntry("e1");
    await api.approveEntry("e1", 1, "2O-ALTUN", "  Written after the pilot left ");
    expect(fetcher.mock.calls[0]![0]).toBe("http://ship/v1/entries/e1/validate");
    expect(JSON.parse(fetcher.mock.calls[1]![1].body)).toEqual({ revision: 1, officer_id: "2O-ALTUN", late_entry_reason: "Written after the pilot left" });
  });

  it("no answer is ShipServerUnreachable", async () => {
    const api = httpEntriesApi("http://ship", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    expect(await api.getPendingEntries().catch((e: unknown) => e)).toBeInstanceOf(ShipServerUnreachable);
  });

  it("a 500 is a ship server error, told apart from no answer", async () => {
    const err = await httpEntriesApi("http://ship", reply(500, {})).getPendingEntries().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ShipServerFault);
    expect(err).toBeInstanceOf(ShipServerUnreachable);
    expect((err as ShipServerFault).status).toBe(500);
  });

  it("downloads a report with the crew PIN and no station token", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      new Response("%PDF-1.7", { status: 200, headers: { "Content-Type": "application/pdf", "Content-Disposition": 'attachment; filename="9000001-deck-2026-10-08-2026-10-08.pdf"' } }),
    );
    const out = await httpEntriesApi("", fetcher).downloadReport({ book: "deck", from: "2026-10-08", to: "2026-10-08", tz: 180, officer_id: "2O", pin: "1234" });
    const [url, init] = fetcher.mock.calls[0]!;
    expect(url).toBe("/v1/reports/deck.pdf");
    expect(init.headers.Authorization).toBeUndefined();
    expect(JSON.parse(init.body)).toEqual({ from: "2026-10-08", to: "2026-10-08", tz: 180, officer_id: "2O", pin: "1234" });
    expect(out.filename).toBe("9000001-deck-2026-10-08-2026-10-08.pdf");
    expect(await out.blob.text()).toBe("%PDF-1.7");
  });

  it("a wrong PIN on a report download is a PinRejected", async () => {
    const api = httpEntriesApi("", reply(401, { detail: { error: "invalid_pin", message: "x", attempts_left: 3 } }));
    const err = await api.downloadReport({ book: "deck", from: "a", to: "b", tz: 0, officer_id: "x", pin: "0000" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(PinRejected);
  });

  it("the manual position and vessel profile use their routes", async () => {
    const fetcher = reply(200, { fix: null, max_age_min: 180 });
    const api = httpEntriesApi("", fetcher);
    await api.setManualFix("2O", { latitude: 40.5, longitude: 29.25, cog_deg: null, sog_kn: 12, heading_deg: null });
    await api.clearManualFix();
    expect(fetcher.mock.calls[0]![0]).toBe("/v1/nav/manual");
    expect(fetcher.mock.calls[0]![1].method).toBe("PUT");
    expect(JSON.parse(fetcher.mock.calls[0]![1].body).officer_id).toBe("2O");
    expect(fetcher.mock.calls[1]![1].method).toBe("DELETE");
  });

  it("the NMEA feed setting uses /v1/nmea", async () => {
    const fetcher = reply(200, {});
    const api = httpEntriesApi("", fetcher);
    await api.getNmea();
    await api.saveNmea({ enabled: true, kind: "udp", host: "", port: 10110, device: "", baud: 4800, officer_id: "M", pin: "1234" });
    expect(fetcher.mock.calls[0]![0]).toBe("/v1/nmea");
    expect(fetcher.mock.calls[1]![1].method).toBe("PUT");
    expect(JSON.parse(fetcher.mock.calls[1]![1].body)).toMatchObject({ kind: "udp", port: 10110, officer_id: "M" });
  });

  it("approve and dismiss send the officer and the revision read", async () => {
    const fetcher = reply(200, {});
    const api = httpEntriesApi("http://ship", fetcher);
    await api.approveEntry("e1", 1, "2O-ALTUN");
    await api.dismissEntry("e1", 1, "2O-ALTUN", "Duplicate");
    expect(fetcher.mock.calls.map(([u, i]) => [u, JSON.parse(i.body)])).toEqual([
      ["http://ship/v1/entries/e1/approve", { revision: 1, officer_id: "2O-ALTUN" }],
      ["http://ship/v1/entries/e1/dismiss", { revision: 1, officer_id: "2O-ALTUN", reason: "Duplicate" }],
    ]);
  });
});

describe("quick events", () => {
  it("reads the buttons and posts the press to /v1/entries", async () => {
    const fetcher = reply(201, { status: "pending" });
    const api = httpEntriesApi("http://ship", fetcher);
    await api.getSuggestedEvents();
    await api.createQuickEntry({ quick_event: "PILOT_ON_BOARD", officer_id: "2O-ALTUN", request_id: "r-1" });
    expect(fetcher.mock.calls.map(([u, i]) => [u, i.method, i.body && JSON.parse(i.body)])).toEqual([
      ["http://ship/v1/quick-events", "GET", undefined],
      ["http://ship/v1/entries", "POST", { quick_event: "PILOT_ON_BOARD", officer_id: "2O-ALTUN", request_id: "r-1" }],
    ]);
  });

  it("a refusal carries the server's message", async () => {
    const api = httpEntriesApi("http://ship", reply(403, { detail: { error: "not_authorized", message: "chief_engineer does not keep the deck log" } }));
    const err = await api.createQuickEntry({ quick_event: "PILOT_ON_BOARD", officer_id: "CE", request_id: "r" }).catch((e: unknown) => e);
    expect((err as Error).message).toBe("chief_engineer does not keep the deck log");
  });
});

describe("makeBridgeApi", () => {
  it("is all demo without a ship server URL", () => {
    expect(makeBridgeApi(undefined)).toBe(mockBridgeApi);
  });

  it("sends every call to the ship server, status included", () => {
    const api = makeBridgeApi("http://ship");
    expect(api.isDemo).toBe(false);
    expect(api.signEntry).not.toBe(mockBridgeApi.signEntry);
    expect(api.getCrew).not.toBe(mockBridgeApi.getCrew);
    expect(api.createQuickEntry).not.toBe(mockBridgeApi.createQuickEntry);
    expect(api.getSuggestedEvents).not.toBe(mockBridgeApi.getSuggestedEvents);
    expect(api.getStatus).not.toBe(mockBridgeApi.getStatus);
    expect(api.getRecentActivity).not.toBe(mockBridgeApi.getRecentActivity);
    expect(api.getOperationalNotes).not.toBe(mockBridgeApi.getOperationalNotes);
  });

  it("reads a page and posts the master's countersignature", async () => {
    const fetcher = reply(200, { countersigned: true });
    const api = httpEntriesApi("http://ship", fetcher);
    await api.getLogbookPage("deck", "2026-10-07", 180);
    const body = {
      book_type: "deck" as const,
      date: "2026-10-07",
      utc_offset_min: 180,
      master_id: "MASTER-DEMIR",
      pin: "4071",
      entries: [{ entry_id: "e1", revision: 2 }],
    };
    await api.countersignPage(body);
    expect(fetcher.mock.calls.map(([u, i]) => [u, i.method, i.body && JSON.parse(i.body)])).toEqual([
      ["http://ship/v1/logbooks/deck/pages/2026-10-07?tz=180", "GET", undefined],
      ["http://ship/v1/logbooks/countersign", "POST", body],
    ]);
  });

  it("409 stale_page is StaleRevision; unsigned entries are a refusal with the server's message", async () => {
    const stale = httpEntriesApi("http://ship", reply(409, { detail: { error: "stale_page", message: "page changed" } }));
    await expect(stale.getLogbookPage("deck", "2026-10-07", 0)).rejects.toBeInstanceOf(StaleRevision);
    const unsigned = httpEntriesApi(
      "http://ship",
      reply(409, { detail: { error: "unsigned_entries", message: "2 entries on this page are not signed yet", entries: ["a", "b"] } }),
    );
    await expect(unsigned.getLogbookPage("deck", "2026-10-07", 0)).rejects.toEqual(new SignRefused("2 entries on this page are not signed yet"));
  });
});

describe("tank soundings", () => {
  it("reads the overview and posts a reading", async () => {
    const fetcher = reply(200, { tanks: [], products: [], alerts: [] });
    const api = httpEntriesApi("http://ship:8080/", fetcher);
    await api.getTankRob();
    expect(fetcher.mock.calls[0]![0]).toBe("http://ship:8080/v1/tank-soundings");
    await api.recordTankSounding({ officer_id: "ce", tank_id: "MDO1", rob_m3: 20, reason: "daily" });
    const [url, init] = fetcher.mock.calls[1]!;
    expect(url).toBe("http://ship:8080/v1/tank-soundings");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ officer_id: "ce", tank_id: "MDO1", rob_m3: 20, reason: "daily" });
  });

  it("issues an order, fills a sensor field and changes a name and a PIN", async () => {
    const fetcher = reply(200, {});
    const api = httpEntriesApi("http://ship", fetcher);
    const order = { kind: "night" as const, title: "Night", text: "Call me", master_id: "m", pin: "1234", order_id: "o1" };
    await api.issueOrder(order);
    await api.setSensorField({ entry_id: "e1", field: "latitude", revision: 1, officer_id: "o", value: 40.5 });
    await api.renameMember("u1", "1234", "New Name");
    const calls = vi.mocked(fetcher).mock.calls;
    expect(calls[0]![0]).toBe("http://ship/v1/orders");
    expect(JSON.parse(calls[0]![1]!.body as string)).toEqual(order);
    expect(calls[1]![0]).toBe("http://ship/v1/entries/e1/fields/latitude");
    expect(calls[1]![1]!.method).toBe("PATCH");
    expect(JSON.parse(calls[1]![1]!.body as string)).toEqual({ revision: 1, officer_id: "o", value: 40.5 });
    expect(calls[2]![0]).toBe("http://ship/v1/auth/crew/u1/name");
  });
});
