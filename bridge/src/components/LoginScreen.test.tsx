import { describe, expect, it } from "vitest";
import { AccountLocked, PinRejected, ShipServerUnreachable } from "../api/client";
import { loginMessage } from "./LoginScreen";

describe("sign-in messages", () => {
  const now = new Date("2026-10-07T13:00:00Z");

  it("says how many attempts are left", () => {
    expect(loginMessage(new PinRejected("x", 3), now)).toBe("PIN not accepted. 3 attempts left before the account is locked.");
    expect(loginMessage(new PinRejected("x", 1), now)).toBe("PIN not accepted. 1 attempt left before the account is locked.");
    expect(loginMessage(new PinRejected("x", null), now)).toBe("Name or PIN not accepted.");
  });

  it("says until when the account is locked", () => {
    expect(loginMessage(new AccountLocked(new Date("2026-10-07T13:15:00Z")), now)).toBe(
      "Too many wrong PINs. Locked until 13:15 Z (15 min). The master can set a new PIN.",
    );
  });

  it("tells a network problem apart", () => {
    expect(loginMessage(new ShipServerUnreachable(), now)).toBe("Ship server unreachable. Check the network and try again.");
  });
});
