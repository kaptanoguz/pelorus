import { describe, expect, it, vi } from "vitest";
import { AccountLocked, PinRejected, ShipServerUnreachable, SignRefused, StaleRevision } from "./client";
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

  it("no answer is ShipServerUnreachable", async () => {
    const api = httpEntriesApi("http://ship", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    expect(await api.getPendingEntries().catch((e: unknown) => e)).toBeInstanceOf(ShipServerUnreachable);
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

describe("makeBridgeApi", () => {
  it("is all demo without a ship server URL", () => {
    expect(makeBridgeApi(undefined)).toBe(mockBridgeApi);
  });

  it("sends entries and crew to the ship server, keeps the rest on demo data", () => {
    const api = makeBridgeApi("http://ship");
    expect(api.isDemo).toBe(false);
    expect(api.signEntry).not.toBe(mockBridgeApi.signEntry);
    expect(api.getCrew).not.toBe(mockBridgeApi.getCrew);
    expect(api.getStatus).toBe(mockBridgeApi.getStatus);
  });
});
