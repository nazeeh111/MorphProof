export function intensity(x) {
  return Math.abs((x - 0.125) * 2.5);
}

export function frame(values) {
  return values.map(intensity);
}
