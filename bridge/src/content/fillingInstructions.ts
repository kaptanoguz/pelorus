// Filling instructions per record book, shown under Logbook > Filling instructions.
// Every line comes from a rule the ship server already enforces (core/pelorus_core/marpol, validation.py) or
// from the filling rules applied to the inspector PDFs (reports/coded.py). `basis` names where a line comes from;
// "Pelorus" means a Pelorus convention, not an IMO text. The INTERTANKO guide could not be read: nothing here is
// copied from it. Lines not checked against the published text are marked unverified.

import type { Book } from "../api/types";

export interface Instruction {
  text: string;
  basis: string;
  unverified?: boolean;
}

export interface BookInstructions {
  intro: string;
  rules: Instruction[];
}

const CIRC = "MEPC.1/Circ.736/Rev.2";

/** Rules that hold for the coded books: ORB I and II, Cargo Record Book, Ballast Water Record Book. */
const CODED: Instruction[] = [
  { text: "Write the date as DD-MON-YYYY, for example 08-OCT-2026.", basis: CIRC },
  { text: "Enter operations in the order they were carried out.", basis: CIRC },
  { text: "Give volumes in m³, at least one decimal.", basis: CIRC },
  {
    text: "Every operation is entered under its code letter and item number, and the officer in charge signs each operation with their PIN.",
    basis: CIRC,
  },
  {
    text: "A wrong value is never overwritten. Correct it: the old value is printed struck through with one legible line, with the date and the signature of the correction, and the new value on the next line.",
    basis: CIRC,
  },
  {
    text: "An operation entered late is still entered. It prints as an entry pertaining to an earlier missed operation, with the date of entry and then the date of the operation. Pelorus warns and asks for a reason; it never refuses it.",
    basis: `${CIRC}, example 21`,
  },
  { text: "No empty lines between entries. The unused space at the foot of the page is closed with one line, and the Master signs the completed page.", basis: CIRC },
  {
    text: "A prohibited or accidental discharge is not entered as a routine operation. Enter it under the book's exceptional code with the circumstances (ORB Part I code G, Garbage ACCIDENTAL_LOSS, Ballast Water code E).",
    basis: "Pelorus code tables (marpol/template.py)",
  },
];

const PELORUS_FLOW: Instruction = {
  text: "A saved draft is not in the log. The officer in charge approves it (one tap), then signs it with their PIN. Only signed entries go into the inspector PDF.",
  basis: "Pelorus",
};

export const FILLING_INSTRUCTIONS: Record<Book, BookInstructions> = {
  deck: {
    intro: "The deck log is kept by the officer of the watch and countersigned by the Master on the page.",
    rules: [
      { text: "Anchoring: once the anchor is let go or brought up, shackles and depth are required.", basis: "Pelorus (validation.py)" },
      { text: "A drill with an abandon ship subject must say whether a boat was lowered.", basis: "Pelorus (validation.py)" },
      { text: "A safety test that reports a failure or a defect must name the defect and the action taken.", basis: "Pelorus (validation.py)" },
      { text: "A time zone change must change the zone: old and new zone cannot be the same.", basis: "Pelorus (validation.py)" },
      { text: "An entry older than the last approved one is a chronological error: it is allowed with a written reason, which stays on record.", basis: "Pelorus (validation.py)" },
      { text: "Time cannot be in the future. Volumes, masses, distances and hours cannot be negative.", basis: "Pelorus (validation.py)" },
      PELORUS_FLOW,
    ],
  },
  engine: {
    intro: "The engine log is kept by the engineer of the watch and countersigned by the Chief Engineer on the page.",
    rules: [
      { text: "Main engine running: rpm, load, lube oil pressure and lube oil temperature are required.", basis: "Pelorus (validation.py)" },
      { text: "Auxiliary engine running: load (kW) is required.", basis: "Pelorus (validation.py)" },
      { text: "Fuel changeover: from and to fuel must differ. Entering an ECA with more than 0.10% m/m sulphur is refused unless the EGCS is in use.", basis: "MARPOL Annex VI reg. 14.4" },
      { text: "A MARPOL operation (bunkering, OWS, sludge, bilge transfer) is recorded in the Oil Record Book Part I, not here.", basis: "MARPOL Annex I reg. 17" },
      { text: "Drills and training need a subject and participants. A test needs its result.", basis: "Pelorus (validation.py)" },
      PELORUS_FLOW,
    ],
  },
  orb_part_i: {
    intro: "Machinery space operations, all ships: codes A to I, each with its item numbers. The Master signs each completed page.",
    rules: [
      ...CODED,
      { text: "A bilge discharge records items 13, 14 and 15 on one line. Items filled together must all be filled.", basis: "MARPOL Annex I App. III; Pelorus code table" },
      { text: "Tank names and capacities come from the ship's tank register; a new name may be typed (strict tank-name check is not active yet).", basis: "Pelorus" },
      PELORUS_FLOW,
    ],
  },
  orb_part_ii: {
    intro: "Cargo and ballast operations of oil tankers. Same page form as Part I.",
    rules: [
      ...CODED,
      { text: "A discharge into the sea needs: special area, distance from land, speed, ODMCS operating and the oil content rate in l/nm. Pelorus refuses a line that breaks the limits below.", basis: "MARPOL Annex I reg. 34" },
      { text: "No discharge of oily mixture from the cargo area in a special area (reg. 34.2).", basis: "MARPOL Annex I reg. 34.2" },
      { text: "More than 50 nm from the nearest land; ship en route (speed above 0); ODMCS operating; at most 30 l/nm.", basis: "MARPOL Annex I reg. 34.1" },
      { text: "Dirty ballast to sea also needs start and end time and position, and the effluent check. A slop tank discharge needs the valves-closed confirmation (item 54).", basis: "Pelorus code table" },
      PELORUS_FLOW,
    ],
  },
  garbage: {
    intro: "One line per operation and category (A to K): date and time, position or port, category, estimated amount in m³, and where it went.",
    rules: [
      { text: "Discharge into the sea must meet the distance from nearest land for its category, inside or outside a special area. Position must be coordinates.", basis: "MARPOL Annex V reg. 3, 4, 6" },
      { text: "Into the sea, Pelorus accepts only: food waste B (3 nm from land if comminuted, 12 nm inside a special area; 12 nm if not comminuted, never inside a special area), operational wastes F (only as cleaning agents or additives in wash water), animal carcasses G (100 nm, not in a special area), cargo residues J (12 nm; inside a special area only under reg. 6.1.2). Every other category is refused as a sea discharge.", basis: "MARPOL Annex V reg. 4, 6; garbage.py SEA_DISCHARGE table; carcasses per MEPC.295(71)" },
      { text: "B, G and J may be discharged only while the ship is en route.", basis: "MARPOL Annex V reg. 6" },
      { text: "Incineration: no e-waste (Annex VI reg. 16.2.4); PVC only in an incinerator with an IMO type approval certificate (reg. 16.2.6).", basis: "MARPOL Annex VI reg. 16.2" },
      { text: "A discharge or loss that breaks these rules is recorded as ACCIDENTAL_LOSS with the circumstances.", basis: "Pelorus code table" },
      { text: "Date format of the printed Garbage Record Book (YY/MM/DD or DD-MON-YYYY) is not decided yet.", basis: "Open question", unverified: true },
      PELORUS_FLOW,
    ],
  },
  ballast_water: {
    intro: "Coded form A to H. Each line is date, code letter, item number and the officer's signature.",
    rules: [
      ...CODED,
      { text: "Exchange (code C1): at least 200 nm from land in at least 200 m of water; where that is not possible, at least 50 nm and 200 m with the reason in the remarks; or inside a designated exchange area.", basis: "BWM Convention reg. B-4.1" },
      PELORUS_FLOW,
    ],
  },
  cargo_record: {
    intro: "Cargo Record Book for ships carrying noxious liquid substances in bulk. Same page form as the Oil Record Book.",
    rules: [
      ...CODED,
      { text: "A ballast discharge to the sea needs speed, self-propelled yes/no, discharge below the waterline, distance from land and depth. Pelorus refuses a line that breaks the limits below.", basis: "MARPOL Annex II reg. 13" },
      { text: "At least 7 knots (4 knots if not self-propelled), below the waterline, at least 12 nm from land in at least 25 m of water; no discharge in the Antarctic area.", basis: "MARPOL Annex II reg. 13.2, 13.8" },
      { text: "Item 12 is the place of loading, written as free text.", basis: "Pelorus" },
      PELORUS_FLOW,
    ],
  },
  annex_vi: {
    intro: "Annex VI records (fuel changeover, emissions-related operations).",
    rules: [
      { text: "Fuel changeover in an ECA: entered in the engine log and checked against the 0.10% m/m limit.", basis: "MARPOL Annex VI reg. 14.4" },
      { text: "No inspector PDF layout exists for this book yet.", basis: "Pelorus" },
      PELORUS_FLOW,
    ],
  },
  compass: {
    intro: "Compass observation book: gyro and magnetic compass errors.",
    rules: [
      { text: "Enter each observation with time, position and the error found. A wrong value is corrected, never overwritten.", basis: "Pelorus", unverified: true },
      PELORUS_FLOW,
    ],
  },
  radar: {
    intro: "Radar log, Part I (settings and checks) and Part II (target observations).",
    rules: [
      { text: "Part II lines are RADAR_TARGET entries. The radar sheet number is not printed.", basis: "Pelorus" },
      { text: "A wrong value is corrected, never overwritten.", basis: "Pelorus", unverified: true },
      PELORUS_FLOW,
    ],
  },
  gmdss: {
    intro: "GMDSS radio log: tests, watches and traffic.",
    rules: [
      { text: "The MMSI printed on the PDF comes from the ship server setting; ship particulars, personnel and the test annex are not printed.", basis: "Pelorus" },
      { text: "A wrong value is corrected, never overwritten.", basis: "Pelorus", unverified: true },
      PELORUS_FLOW,
    ],
  },
};
