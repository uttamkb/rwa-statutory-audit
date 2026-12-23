import { describe, expect, it } from "vitest";
import { severityStyle, sortFindings } from "../src/lib/findings";

describe("sortFindings", () => {
  const f = (id: number, severity: string) => ({ id, severity });
  it("orders High, Medium, Low with ties by id", () => {
    const out = sortFindings([f(5, "Low"), f(3, "High"), f(2, "Medium"), f(1, "High"), f(4, "Odd")]);
    expect(out.map((x) => x.id)).toEqual([1, 3, 2, 5, 4]);
  });
  it("does not mutate the input", () => {
    const input = [f(2, "Low"), f(1, "High")];
    sortFindings(input);
    expect(input.map((x) => x.id)).toEqual([2, 1]);
  });
});

describe("severityStyle", () => {
  it("differs by severity and has a neutral fallback", () => {
    expect(severityStyle("High")).not.toBe(severityStyle("Low"));
    expect(severityStyle("weird").length).toBeGreaterThan(0);
  });
});
