export function intensity(x: number): number {
  return Math.abs((x - 0.125) * 2.5);
}

export function frame(values: Float64Array): Float64Array {
  return values.map(intensity);
}
