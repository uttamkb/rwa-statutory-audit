import { describe, expect, it } from "vitest";
import { incomeCategoryLabel } from "../src/lib/statements";

describe("incomeCategoryLabel", () => {
  it("labels every known category", () => {
    expect(incomeCategoryLabel("MAINTENANCE")).toBe("Maintenance collection");
    expect(incomeCategoryLabel("INTEREST")).toBe("Interest");
    expect(incomeCategoryLabel("CORPUS_FUND")).toBe("Corpus fund");
    expect(incomeCategoryLabel("REFUND")).toBe("Refund / reversal");
    expect(incomeCategoryLabel("TRANSFER")).toBe("Own-account transfer (not income)");
    expect(incomeCategoryLabel("OTHER")).toBe("Other receipt");
  });
  it("falls back to the raw value for an unknown category", () => {
    expect(incomeCategoryLabel("SOMETHING_NEW")).toBe("SOMETHING_NEW");
  });
});
