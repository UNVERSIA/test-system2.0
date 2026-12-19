/** Round display noise only. Source values remain unchanged for audit and calculation. */
export function reading(value: string | number | null | undefined, missing = "—") {
  return typeof value === "number" ? String(Number(value.toPrecision(8))) : value ?? missing;
}

export function isHeld(sample: string | null | undefined, frame: string | null | undefined) {
  return Boolean(sample && frame && Date.parse(sample) < Date.parse(frame));
}
