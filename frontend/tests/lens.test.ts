import { describe, expect, it } from "vitest";
import { lensSource } from "../src/lib/lens";

describe("rotated receipt magnifier coordinates", () => {
  it("uses normalized coordinates without rotation", () => {
    expect(lensSource({ x: 25, y: 70 }, { w: 100, h: 200 }, 0)).toEqual({ x: 0.25, y: 0.35 });
  });

  it("maps rotated corners to their source-image positions", () => {
    expect(lensSource({ x: 0, y: 0 }, { w: 100, h: 100 }, 90)).toEqual({ x: 0, y: 1 });
    expect(lensSource({ x: 0, y: 0 }, { w: 100, h: 100 }, 180)).toEqual({ x: 1, y: 1 });
    expect(lensSource({ x: 0, y: 0 }, { w: 100, h: 100 }, 270)).toEqual({ x: 1, y: 0 });
  });

  it("round-trips through four 90-degree rotations", () => {
    let point = { x: 0.23, y: 0.71 };
    for (let turn = 0; turn < 4; turn++) {
      point = lensSource(point, { w: 1, h: 1 }, 90);
    }
    expect(point.x).toBeCloseTo(0.23);
    expect(point.y).toBeCloseTo(0.71);
  });
});
