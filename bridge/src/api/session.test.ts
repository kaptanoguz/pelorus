import { afterEach, describe, expect, it, vi } from "vitest";
import { useSessionStore } from "../state/sessionStore";
import { LoginRequired } from "./client";
import { httpEntriesApi } from "./http";

const reply = (status: number, body: unknown) =>
  vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

afterEach(() => useSessionStore.getState().signOut());

describe("station session", () => {
  it("sends the session token with every request", async () => {
    useSessionStore.getState().signIn("tok-123", "2O-ALTUN", false);
    const fetcher = reply(200, []);
    await httpEntriesApi("http://ship", fetcher).getPendingEntries();
    expect(fetcher.mock.calls[0]![1].headers).toEqual({ Authorization: "Bearer tok-123" });
  });

  it("sends no token before anyone signs in", async () => {
    const fetcher = reply(200, []);
    await httpEntriesApi("http://ship", fetcher).getCrew();
    expect(fetcher.mock.calls[0]![1].headers).toEqual({});
  });

  it("posts the login with the member's own PIN", async () => {
    const fetcher = reply(200, { token: "t", member: {}, pin_change_required: false, idle_timeout_min: 720 });
    await httpEntriesApi("http://ship", fetcher).login("2O-ALTUN", "258014");
    const [url, init] = fetcher.mock.calls[0]!;
    expect(url).toBe("http://ship/v1/auth/login");
    expect(JSON.parse(init.body)).toEqual({ user_id: "2O-ALTUN", pin: "258014" });
  });

  it("401 login_required ends the session here too", async () => {
    useSessionStore.getState().signIn("old", "2O-ALTUN", false);
    const api = httpEntriesApi("http://ship", reply(401, { detail: { error: "login_required", message: "Sign in" } }));
    expect(await api.getPendingEntries().catch((e: unknown) => e)).toBeInstanceOf(LoginRequired);
    expect(useSessionStore.getState().token).toBeNull();
  });

  it("a wrong PIN at signing does not end the session", async () => {
    useSessionStore.getState().signIn("tok", "2O-ALTUN", false);
    const api = httpEntriesApi("http://ship", reply(401, { detail: { error: "invalid_pin", attempts_left: 3 } }));
    await api.signEntry({ entry_id: "e", revision: 1, signer_id: "2O-ALTUN", pin: "0000" }).catch(() => undefined);
    expect(useSessionStore.getState().token).toBe("tok");
  });
});
