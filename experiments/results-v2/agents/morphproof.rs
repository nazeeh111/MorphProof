// Keep the last decoded pixel and the one above it in independent byte
// lanes. The fixed widths let the compiler unroll the inner loop and
// discard the above-row reads entirely for Sub.
#[inline]
fn restore_pixels<const N: usize>(
    row: &mut [u8],
    previous: &[u8],
    predict: impl Fn(u8, u8, u8) -> u8,
) {
    let mut left = [0u8; N];
    let mut corner = [0u8; N];
    for (pixel, above) in row.chunks_exact_mut(N).zip(previous.chunks_exact(N)) {
        for i in 0..N {
            let value = pixel[i].wrapping_add(predict(left[i], above[i], corner[i]));
            pixel[i] = value;
            left[i] = value;
            corner[i] = above[i];
        }
    }
}

#[inline]
fn restore(
    stride: usize,
    row: &mut [u8],
    previous: &[u8],
    predict: impl Fn(u8, u8, u8) -> u8,
) {
    if row.len() % stride == 0 {
        match stride {
            1 => return restore_pixels::<1>(row, previous, predict),
            2 => return restore_pixels::<2>(row, previous, predict),
            3 => return restore_pixels::<3>(row, previous, predict),
            4 => return restore_pixels::<4>(row, previous, predict),
            6 => return restore_pixels::<6>(row, previous, predict),
            8 => return restore_pixels::<8>(row, previous, predict),
            _ => {}
        }
    }

    // Arbitrary strides and partial pixels, including rows shorter than a pixel.
    for i in 0..stride.min(row.len()) {
        row[i] = row[i].wrapping_add(predict(0, previous[i], 0));
    }
    for i in stride..row.len() {
        let prediction = predict(row[i - stride], previous[i], previous[i - stride]);
        row[i] = row[i].wrapping_add(prediction);
    }
}

pub fn undo_filter_sub(stride: i64, row: &mut [u8], previous: &[u8]) {
    restore(stride as usize, row, previous, |left, _, _| left);
}

pub fn undo_filter_up(stride: i64, row: &mut [u8], previous: &[u8]) {
    let _ = stride;
    for (value, &above) in row.iter_mut().zip(previous) {
        *value = value.wrapping_add(above);
    }
}

pub fn undo_filter_average(stride: i64, row: &mut [u8], previous: &[u8]) {
    restore(stride as usize, row, previous, |left, above, _| {
        ((u16::from(left) + u16::from(above)) >> 1) as u8
    });
}

#[inline]
fn paeth(left: u8, above: u8, corner: u8) -> u8 {
    // The midpoints between corner and each endpoint decide which byte
    // is nearest to left + above - corner. Rearrange the two tests so
    // equality selects the endpoint, as Paeth prefers either to corner.
    let low = left.min(above);
    let high = left.max(above);
    let t = 3 * i16::from(corner) - i16::from(above) - i16::from(left);
    let candidate = if t <= i16::from(low) { high } else { corner };
    if t >= i16::from(high) { low } else { candidate }
}

pub fn undo_filter_paeth(stride: i64, row: &mut [u8], previous: &[u8]) {
    restore(stride as usize, row, previous, paeth);
}
