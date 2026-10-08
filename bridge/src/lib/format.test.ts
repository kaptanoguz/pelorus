import { describe, expect, it } from "vitest";
import {
  formatShipDateTime,
  isoToShipLocal,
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
    expect(formatLat(36.512)).toBe("36°30.720′N");
    expect(formatLon(27.204)).toBe("027°12.240′E");
    expect(formatLat(-0.5)).toBe("00°30.000′S");
    expect(formatLon(-122.4194)).toBe("122°25.164′W");
  });

  it("never prints 60 minutes", () => {
    expect(formatLat(36.99999999)).toBe("37°00.000′N");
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
  });
  it("refuses what is not a coordinate", () => {
    expect(parseCoordinate("", "lat")).toBeNull();
    expect(parseCoordinate("95", "lat")).toBeNull();
    expect(parseCoordinate("40 30 E", "lat")).toBeNull();
    expect(parseCoordinate("40 75 N", "lat")).toBeNull();
    expect(parseCoordinate("abc", "lon")).toBeNull();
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
