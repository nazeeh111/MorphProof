// Each byte position in a pixel depends on the same position in the
// preceding pixel. Keep these independent chains in registers for the
// pixel sizes used by PNG. Zero initial state supplies the left boundary.
fn pixels<const N: usize>(
    row: &mut [u8],
    previous: &[u8],
    predict: impl Fn(u8, u8, u8) -> u8,
) {
    let mut left = [0u8; N];
    let mut upper_left = [0u8; N];
    for (pixel, above) in row.chunks_exact_mut(N).zip(previous.chunks_exact(N)) {
        for i in 0..N {
            let p = predict(left[i], above[i], upper_left[i]);
            let value = pixel[i].wrapping_add(p);
            pixel[i] = value;
            left[i] = value;
            upper_left[i] = above[i];
        }
    }
}

fn reconstruct(
    stride: i64,
    row: &mut [u8],
    previous: &[u8],
    predict: impl Fn(u8, u8, u8) -> u8,
) {
    let d = stride as usize;
    if row.len() % d == 0 {
        match d {
            1 => return pixels::<1>(row, previous, predict),
            2 => return pixels::<2>(row, previous, predict),
            3 => return pixels::<3>(row, previous, predict),
            4 => return pixels::<4>(row, previous, predict),
            6 => return pixels::<6>(row, previous, predict),
            8 => return pixels::<8>(row, previous, predict),
            _ => {}
        }
    }

    // Arbitrary strides and short or partial pixels.
    let first = d.min(row.len());
    for i in 0..first {
        row[i] = row[i].wrapping_add(predict(0, previous[i], 0));
    }
    for i in d..row.len() {
        let p = predict(row[i - d], previous[i], previous[i - d]);
        row[i] = row[i].wrapping_add(p);
    }
}

pub fn undo_filter_sub(stride: i64, row: &mut [u8], previous: &[u8]) {
    reconstruct(stride, row, previous, |left, _, _| left);
}

pub fn undo_filter_up(stride: i64, row: &mut [u8], previous: &[u8]) {
    let _ = stride;
    for (byte, &above) in row.iter_mut().zip(previous) {
        *byte = byte.wrapping_add(above);
    }
}

pub fn undo_filter_average(stride: i64, row: &mut [u8], previous: &[u8]) {
    reconstruct(stride, row, previous, |left, above, _| {
        ((left as u16 + above as u16) >> 1) as u8
    });
}

#[inline]
fn paeth(left: u8, above: u8, upper_left: u8) -> u8 {
    let a = left as i16;
    let b = above as i16;
    let c = upper_left as i16;
    let low = a.min(b);
    let high = a.max(b);

    // The nearest candidate to a+b-c switches when c crosses the
    // one-third and two-thirds points between a and b. At either tie,
    // the endpoint takes priority over c, as in the distance test.
    let t = 3 * c - a - b;
    let p = if t <= low { high } else { c };
    (if t >= high { low } else { p }) as u8
}

pub fn undo_filter_paeth(stride: i64, row: &mut [u8], previous: &[u8]) {
    reconstruct(stride, row, previous, paeth);
}
