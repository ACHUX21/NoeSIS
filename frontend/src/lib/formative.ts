/** Do not display unknown evidence as zero, or observed zero as unknown. */
export function feedbackValue(value: number | null): string {
  return value === null ? "unknown" : `${value} / 100`;
}
