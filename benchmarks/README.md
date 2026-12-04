# Inkling 2 Mini benchmarks

Measurements from November 25 and 26, 2026 on Windows 11 with a 16 GB Radeon RX 9070 XT. The workload was a real data-analysis session for a wearable device. The CSV files contain only counters and timings. Each profile records its own requests and cache state.

| Profile | Requests | Input tok/s | Output tok/s | Median TTFT (s) |
| --- | ---: | ---: | ---: | ---: |
| llama.cpp, existing history | 26 | 165.4 | 18.4 | 6.289 |
| llama.cpp, cold run | 3 | 56.2 | 34.1 | 61.338 |
| RDNA4, f16 KV, no draft | 41 | 4,042.3 | 88.7 | 0.749 |
| RDNA4, q4rot with DSpark | 69 | 4,080.0 | 146.1 | 0.415 |
| RDNA4, DSpark with VRAM reserve, replay | 3 | 1,359.6 | 94.6 | 27.880 |
| RDNA4, q4rot without draft, installed profile | 2 | 4,635.6 | 113.4 | 2.387 |

Generate the table with `python scripts/summarize-benchmark.py`. Input and output throughput are the sum of tokens in that phase divided by the sum of phase times. TTFT is the per-request median. Runs combine different engines, quantizations, cache states, and conversation lengths. They are useful for comparing profiles actually tested and for deciding which variable to measure in isolation.

## Long context

[context-sweep.csv](context-sweep.csv) records the actual tokenized size, cached portion, prefill, and generation. In the load test, the **253,970-input-token** point produced **74.6 tok/s**. At **319,567** and **384,970**, output fell to **29.3** and **16.5 tok/s**, respectively. The useful size was chosen together with the output reserve. Copilot's 256K profile advertises **237,568 prompt tokens** and **24,576 output tokens**. Long load tests do not establish recall coverage for arbitrary text.

In the recall check, the **253,972-token** run recovered all three seeded keys and finished at **20.1 tok/s**. Calibration and the load sweep used different requests. Compare their modalities separately when resuming tests.

## Reproducing a comparison

### IQ4 verification kernel

With six tokens and four rotating weight sets (251 MB total), the `r87-iq4` kernel delivered **1.031× to 1.064×** the performance of `r87` on the RX 9070 XT. Each factor is the median of 15 measurement pairs, alternating which version runs first. Outputs matched bit for bit. Cases with reused weights are reported separately. [First run](iq4-backport-9070xt.json) · [Repeat](iq4-backport-repeat-9070xt.json)

To repeat with the two verified module copies:

```powershell
python benchmarks/iq4_verify_bench.py PATH_TO_R87_MODULE PATH_TO_R87_IQ4_MODULE --out work/iq4-run.json
```

The initial exploration compared R87 with the full-revision module `43abb7f3d59d1c2db78e8042734f32c8197fb822`, using a single weight set. The JSON preserves that earlier run's hashes and timings. Conversation-test tok/s for that revision use the `main-ds-lean` profile. [First run](iq4-verify-9070xt.json) · [Full-backend tests](decode-9070xt.csv)

### DSpark generation on the RX 9070 XT

On November 30, a real tool turn was replayed and the model was asked to write a Go function from that history. The sustained-writing test caps each sample at 3,072 tokens. The implementation test lets the response finish. Output tokens counted by the server include reasoning, text, and tool arguments. Total time includes the initial wait. [Per-request measurements](decode-9070xt.csv)

The profiles use the same IQ3_XXS-fast model, 262,144 physical context, batch 512, and global q4rot KV. `r87` is the installed engine without the draft. `r87-ds` adds DSpark with five proposals per step. Profiles with `lean` also disable the 326 MiB auxiliary Q8 copy. `main` refers to revision `43abb7f`. Calibration tool calls use temperature zero and seed 42. Code writing and historical turn replays use temperature one.

The `edge` row uses 235,591 input tokens. The `long-run1` run starts from an already restored 200K context. In `candidates` the engine must load almost all 235K. The `output_tok_s` column measures generation only and supports comparison across those rows. Comparing time to first token requires accounting for how many tokens came from cache.

With the R87 engine, generating 3,072 tokens over 22,725 input tokens went from 27.76 to 23.56 seconds with DSpark and the Q8 copy disabled. At 235,591 tokens, the tool call went from 71.6 to 128.6 tok/s. The profile with the Q8 copy active fell to 37.5 tok/s at that point and 34.1 tok/s on the next short request. With the copy disabled, an additional test reached 96.2 tok/s at 260,172 tokens. That input exceeds the client's input budget and tests the space a response can occupy inside the engine.

Revision `43abb7f` with the same settings produced 133.1 tok/s in the 3,072-token writing test and 132.2 tok/s in the tool call at 235,591 tokens. Six historical turns, including the one that previously ended with HIP 719, completed on both revisions. Tool arguments and response length can change with sampling.

### Agent switching

On November 30, two consecutive real turns were replayed through the OpenCode relay, with a request from another agent between them. For the long test, the first tool result was expanded with four copies of captured results. The main turn reached 200,240 tokens and its continuation reached 200,737. Each profile started with an empty cache, used the same IQ3_XXS weights, 262,144 context, temperature zero, and seed 42. The repeat requested batches of 1,024 and the engine adjusted them to 512. The SATA run used a 512-token output limit. The NVMe and reference runs used 24,576. Generated tool arguments can differ between a cold prefill and a restored cache. [Per-turn measurements](context-switch.csv)

1. Use a disposable copy of the same checkout and prepare the same workload on both engines.
2. Restart or clear the cache for cold measurements. Keep an identical prefix for warm measurements and record cached tokens.
3. Record total prompt, evaluated prompt, prefill time, output tokens and time, TTFT, and total time per request. Document the GGUF, backend, physical capacity, client budget, and DSpark setting.
4. For the long limit, increase input with a fixed output budget. Add recall keys at known positions to validate more than prompt acceptance.

## OpenCode on the RX 9070 XT, December 1, 2026

Requests from a real Copilot configuration session were reconstructed with OpenCode 2.4.3, its tools, and the results it had saved. The reconstruction produced one token less per input. The model generated real tool calls; the test client validated the arguments without applying them to the machine again. The run kept 262,144 context tokens, 24,576 output tokens, and `xhigh` effort. The seeds of the two historical incidents are unknown.

| Engine and profile | Completed requests | Result |
| --- | ---: | --- |
| `main@43abb7f` with DSpark | 4/5 | HIP 719 at 41,333 tokens, Windows 141 and 117 |
| Same engine with DSpark, H17, and zsync disabled | 10/11 | HIP 719 at 45,994 tokens |
| Same engine with direct GPU generation and H17 disabled | 22/22 | Full sequence and seven restarts |
| Widget with that profile and the integrated host | 15/15 | 10,204 output tokens at 109.6 tok/s and 21 valid tool calls. Cold input at 4,564 tok/s |

The stable profile omits the DSpark draft. The comparison shows one way to avoid the hang on this workload. The asynchronous HIP error leaves open which kernel or driver defect originates it. Output throughput was calculated by dividing tokens by accumulated generation time. The CSV contains per-turn counters. [Measurements](opencode-9070xt-watchdog.csv)
