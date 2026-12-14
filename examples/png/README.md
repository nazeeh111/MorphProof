# PyPNG decoder workload

[PyPNG](https://github.com/drj11/pypng/blob/c59773786453f713889c9d7f8923c7921c5dfd80/code/png.py)
is the complete upstream module. The file retains its copyright notices and MIT
license. Its SHA-256 is
`557d77647d4d726b6413dc92ae3019ddb7a0d5687493e5645ae8222f94c39a2d`.

From the checkout root, `python examples/png/run.py` prints dimensions and a digest
of every decoded pixel. The measured API receives compressed PNG bytes and
returns dimensions, channel count and all RGB bytes. It runs PyPNG's chunk
parser, decompression, unfiltering, conversion and row assembly. The two
redistributable fixtures use all four predictive filters and exercise the
first-row path. They are generated images, with no photographic corpus or
coverage of all formats implied. Run `python examples/png/images.py` to emit
the probe JSON. A different zlib version can produce different compressed bytes.
Use the checked-in inputs for comparisons.

```sh
morphproof survey examples/png/application.json --workload examples/png/probe.json -o runs/png-profile
(cd examples/png && rust-anything profile --json --lang python . -- python run.py)
```

The second command is optional. It uses the same original workload with
[Rust Anything](https://github.com/erkamyaman/rust-anything/tree/364522b84fa73233fee1b0fea95ea789bc3ee588)
6.1.0. Its profiling interval also includes the script's input decoding and printing.
