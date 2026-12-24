export function lensSource(
  pointer: { x: number; y: number },
  box: { w: number; h: number },
  rotationDeg: 0 | 90 | 180 | 270
): { x: number; y: number } {
  const x = Math.min(1, Math.max(0, pointer.x / box.w));
  const y = Math.min(1, Math.max(0, pointer.y / box.h));
  switch (rotationDeg) {
    case 90:
      return { x: y, y: 1 - x };
    case 180:
      return { x: 1 - x, y: 1 - y };
    case 270:
      return { x: 1 - y, y: x };
    default:
      return { x, y };
  }
}
