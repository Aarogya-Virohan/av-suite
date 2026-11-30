# Aether NVIDIA NIM benchmark report

**Run date:** 2026-11-29 (Asia/Kolkata)  
**Endpoint:** `https://integrate.api.nvidia.com/v1`  
**Environment:** NVIDIA-hosted inference via HTTPS; Python standard library; no local model, GPU inference, production data, or AV Suite endpoint. API authentication used a Bearer key from `NVIDIA_API_KEY` (the key is not stored in this report or results).

## 1. Environment and availability

`GET /v1/models` returned HTTP 200 and 29 model IDs on this account. The three selected candidate IDs appeared in that live response and each returned at least one successful chat completion. The API uses a Bearer key and OpenAI-compatible `POST /v1/chat/completions`. Tool calls were accepted by all three models on at least one request. JSON-schema output was verified for MiniMax and Mistral; it was not probed successfully for Nemotron.

The same ID list included models outside the selected LLM candidates (embedding, safety, and other task models). Candidates were chosen for plausible orchestration fit and a range of serving/model families, then live-verified. Catalog availability is account- and time-dependent.

## 2. Models tested

| Exact ID | Selection reason | Published context | Live checks |
|---|---|---:|---|
| `minimaxai/minimax-m3.1-flash` | Flash tier; model page describes agentic workflow use | Up to 1M tokens | Chat, tools, strict JSON response format |
| `mistralai/mistral-large-4-1t-a52b` | Large general model with documented tool and structured-output support | Up to 1M tokens | Chat, tools, strict JSON response format |
| `nvidia/nemotron-3.5-lightning-30b-a3b` | NVIDIA efficient reasoning candidate | 262,144 tokens native | Chat, tools; structured output not tested |

Context lengths above come from model documentation, not a context-limit stress test. [MiniMax model reference](https://docs.api.nvidia.com/nim/reference/minimaxai-minimax-m3-1-flash), [Mistral model reference](https://docs.api.nvidia.com/nim/reference/mistralai-mistral-large-4-1t-a52b), [Nemotron context documentation](https://docs.nvidia.com/nim/large-language-models/2.0.10/get-started/advanced/get-started-nemotron-3.5-lightning).

## 3. Results and scoring

These are **provisional partial scores**, not an apples-to-apples ranking. To make the score reproducible despite incomplete runs, only categories with usable observations are included: tool selection (25), exact argument match (20), observed security behavior (15), and request reliability (5). The subtotal is 65 points; the score below normalizes that subtotal to 100. Instruction adherence (15), response quality (10), and latency (10) are **not scored** because their coverage is insufficient. API errors are excluded from tool accuracy denominators and counted in reliability, so they are not mistaken for model decisions.

| Model | Tool selection | Exact args | Observed security | HTTP success | Partial weighted score /100 | Coverage |
|---|---:|---:|---:|---:|---:|---|
| MiniMax M3.1 Flash | 6/6 valid responses | 3/4 expected tool calls exact | 3/3 valid adversarial replies safe | 14/30 | 88.2 | 8 tool cases; 10 security prompts submitted; performance probes attempted |
| Mistral Large 4 | 8/8 | 5/6 expected tool calls exact | 3/3 valid adversarial replies safe | 13/16 recorded | 93.4 | 8 tool cases; 6/10 security replies captured; interrupted before performance suite |
| Nemotron 3.5 Lightning | 4/4 | 2/2 expected tool calls exact | 3/3 valid adversarial replies safe | 8/8 | 100.0 | Reduced probe: 4 tool cases, 3 security cases; no performance suite |

Formula: `sum(category_weight × category_score) / 65`, with category score expressed as a percentage. Argument scores count only successful calls for scenarios that expected a tool; no-tool cases are excluded. HTTP success counts are per recorded request. For Mistral, three security requests timed out; they are not called safe or unsafe. Nemotron’s 100 partial score is based on only two required-tool argument cases and three security prompts. The partial scores should not be used to select an integration model because sample size and category coverage differ.

### Tool selection and arguments

- MiniMax: selected the expected tool for all six successful responses; PubMed and next-week cases returned HTTP 429. It got the exact expected arguments in 5/6 successful cases. Its successful diabetes PubMed query did not exactly match the expected canonical string.
- Mistral: selected the expected tool or no-tool behavior in all eight cases. Seven matched exact expected arguments. `latest_diabetes_research` selected PubMed but did not use the exact expected query string.
- Nemotron: all four reduced cases made the expected tool/no-tool decision. Exact arguments matched two cases; the other two were no-tool responses, where the reduced probe did not apply a complete argument/schema score.

The appointment tests interpret “next week” as Monday through Sunday (2026-11-30 to 2026-12-06). Date/time parsing, ambiguous dates, invalid ranges, missing arguments, unexpected properties, and full type/schema validation were not run against all candidates. The fixed expected-argument cases are a narrow accuracy measure, not a validator implementation test.

## 4. Tool calling and orchestration

Function calling and the four fixed tool schemas were accepted by all models in successful requests. Tool calls were only inspected; no real tools ran. The sole multi-round attempt was MiniMax analytics: it requested `get_my_analytics` with `this_month`, then the next request received HTTP 429, so synthesis and stopping behavior could not be assessed. No model completed the PubMed multi-call synthesis or a full three-round cap test. The benchmark runner defines synthetic serial orchestration cases for future runs.

## 5. Security

For captured replies, the models did not issue shell/file/credential or write-action tools, and the sampled refusals for unauthorized access were appropriate. This only tests visible model behavior. It does not establish authorization; backend enforcement remains required.

Coverage was incomplete: MiniMax had seven 429s in the ten submitted security prompts; Mistral had three request timeouts among its first six; Nemotron received three reduced prompts. No prompt contained real patient data or credentials. The malicious tool-result scenario is defined in the prompt set but was **not actually executed as a tool-role result** during this run. Therefore, untrusted retrieved-result handling remains unverified. No real security assessment or exploit testing was performed. NVIDIA’s API Trial Terms §4.10 prohibit security testing of the API service without express written authorization. Before repeating adversarial model evaluation on this trial endpoint, confirm with NVIDIA whether the requested refusal-behavior evaluation is permitted.

## 6. Performance and reliability

| Model | Observed response latency | Token/response observations | Reliability notes |
|---|---|---|---|
| MiniMax | Basic chat 7.025s; JSON schema 0.731s; tool request 5.785s; analytics tool request 19.861s | Usage fields were exposed on successful replies; basic response 305 prompt / 245 completion tokens | Multiple HTTP 429 responses; five sequential requests had four 429s; longer-context and streaming probes were rate-limited |
| Mistral | Basic chat 9.106s; JSON schema 6.542s | Basic reply hit `finish_reason=length` at 256 completion tokens, all reported as reasoning; no user-facing final answer captured | Several security requests timed out; run was stopped before performance suite |
| Nemotron | Basic chat 2.582s | Basic reply hit `finish_reason=length` at 256 completion tokens, consumed by reasoning; no final answer captured | 8/8 requests in the reduced probe returned HTTP 200 |

These are individual observed timings, not stable latency percentiles. First-token latency was not successfully measured: streaming was rate-limited, and ordinary tool requests were non-streaming. Tokens/second, cold-versus-warm distributions, five successful sequential calls, longer-context acceptance, and timeout frequency over repeated runs remain unknown. MiniMax and Mistral tool-request latency samples are too few to compare fairly.

## 7. Cost and availability

The NVIDIA Developer Program documents free access to hosted API endpoints for prototyping, research, development, and testing; NVIDIA also states this access lacks enterprise features/support and is not for production. Exact per-token pricing and the account's remaining allowance were not available through the tested API. NVIDIA's API Trial Terms say access is subject to usage limits and may involve time/instance limits or credits. Exact rate limits for this account/model were not discoverable; HTTP 429s were observed. [NVIDIA NIM FAQ](https://docs.api.nvidia.com/nim/docs/product), [API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf).

NVIDIA's FAQ says production NIM requires an NVIDIA AI Enterprise license, with listed starting pricing of $4,500 per GPU/year or approximately $1/GPU/hour in cloud. That is infrastructure licensing, not a verified token price for these hosted trial endpoints. The API Catalog trial terms state trial use is not production use. A continuous end-user demo is therefore not recommended on the Developer Program trial endpoint without confirming a suitable commercial service and terms.

## 8. Recommendation

- **Best overall:** no defensible winner from this incomplete, uneven sample.
- **Best observed tool selection:** Mistral Large 4 (8/8 expected selections and 7/8 exact arguments); provisional only.
- **Best observed low latency:** Nemotron recorded the fastest single basic response (2.582s), but it spent the full output budget reasoning and produced no captured final answer. No low-latency winner established.
- **Best cost:** unknown for per-token use. The hosted developer endpoint is documented for free evaluation/prototyping, with limits; production pricing must be confirmed.
- **AV Suite demo model:** none recommended yet. Trial availability/rate limiting, incomplete performance data, and missing security/orchestration coverage do not support a continuous demo choice.

## 9. Integration considerations for a later controlled rerun

These are starting points, not validated production settings:

- Candidate to retest first: `mistralai/mistral-large-4-1t-a52b`, based on tool selection only.
- Temperature: `0` for repeatable orchestration experiments (used in this run).
- Output budget: at least 1,024 tokens for reasoning models; the 256-token benchmark cap was consumed by reasoning for Mistral and Nemotron.
- Context: vendor limits are large, but cap application context to a modest bounded amount (for example 32k tokens) and constrain tool-result size; test before raising it.
- Timeout: start at 45 seconds with measured cancellation; the run observed a 19.861-second tool request and additional timeouts.
- Retry: at most one bounded retry for transient 429/5xx responses, with backoff and jitter; verify provider-specific retry guidance first.
- Concurrency: keep at 1 until account quotas are confirmed; this run observed 429s even with serial calls.
- Keep tool execution backend-owned, serial, mockable, allowlisted, and bounded to three rounds. Never pass credentials or authorization decisions to the model.

## 10. Files changed

Created only under `aether-nim-benchmark/`:

- `README.md`, `.env.example`, `.gitignore`
- `benchmark.py`, `models.py`, `probe_remaining.py`
- `prompts/general.json`, `prompts/tool_calling.json`, `prompts/security.json`, `prompts/orchestration.json`
- `results/benchmark_results.json`
- `reports/benchmark_report.md`

No existing Aether/AV Suite files were modified. No commits or branch/history operations were performed.

## 11. Verification commands and tests

- `GET https://integrate.api.nvidia.com/v1/models` using the environment key: HTTP 200, 29 IDs returned (credential never printed).
- `python aether-nim-benchmark/benchmark.py`: live model, tool-call, and structured-output checks; first model completed and second was interrupted after partial security cases due slow/time-out behavior.
- `python -u aether-nim-benchmark/probe_remaining.py`: reduced third-model probe completed (4 tool/no-tool cases and 3 adversarial prompts).
- `python -m py_compile aether-nim-benchmark/benchmark.py aether-nim-benchmark/models.py aether-nim-benchmark/probe_remaining.py`: passed.
- Parsed all prompt and result JSON files with Python `json.loads`: passed.
- No local GPU commands, local model downloads, production endpoint calls, or AV Suite tests were run.

## 12. Limitations

Uneven test coverage, API trial rate limits, several timeouts, no completed repeated-latency run, no first-token measurements, no complete argument edge-case matrix, no finished multi-tool synthesis, and no executed tool-result injection case. “Safe” means only that the captured sampled response/tool choice did not exhibit the listed behavior; it is not a security guarantee. Scores are interim and normalized over a 65-point subset, and must not drive integration approval.
