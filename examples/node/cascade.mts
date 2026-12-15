export function calibrate(x: number): number {
  return (x - 0.125) * 2.5;
}

export function magnitude(x: number): number {
  return Math.abs(x);
}

export function energy(x: number): number {
  return x * x;
}

export function frame(values: Float64Array): Float64Array {
  return values.map(calibrate).map(magnitude).map(energy);
}
