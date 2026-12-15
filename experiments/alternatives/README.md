# Strong library alternatives

These modules use the same public function, input format, typed observation
and workload as each Python application. The panel includes application
time, process overhead and paired raw samples. Installing a library alone
does not count as a valid alternative. Output, arguments and live state
must match for every call.

- The array alternative uses NumPy ufuncs with one reusable result array.
  The reference is already vectorized.
- The stream passes the previous level to SciPy's native filter and uses
  NumPy for calibration, absolute values and a peak ignoring NaNs.
- Pillow decodes each RGB PNG through its PNG plugin. Claim compatibility
  only for the RGB inputs measured, excluding other PNG formats and
  unrelated metadata.
- The QR example requires the same version, matrix and mask. No alternate
  encoder with a demonstrated equivalent mask policy is assumed.
- The post-holdout integer example compares with an independent NumPy
  prefix-sum and running-minimum algorithm in signed 64 bits. The declared
  bounds make the prefix sums and differences representable.

- The Node sensor has a [handwritten indexed loop](node-sensor.mjs). It
  handles the public sensor example only. See [the three-way procedure](../../docs/node.md#a-stronger-local-baseline).
