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

### With a real model

stem-tutor 0.8.0 on a GitHub Actions runner (2 cores of an AMD EPYC 7763, 7.7 GB RAM),
Linux, Python 3.12.16. Qwen2.5 0.5B (Q4_K_M), 5 answers of up to 128 tokens:

| What | p50 | p95 |
|---|---:|---:|
| Time to first token | 2.8 s | 5.0 s |
| Whole answer | 7.5 s | 10.4 s |

Speed: 24 tokens per second (slowest: 22). Peak memory of the backend process: 677 MB.

A later run landed on a 4-core runner with the same processor type and 15.6 GB RAM: first token
1.5 s, whole answer 4.6 s, 44 tokens per second (all p50), 676 MB. The backend uses half
the cores by default, so that run had twice the threads. The model was also given its
prompt in chat format by then, so the two runs aren't a pure hardware comparison.

Qwen2.5 1.5B (Q4_K_M), on a runner with 4 cores of a faster processor (AMD EPYC 9V45) and
15.6 GB RAM: first token 1.9 s, whole answer 4.8 s, 35 tokens per second (all p50), with a
peak of 1.9 GB of memory.

## Reading the numbers

Times vary with what else the computer is doing: repeated runs on this one differed by
up to a factor of two. Five answers are
few for a p95, so treat it as the slowest one seen. Larger models and ordinary laptops
haven't been measured yet.
