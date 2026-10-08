import { describe, expect, it } from "vitest";
import { roleOfRank, userIdFor } from "./CrewCard";

describe("crew card helpers", () => {
  it("gives the signing role the rank holds", () => {
    expect(roleOfRank("chief_officer")).toEqual(["oow"]);
    expect(roleOfRank("third_engineer")).toEqual(["duty_engineer"]);
    expect(roleOfRank("master")).toEqual(["master"]);
    expect(roleOfRank("cadet")).toEqual([]);
  });

  it("makes a unique ascii login from the name", () => {
    expect(userIdFor("Şükrü Çağlar", [])).toBe("sukru.caglar");
    expect(userIdFor("Ali Veli", ["ali.veli"])).toBe("ali.veli2");
  });
});
