# DSpark draft hits HIP 719 (device fault) inside a single draft kernel on RX 9070 XT / Windows

Report for `SaloQT/rdna4-amd-infer`, prepared from a reproducible incident on one machine.
Every claim below is backed by a log or a diagnostic capture listed at the end.

## Environment

- GPU: AMD Radeon RX 9070 XT 16 GB (gfx1201), driver 32.0.32029.2010 (Windows WDDM)
- OS: Windows 11, PowerShell 7.5+
- Engine: upstream `main` at `43abb7f3d59d1c2db78e8042734f32c8197fb822`, built with `build-win.sh`
  (ROCm SDK 10.1.0 user packages, amdclang 24, `gfx1201`), stock upstream binary sha256
  `06d6c8b2b14089429f242f93da6a62a5a87eeed255eca43551a71e8af54c2c21`
- Model: `Inkling-2-Mini-AD-IQ3_XXS-fast.gguf` (AtomicChat rev `309509848b3151419aa26d069eb03db57fd29a00`,
  `output.weight` requantized Q8_0 -> Q4_K) + draft `Inkling-2-Mini-DSpark-Q4_K.gguf`
- Serve flags: `--backend gpu --ctx 262144 --chunk 512 --think-temp 1.0 --top-k 20
  --dry-multiplier 0.8 --dry-base 1.75 --dry-allowed-length 24 --tool-temp 0 --effort high
  --dspark <draft.gguf> --draft 5 --draft-pmin 0.6`
- Engine env: `IE_DS_ROPE_OTF=1 IE_DS_SPLIT=1 IE_DS_SHORTLIST=1 IE_DS_GLOB_WIN=8192
  IE_INK_GLOB_KV=q4rot IE_INKLING_Q8_REPACK=0 IE_CACHE_CKPT=2 IE_CACHE_EVERY=0
  IE_DISK_QUEUE_GB=0.125 IE_DISK_PINNED_GB=0.125 IE_DISK_RAM_GB=0`
- VRAM at crash time: about 15.5 of 16 GiB dedicated used (the desktop holds the rest)
- Workload: an 11-request replay of a real OpenCode coding session (25,290 .. 45,994 prompt tokens,
  streaming, tool calls in the bodies, fixed seeds). The replay sends the recorded requests in order
  over HTTP; no tool is executed. Crash rate with the draft enabled: 5 crashes in 8 full replays.

## Symptom

With the DSpark draft enabled, the engine dies with `HIP error 719 (unspecified launch failure)`
at varying host call sites, and Windows records `LiveKernelEvent 141` (video engine timeout) and
`117`. The same workload without the draft completes 16 of 16 requests, survives engine restarts,
and has run for days of daily use without a single fault.

## Repro

```powershell
# from the workbench root, against a test engine with the flags/env above on port 8095
pwsh scripts/replay-inkling-incident.ps1 -Incident <incident-folder> -Port 8095
```

The original run logs and recorded request history are retained privately and are not part of this
repository. A local incident replay with the same engine and request history reproduces the fault.
Crash sites vary:
`H.Memcpy(res, b->ds.argmax, 8u, D2H)`, `H.StreamSynchronize(cur_stream)`, and a later
`H.ModuleLaunchKernel` (an earlier asynchronous fault surfacing at the next call). Crash turns
cluster just past multiples of 4,096 prompt tokens (41,333 / 45,994), and one crash surfaced about
1,450 generated tokens into a turn whose prompt was 45,994 tokens (decode position 47,442).

## The diagnostic capture (the important part)

With the per-dispatch fence build (every draft launch followed by `StreamSynchronize`), the crash
still happened, at the fence itself: `HIP error 719 in H.StreamSynchronize(stream) at
src/hip.c:4644 (ds_diag_fence)`. The file-backed dispatch ring survived the process exit and names
the dispatch that was in flight:

```
+ seq=158614 pos=47442 draft=3 op=seed-host-to-device
+ seq=158615 pos=47442 draft=3 step=0 op=ie_dspark_concat_q8_zsync_r5 grid=20x1x1
? seq=158616 pos=47442 draft=3 step=0 op=ie_dspark_gemv_q4k_zsync_r5 grid=96x1x1   <- in flight at the fault
```

`ie_dspark_gemv_q4k_zsync_r5` is the RNN-projection GEMV (rnn_rows 768 -> 96 groups of 8 rows),
draft step 0, right after a fence-confirmed completed `concat`. One decode step earlier, at
position 47,441, the identical kernel, grid and step completed cleanly. The kernel was running
alone: the fences drained all prior work (`prior-device-work` `DeviceSynchronize` at draft begin)
and every earlier dispatch in the draft is marked completed (`+`).

## What this rules out

- The disk prompt cache: the fault also happens with the disk cache disabled entirely
  (`IE_DISK_CACHE` unset), at a different turn.
- Host-side pipelining races inside the draft loop: per-launch `StreamSynchronize` fences
  (the diagnostic build) do not prevent the fault (1 crash in 3 fenced replays, same rate class
  as unfenced).
- The multi-stream `ds_ctx` overlap: `IE_DS_OV_MODE` is unset, so `ov_mode` is 0 and
  `ctx_stream` is never created; the ctx work runs inline on the main stream.
- Draft KV VMM growth: all draft layers here are windowed (caps 2048/16384/2048 < full cap), so
  the draft KV arrays are plain `H.Malloc` allocations and `ds_kv_ensure` is inert; the VMM grow
  path only maps the main model KV, which the draft kernels never touch.
- Garbage token ids from the sampler reaching an embedding gather: the host validates every run's
  tokens against the vocabulary (`ie_die("token %u >= vocab %u")`) before any kernel launch.

## What it points to

A device-side fault inside the zsync draft kernel sequence while it executes with valid
arguments: the kernel was dispatched alone, after a completed predecessor, with fixed device
allocations as operands (weights, `cat_q8`, `raw768`, `state`), and the machine's VRAM sits at the
dedicated-memory boundary (about 15.5/16 GiB) where WDDM starts paging allocations to shared
memory. Candidate causes, in the order we would look: a toolchain-generated code path in
`ie_dspark_gemv_q4k_zsync_r5` / `ie_dspark_concat_q8_zsync_r5` (amdclang 24, `-O3`,
`amdgpu-flat-work-group-size 256,256`) that faults under specific wave occupancy; an
instruction/LDS condition hit at specific draft states; or a driver interaction between VMM
(main-KV `hipMemMap` growth, which fires every 4,096 positions) and shader waves in flight.
The fault needs the draft pipeline: with the draft disabled the identical workload, engine
binary, kernels, cache and VRAM pressure run for hours without a fault.

## Resolution tested on 2026-12-03

The fault pattern was reproduced through the draft prologue, Markov loop, samplers, snapshot
pipeline, H38 overlap, VMM growth, and both the zero-sync and legacy host loops. Guards for invalid
tokens, alternate topk kernels, fused-kernel fallbacks, disabling the split head, pre/post mapping
device synchronizations, pre-touching mapped chunks, and disabling VMM growth did not eliminate it.
A full inference-only launch fence passed once but is a diagnostic and costs about 2x.

The changing factor that held is the placement of DSpark's `markov.w1.weight`, a 54.7 MB Q8_0
embedding table that was deliberately pinned in host memory and read directly by GPU kernels during
every draft step. Keeping the same bytes in VRAM instead removes the fault:

- Zero-sync full replay: **8/8 passes**, 11/11 HTTP requests each, tracing off in the final runs.
- Legacy full replay: **3/3 passes**, 11/11 each.
- Fixed-work A/B, first recorded request capped at 128 output tokens, 5 alternating runs per side,
  no tracing, no failures: pinned host **121.2 tok/s** median (119.0-122.1); VRAM **136.7 tok/s**
  median (135.7-137.5), about **12.8% faster**.
- Production startup with the patched host: DSpark drafts 5, stock kernel module unchanged,
  3.95 GB VRAM free; first live request 138.9 tok/s, 1.94 accepted tokens/step.

Patch: `rdna4/patches/dspark-w1-vram.patch` (one-line default in `model.c`; rollback
`IE_DS_W1_HOST=1`). This is empirical: it changes no kernel arithmetic and points at a WDDM/driver
interaction with GPU reads of pinned host allocations under the DSpark context/draft mix, not at a
bad index in a draft kernel.

Deployed version: `main-43abb7f-dspark-w1vram.1`, host sha256
`faa5fac964e82dbb3c660055938be729bf27cb653aa02962fb25807ed3d4efb2`, stock kernel module sha256
`3bfcb7559ac8c88a6a90e8dee9d9b2d03979c03bade7680b95a787ff621e430c`. Source commit `5855b59`.
The previous widget environment was archived privately for rollback.

## Historical mitigation

Before this fix, the deployment ran the same engine without `--dspark`/`--draft` (direct GPU
generation, about 109 tok/s). That profile remains available by removing the DSpark arguments.

## Artifacts

- `scripts/replay-inkling-incident.ps1` — the bounded local incident replay driver
- `rdna4/patches/dspark-w1-vram.patch` — the verified source change

Detailed engine logs, dispatch rings and the original encrypted request history remain private and
are not distributed with this repository.
