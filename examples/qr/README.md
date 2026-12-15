# QR code encoding

The complete encoder path comes from [python-qrcode](https://github.com/lincolnloop/python-qrcode/tree/f92c007498d796e4825638b7d50c14ea51e5457a)
with its [upstream notices](LICENSE-qrcode). Each checked-in upstream Python
file is unmodified. This subset stops at a finished module matrix, including
its border. Image rendering and the command line are outside this example.

The implementation in [scores.rs](scores.rs) is a manual port. Its four
penalties correspond to the run-length, solid-block, finder-pattern and
dark-module checks in [util.py](qrcode/util.py). MorphProof generates the
bridge, tests the joined and separate boundaries and measures through the
encoder API. This separates the cost of packing a boolean matrix once from
packing it for each penalty. All code for input selection, error correction,
mask application and API output remains Python. The hand port and its repair
time must not be counted as an automatic translation.

```sh
morphproof migrate examples/qr/application.json --workload examples/qr/probe.json --plans 6 -o runs/qr
```

The fresh workload is [challenge.json](challenge.json). Require the complete
matrix bytes, version and width to match. Compare individual penalties too
because a wrong score need not change the winning mask.
