// Explicit hand port of python-qrcode's mask scoring contract, including
// its order of operations for percent. See LICENSE-qrcode in this directory.
fn lines(grid: &[u8], n: usize, mut score: impl FnMut(&[u8]) -> i64) -> i64 {
    let mut sum = 0;
    for row in grid.chunks_exact(n) {
        sum += score(row);
    }
    let mut column = vec![0; n];
    for x in 0..n {
        for (slot, row) in column.iter_mut().zip(grid.chunks_exact(n)) {
            *slot = row[x];
        }
        sum += score(&column);
    }
    sum
}

pub fn _lost_point_level1(grid: &[u8], n: usize) -> i64 {
    lines(grid, n, |line| {
        let mut result = 0;
        let mut length = 0;
        let mut previous = line[0];
        for &pixel in line {
            if pixel != previous {
                previous = pixel;
                length = 0;
            }
            length += 1;
            result += match length {
                5 => 3,
                6.. => 1,
                _ => 0,
            };
        }
        result
    })
}

pub fn _lost_point_level2(grid: &[u8], n: usize) -> i64 {
    let mut result = 0;
    for y in 1..n {
        for x in 1..n {
            let i = n*y+x;
            let color = grid[i];
            if grid[i-1] == color && grid[i-n] == color && grid[i-n-1] == color {
                result += 3;
            }
        }
    }
    result
}

pub fn _lost_point_level3(grid: &[u8], n: usize) -> i64 {
    // Read overlapping 11-bit windows. A finder-like pattern can end
    // at either side of a run of four white modules.
    lines(grid, n, |line| {
        let mut result = 0;
        let mut window = 0_u16;
        for (i, &pixel) in line.iter().enumerate() {
            window = ((window << 1) | u16::from(pixel)) & 0x7ff;
            if i >= 10 && matches!(window, 0b10111010000 | 0b00001011101) {
                result += 40;
            }
        }
        result
    })
}

pub fn _lost_point_level4(grid: &[u8], n: usize) -> i64 {
    let dark = grid.iter().map(|&x| i64::from(x)).sum::<i64>();
    let proportion = dark as f64 / (n * n) as f64;
    let rating = ((proportion * 100.0 - 50.0).abs() / 5.0) as i64;
    rating * 10
}

pub fn lost_point(grid: &[u8], n: usize) -> i64 {
    _lost_point_level1(grid, n) + _lost_point_level2(grid, n)
        + _lost_point_level3(grid, n) + _lost_point_level4(grid, n)
}
