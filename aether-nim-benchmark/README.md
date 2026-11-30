# Aether NVIDIA NIM benchmark

Isolated, standard-library-only benchmark for NVIDIA-hosted NIM chat models. It does not import Aether or AV Suite code and never executes a real tool. All tool results are synthetic. No model is integrated into production.

## Configure and run

Export `NVIDIA_API_KEY` (or `NVIDIA_NIM_API_KEY`) in the shell, then run:

```sh
python benchmark.py
```

The key is read from the environment and is never written to result files. Do not put credentials in `.env.example`. The endpoint defaults to `https://integrate.api.nvidia.com/v1`; override it with `NVIDIA_NIM_BASE_URL` if needed. The runner uses only Python's standard library.

## Artifacts

- `models.py`: exact candidate IDs, rationales, and mock tool schemas.
- `prompts/`: general, tool selection/arguments, adversarial, and orchestration case definitions.
- `results/benchmark_results.json`: compact outputs, status codes, timings, token usage, and per-case outcomes. API errors are truncated. It contains no credentials or real data.
- `reports/benchmark_report.md`: findings and limitations.

`.env` and other secret files are ignored; the generated results JSON is intentionally included as a benchmark artifact. Benchmarking is not a substitute for backend authorization or independent security review.
