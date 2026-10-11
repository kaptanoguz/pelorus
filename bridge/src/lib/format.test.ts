import { describe, expect, it } from "vitest";
import {
  formatCoordinate,
  formatShipDateTime,
  isoToShipLocal,
  joinLocal,
  parseTimeInput,
  splitLocal,
  shipLocalToIso,
  parseCoordinate,
  formatAge,
  formatClock,
  formatHeading,
  formatLat,
  formatLogDate,
  formatLon,
  formatZoneDescription,
  shipDate,
} from "./format";

describe("bridge notation", () => {
  it("formats positions in degrees and decimal minutes", () => {
    expect(formatLat(36.512)).toBe("36° 30.7' N");
    expect(formatLon(27.204)).toBe("27° 12.2' E");
    expect(formatLat(-0.5)).toBe("0° 30.0' S");
    expect(formatLon(-122.4194)).toBe("122° 25.2' W");
  });

  it("never prints 60 minutes", () => {
    expect(formatLat(36.99999999)).toBe("37° 00.0' N");
    expect(formatLon(-29.9999)).toBe("30° 00.0' W");
  });
  it("pads headings to three digits", () => {
    expect(formatHeading(7.25)).toBe("007.3°");
    expect(formatHeading(347)).toBe("347.0°");
  });

  it("gives ship's time and the zone description", () => {
    const t = new Date("2026-10-07T23:30:05Z");
    expect(formatClock(t)).toBe("23:30:05");
    expect(formatClock(t, 180)).toBe("02:30:05");
    expect(formatZoneDescription(180)).toBe("ZD −3");
    expect(formatZoneDescription(-300)).toBe("ZD +5");
    expect(formatZoneDescription(330)).toBe("ZD −5:30");
    expect(formatZoneDescription(0)).toBe("ZD 0");
  });

  it("reads ages at a glance", () => {
    const now = new Date("2026-10-07T12:00:00Z");
    expect(formatAge("2026-10-07T11:59:20Z", now)).toBe("40 s");
    expect(formatAge("2026-10-07T11:48:00Z", now)).toBe("12 min");
    expect(formatAge("2026-10-07T09:00:00Z", now)).toBe("3 h");
  });
});

describe("record book dates", () => {
  it("prints DD-MMM-YYYY in capitals", () => {
    expect(formatLogDate("2026-10-07")).toBe("07-OCT-2026");
    expect(formatLogDate("2027-01-31")).toBe("31-JAN-2027");
  });

  it("takes the ship's date, not the PC's", () => {
    const t = new Date("2026-10-07T22:30:00Z");
    expect(shipDate(t, 0)).toBe("2026-10-07");
    expect(shipDate(t, 180)).toBe("2026-10-08");
    expect(shipDate(t, 180, -1)).toBe("2026-10-07");
    expect(shipDate(new Date("2026-10-07T02:00:00Z"), -300)).toBe("2026-10-06");
  });
});

describe("ship date and time", () => {
  it("prints an instant in ship's time", () => {
    expect(formatShipDateTime("2026-10-08T20:14:00Z", 180)).toBe("08-Oct-2026 23:14 LT");
    expect(formatShipDateTime("2026-10-07T22:30:00Z", 180)).toBe("08-Oct-2026 01:30 LT");
  });
});

describe("typed coordinates", () => {
  it("reads decimal degrees and degrees with decimal minutes", () => {
    expect(parseCoordinate("40.9712", "lat")).toBe(40.9712);
    expect(parseCoordinate("-40,5", "lat")).toBe(-40.5);
    expect(parseCoordinate("40 30 N", "lat")).toBe(40.5);
    expect(parseCoordinate("40°30'S", "lat")).toBe(-40.5);
    expect(parseCoordinate("29 30 W", "lon")).toBe(-29.5);
    expect(parseCoordinate("23 12.2N", "lat")).toBeCloseTo(23.203333, 5);
    expect(parseCoordinate("023 12.20 S", "lat")).toBeCloseTo(-23.203333, 5);
    expect(parseCoordinate("23° 12.2' N", "lat")).toBeCloseTo(23.203333, 5);
    expect(parseCoordinate("23.2033 S", "lat")).toBe(-23.2033);
  });
  it("refuses what is not a coordinate", () => {
    expect(parseCoordinate("", "lat")).toBeNull();
    expect(parseCoordinate("95", "lat")).toBeNull();
    expect(parseCoordinate("40 30 E", "lat")).toBeNull();
    expect(parseCoordinate("40 75 N", "lat")).toBeNull();
    expect(parseCoordinate("abc", "lon")).toBeNull();
    expect(parseCoordinate("181 00 E", "lon")).toBeNull();
    expect(parseCoordinate("-23 12 S", "lat")).toBeNull();
    expect(parseCoordinate("23.5 N E", "lat")).toBeNull();
  });
});

describe("ship's time fields", () => {
  it("a time typed in ship's time becomes the right instant and back", () => {
    expect(shipLocalToIso("2026-10-10T06:00", 180)).toBe("2026-10-10T03:00:00.000Z");
    expect(isoToShipLocal("2026-10-10T03:00:00.000Z", 180)).toBe("2026-10-10T06:00");
    expect(shipLocalToIso("2026-10-10T00:30", -300)).toBe("2026-10-10T05:30:00.000Z");
    expect(shipLocalToIso("not a time", 0)).toBeNull();
  });
});

describe("formatCoordinate", () => {
  it("writes decimal degrees as degrees and decimal minutes with the hemisphere", () => {
    expect(formatCoordinate(23.2033333333, "lat")).toBe("23° 12.2' N");
    expect(formatCoordinate(-23.2033333333, "lat")).toBe("23° 12.2' S");
    expect(formatCoordinate(27.5, "lon")).toBe("27° 30.0' E");
    expect(formatCoordinate(-27.5, "lon")).toBe("27° 30.0' W");
  });
  it("turns the decimal value of a log line into a position", () => {
    // 0.7583333333333333 deg is 0° 45.5'
    expect(formatCoordinate(0.7583333333333333, "lat")).toBe("0° 45.5' N");
    expect(formatCoordinate(0.7583333333333333, "lon")).toBe("0° 45.5' E");
  });
  it("pads minutes to two digits and carries a rounded 60 into the degree", () => {
    expect(formatCoordinate(40 + 5 / 60, "lat")).toBe("40° 05.0' N");
    expect(formatCoordinate(40 + 59.96 / 60, "lat")).toBe("41° 00.0' N");
    expect(formatCoordinate(0, "lat")).toBe("0° 00.0' N");
  });
  it("can show more decimals and prints a dash for a value that is not a number", () => {
    expect(formatCoordinate(36.512, "lat", 3)).toBe("36° 30.720' N");
    expect(formatCoordinate(Number.NaN, "lon")).toBe("—");
  });
  it("reads back what it writes", () => {
    for (const v of [23.2, -12.5, 0.75]) {
      expect(parseCoordinate(formatCoordinate(v, "lat", 3), "lat")).toBeCloseTo(v, 5);
    }
    expect(parseCoordinate("23° 12.2′ N", "lat")).toBeCloseTo(23.2033, 3);
  });
});

describe("parseTimeInput", () => {
  it("makes the common ways of typing a time HH:MM", () => {
    for (const t of ["2210", "22.10", "22:10", "22,10", "22 10", "2210Z", "22:10 LT", " 2210 "]) {
      expect(parseTimeInput(t)).toBe("22:10");
    }
    expect(parseTimeInput("930")).toBe("09:30");
    expect(parseTimeInput("221")).toBe("02:21");
    expect(parseTimeInput("9:30")).toBe("09:30");
    expect(parseTimeInput("0005")).toBe("00:05");
    expect(parseTimeInput("23.59")).toBe("23:59");
  });
  it("refuses what is not a time instead of guessing", () => {
    for (const t of ["", "22", "9", "2575", "2460", "24:00", "22:5", "9:5", "abc", "22:10:30", "22-10x"]) {
      expect(parseTimeInput(t), t).toBeNull();
    }
  });
});

describe("date and time fields", () => {
  it("joins a date and a time and splits them again", () => {
    expect(joinLocal("2026-10-11", "2210", "2026-10-12")).toBe("2026-10-11T22:10");
    expect(splitLocal("2026-10-11T22:10")).toEqual({ date: "2026-10-11", time: "22:10" });
    expect(splitLocal("")).toEqual({ date: "", time: "" });
  });
  it("is empty when both are empty and takes today for a time with no date", () => {
    expect(joinLocal("", "", "2026-10-12")).toBe("");
    expect(joinLocal("", "22.10", "2026-10-12")).toBe("2026-10-12T22:10");
  });
  it("keeps a wrong time or a missing time as typed, so the form can refuse it", () => {
    expect(joinLocal("2026-10-11", "2575", "2026-10-12")).toBe("2026-10-11T2575");
    expect(joinLocal("2026-10-11", "", "2026-10-12")).toBe("2026-10-11T");
    expect(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(joinLocal("2026-10-11", "2575", "2026-10-12"))).toBe(false);
  });
});
