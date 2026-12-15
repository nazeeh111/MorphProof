export function calibrate(x) {
  return (x - 0.125) * 2.5;
}

export function magnitude(x) {
  return Math.abs(x);
}

export function energy(x) {
  return x * x;
}

export function frame(values) {
  return values.map(calibrate).map(magnitude).map(energy);
}
