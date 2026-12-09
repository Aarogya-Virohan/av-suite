import { describe, expect, it } from "vitest";
import {
  AGE_DOB_MISMATCH,
  AGE_OR_DOB_REQUIRED,
  ageDobBody,
  ageDobErrors,
  ageFieldFor,
  ageFromDob,
  clinicToday,
  currentAge,
  dobMatchesAge,
  hasAgeDobError,
} from "./age-dob";

const now = new Date("2026-12-03T09:00:00Z");

describe("age or date of birth for a new patient (same rule as the API)", () => {
  it("needs at least one of the two", () => {
    expect(ageDobErrors("", "", now)).toEqual({ missing: AGE_OR_DOB_REQUIRED });
    expect(ageDobErrors("   ", "", now)).toEqual({ missing: AGE_OR_DOB_REQUIRED });
  });

  it("accepts either one, or both", () => {
    for (const [age, dob] of [["42", ""], ["", "1984-02-29"], ["0", ""], ["130", ""], ["42", "1984-02-29"]]) {
      expect(hasAgeDobError(ageDobErrors(age, dob, now))).toBe(false);
    }
  });

  it("refuses an age outside 0 to 130 or not a whole number", () => {
    for (const age of ["131", "-1", "4.5", "abc"]) expect(ageDobErrors(age, "", now).age).toBeTruthy();
  });

  it("checks the date of birth at the same edges as the server", () => {
    expect(ageDobErrors("", "2026-12-03", now).dob).toBeUndefined();
    expect(ageDobErrors("", "2026-12-04", now).dob).toBe("Date of birth cannot be in the future.");
    expect(ageDobErrors("", "1896-01-01", now).dob).toBeUndefined();
    expect(ageDobErrors("", "1895-12-31", now).dob).toBe("Date of birth is not valid.");
  });

  it("takes today from India, also between midnight and 05:30 IST", () => {
    // 18:30 UTC is midnight in India.
    expect(clinicToday(new Date("2026-12-02T18:29:59Z"))).toBe("2026-12-02");
    for (const at of ["2026-12-02T18:30:00Z", "2026-12-02T21:00:00Z", "2026-12-02T23:59:59Z"]) {
      expect(clinicToday(new Date(at))).toBe("2026-12-03");
      expect(ageDobErrors("", "2026-12-03", new Date(at)).dob).toBeUndefined();
      expect(ageDobErrors("", "2026-12-04", new Date(at)).dob).toBe("Date of birth cannot be in the future.");
    }
    expect(ageDobErrors("", "2026-12-03", new Date("2026-12-02T18:29:59Z")).dob).toBeTruthy();
  });

  it("reports a bad value even when the other field is fine", () => {
    expect(ageDobErrors("42", "2030-01-01", now).dob).toBeTruthy();
    expect(ageDobErrors("200", "1984-01-01", now).age).toBeTruthy();
  });

  it("sends only what was filled, age as a number", () => {
    expect(ageDobBody(" 42 ", "")).toEqual({ age: 42 });
    expect(ageDobBody("", "1984-01-01")).toEqual({ date_of_birth: "1984-01-01" });
    expect(ageDobBody("0", "")).toEqual({ age: 0 });
  });
});

describe("age and date of birth must agree (L-FORM issue 8, same rule as the API)", () => {
  const today = new Date("2026-12-09T06:30:00Z");

  it("uses the message that was asked for", () => {
    expect(AGE_DOB_MISMATCH).toBe("Age and date of birth do not match.");
  });

  it("works out the age from the date of birth", () => {
    expect(ageFromDob("2021-01-01", today)).toBe(5);
    expect(ageFromDob("2006-12-09", today)).toBe(20);
    expect(ageFromDob("2006-12-10", today)).toBe(19);
    expect(ageFromDob("2999-01-01", today)).toBeNull();
    expect(ageFromDob("", today)).toBeNull();
  });

  it("shows one age: the date of birth first, then the stored age", () => {
    expect(currentAge(19, "2021-01-01", today)).toBe(5);
    expect(currentAge("34", "", today)).toBe(34);
    expect(currentAge(null, null, today)).toBeNull();
  });

  it("allows a year of difference and no more", () => {
    expect(dobMatchesAge("19", "2006-12-09", today)).toBe(true);
    expect(dobMatchesAge("21", "2006-12-09", today)).toBe(true);
    expect(dobMatchesAge("22", "2006-12-09", today)).toBe(false);
    expect(dobMatchesAge("19", "2021-01-01", today)).toBe(false);
    expect(dobMatchesAge("", "2021-01-01", today)).toBe(true);
  });

  it("stops the sir's bug before it is sent: age 19 with a date of birth in 2021", () => {
    const errors = ageDobErrors("19", "2021-01-01", today);
    expect(errors.mismatch).toBe(AGE_DOB_MISMATCH);
    expect(hasAgeDobError(errors)).toBe(true);
    expect(hasAgeDobError(ageDobErrors("19", "2006-06-01", today))).toBe(false);
  });

  it("fills the age field from a date of birth, and leaves it when there is nothing to fill", () => {
    expect(ageFieldFor("2000-06-15", today)).toBe("26");
    expect(ageFieldFor("", today)).toBeNull();
    expect(ageFieldFor("2999-01-01", today)).toBeNull();
    expect(ageFieldFor("1800-01-01", today)).toBeNull();
  });
});
