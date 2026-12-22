# Benchmarks

Run them on your own computer:

```bash
stem-tutor bench                  # prints a table like the one below
stem-tutor bench --json out.json  # for comparing computers
```

The tools answer the golden questions, and the search runs over a made-up library of
about 6,000 passages. With a model installed, it also times the first token, whole
answers and tokens per second.

## Results

stem-tutor 0.8.0 on Apple M2 (8 cores, 8.0 GB RAM), Darwin 25.6.0, Python 3.12.16

| What | p50 | p95 | Runs |
|---|---:|---:|---:|
| tools: chemistry | 0.067 ms | 0.27 ms | 340 |
| tools: math | 7.092 ms | 19.165 ms | 280 |
| tools: cs | 0.006 ms | 0.008 ms | 80 |
| index: 6,201 passages | 1005.8 ms | 1005.8 ms | 1 |
| search: 6,201 passages | 11.373 ms | 20.368 ms | 220 |

No language model was measured: none is installed.

Peak memory of the backend process: 121 MB

Times vary with what else the computer is doing: repeated runs on this one differed by
up to a factor of two. The p95 of whole answers and tokens per second for each model
will be added once they have been measured on real hardware.
