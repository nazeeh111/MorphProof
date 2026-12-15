# First source holdouts

Frozen at [5ee7abe](https://github.com/nazeeh111/MorphProof/commit/5ee7abe76fcfd535175f46464035cea171e61cf7)
before reading either source. The source files, original license texts, input
generators, probe and fresh calls, selection records, compile outcome and
failure reports are public. No executable is included. Reproduce from that
revision with [holdout.py](../../holdout.py) and the pinned checkouts below.
Use a fresh directory for every run.

| Repository API | Outcome on the unmodified first evaluation |
| --- | --- |
| [TheAlgorithms/Python, mean](mean/result.json) | Matching six development and ten fresh calls. Packing lists was costly. No timing pair won on the fresh run. Retained CPython. |
| [keon/algorithms, max_subarray](subarray/result.json) | Fallback path under dynamic_programming. Unsupported assignment. The planned float workload also violates the function's integer contract. Invalid domain, no correctness credit. |

Zero of two source selections switched. Only one had an eligible input
domain. Neither was a complete application migration. Original MorphProof
declined both modules before executing the comparison. The original schema
also capped lengths at 256, excluding the long mean workload. Both runs used
CPython 3.12.13 and Rust 1.100 on the same shared Darwin arm64 host. Treat
elapsed timings as noisy. The new integer development example, if used,
must stay separate from the frozen float result.

```sh
git clone https://github.com/nazeeh111/MorphProof.git study
cd study
git checkout --detach 5ee7abe76fcfd535175f46464035cea171e61cf7
mkdir -p runs
git clone --no-checkout https://github.com/TheAlgorithms/Python.git runs/mean
git clone --no-checkout https://github.com/keon/algorithms.git runs/subarray
git clone . runs/v1
git -C runs/v1 checkout --detach 680509fdac5756570812fac6f86f41438d710457
export PYTHONPATH="$PWD/src"
python experiments/holdout.py mean runs/mean runs/check-mean --original runs/v1
python experiments/holdout.py subarray runs/subarray runs/check-subarray --original runs/v1
```
