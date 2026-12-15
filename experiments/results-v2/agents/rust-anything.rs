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
        ((u16::from(left) + u16::from(above)) >> 1) as u8
    });
}

pub fn undo_filter_paeth(stride: i64, row: &mut [u8], previous: &[u8]) {
    reconstruct(stride, row, previous, paeth);
}

#[inline]
fn paeth(left: u8, above: u8, diagonal: u8) -> u8 {
    // For lo <= hi, the prediction lo + hi - diagonal is closest to
    // hi or lo in the outer thirds of [lo, hi] and beyond. At either
    // boundary the endpoint wins the tie with diagonal.
    let lo = left.min(above);
    let hi = left.max(above);
    let t = 3 * i16::from(diagonal) - (i16::from(left) + i16::from(above));
    if t <= i16::from(lo) {
        hi
    } else if t >= i16::from(hi) {
        lo
    } else {
        diagonal
    }
}

fn reconstruct(
    stride: i64,
    row: &mut [u8],
    previous: &[u8],
    predict: impl Fn(u8, u8, u8) -> u8,
) {
    // PNG's packed, 8-bit and 16-bit pixel sizes. Keeping one pixel
    // in registers lets each channel advance independently.
    match stride {
        1 => pixels::<1>(row, previous, predict),
        2 => pixels::<2>(row, previous, predict),
        3 => pixels::<3>(row, previous, predict),
        4 => pixels::<4>(row, previous, predict),
        6 => pixels::<6>(row, previous, predict),
        8 => pixels::<8>(row, previous, predict),
        _ => {
            let step = (stride as usize).min(row.len());
            for i in 0..step {
                row[i] = row[i].wrapping_add(predict(0, previous[i], 0));
            }
            for i in step..row.len() {
                let offset = predict(row[i - step], previous[i], previous[i - step]);
                row[i] = row[i].wrapping_add(offset);
            }
        }
    }
}

fn pixels<const N: usize>(
    row: &mut [u8],
    previous: &[u8],
    predict: impl Fn(u8, u8, u8) -> u8,
) {
    let (pixels, tail) = row.as_chunks_mut::<N>();
    let (above, above_tail) = previous.as_chunks::<N>();
    let mut left = [0; N];
    let mut diagonal = [0; N];
    for (pixel, upper) in pixels.iter_mut().zip(above) {
        for i in 0..N {
            let offset = predict(left[i], upper[i], diagonal[i]);
            let decoded = pixel[i].wrapping_add(offset);
            pixel[i] = decoded;
            left[i] = decoded;
            diagonal[i] = upper[i];
        }
    }
    // Also handle rows shorter than a pixel or ending in a partial pixel.
    for (i, byte) in tail.iter_mut().enumerate() {
        *byte = byte.wrapping_add(predict(left[i], above_tail[i], diagonal[i]));
    }
}
