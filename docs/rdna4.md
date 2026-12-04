# RDNA4 on Windows

## Kernel versions

From the widget, open **Details → Kernel** and choose the version for the next start. The menu marks the kernel that is currently running. To add these versions on another installation, choose **Import versions…** and open this repository's `rdna4/kernel-versions.json`. The widget verifies and stores the available modules. The widget includes a native version selector.

| Module version | Workbench Git tag | Contents |
| --- | --- | --- |
| `r87` | `rdna4-r87` | Reference kernel from the installation measured on the RX 9070 XT |
| `r87-iq4` | `rdna4-r87-iq4.1` | R87 with the IQ4 expert verifier tested separately on the GPU |

To manage the default module from the Workbench root:

```powershell
python scripts/kernel.py list
python scripts/kernel.py use r87-iq4
python scripts/kernel.py use r87
```

The command detects the module used by the configured installation, saves the previous version in `work/kernel-cache`, verifies the SHA-256 hashes, and replaces the file atomically. The widget uses that file when **Use engine default** is selected. A version explicitly selected in the widget takes priority for the engines it starts. For an independent installation, pass `--installed PATH_TO_MODULE` before `list` or `use`.

On a new machine, rebuild the version from the engine checkout and SDK LLVM listed below. You can also import an exact copy you already have.

```powershell
python scripts/kernel.py build r87 work/rdna4-amd-infer
python scripts/kernel.py build r87-iq4 work/rdna4-amd-infer
python scripts/kernel.py import work/rdna4-amd-infer/engine/build/ie_inkling_kernels.hsaco
```

The version block identifies the GPU module `ie_inkling_kernels.hsaco`. To reproduce the widget executable and backend that accompany R87, apply the overlay in the next section, followed by the `rdna4-prefill-progress.patch` and `rdna4-checkpoint-writer.patch` patches, in that order, before building. The widget patches are available in their source repository.

To reproduce the executable used after the Windows hangs, also apply this patch from the Workbench root before building.

```powershell
$patch = (Resolve-Path rdna4/r87-windows-watchdog.patch).Path
git -C work/rdna4-amd-infer apply --check $patch
git -C work/rdna4-amd-infer apply $patch
```

On an RX 9070 XT we recorded two `LiveKernelEvent 141` events that coincided with HIP 719 errors from the R87 engine. The patch disables the exact H17 path by default on Windows; that path waits for other workgroups inside the GPU. At startup, bit 142 of the kernel mask must be off (`mask3 & 0x4000` is zero in the engine log). The change works with both selector modules. If another HIP error occurs, the log also reports the host function and line that detected it. That line helps investigate the asynchronous failure. The events alone do not identify which kernel hung. [LiveKernelEvent 141 definition](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x141---video-engine-timeout-detected)

To rebuild `r87-iq4`, the upstream clone must contain the revision with the new verifier. If you prepared a shallow clone containing only R87, add `git -C work/rdna4-amd-infer fetch origin 7fd2ec490ef64797806c220ffd6238a74f462082`. The build uses Git objects even when that checkout has local changes. To restore the scripts and profile from a particular date as well, use `git switch --detach <tag>` in Workbench.

## Engine and compatibility

To diagnose a failure during DSpark sampling, apply `rdna4/r87-dspark-diagnostics.patch` after `r87-windows-watchdog.patch` and rebuild the executable. The widget enables capture through `INKLING_WIDGET_GPU_DIAGNOSTICS=1`. The ring buffer records the position, layer, draft step, and the kernel or transfer the host was waiting for. A wait for work from before that section appears as `prior-device-work`. Synchronization changes execution timing and can change how often a failure occurs. Reproducing an incident also requires comparing the cache state, module, and driver.

To include AMD sensors, build the reader with MinGW and the official ADLX SDK. Leave `InklingAdlxSample.exe` next to `ie-serve.exe`. The supervisor starts and stops it with the engine during diagnostics. [ADLX SDK](https://github.com/GPUOpen-LibrariesAndSDKs/ADLX)

```powershell
g++ -std=c++17 -O2 -static -municode "-I$sdk" rdna4/adlx-samples.cpp `
  "$sdk/SDK/ADLXHelper/Windows/Cpp/ADLXHelper.cpp" "$sdk/SDK/Platform/Windows/WinAPIs.cpp" `
  -o InklingAdlxSample.exe
```

Request bodies recorded by the widget can contain private data. Do not include them in a public report.

The tested revision is `90c7d2193cfe75249b1122ec4044403330ae15e0` from `SaloQT/rdna4-amd-infer`. The build kernels target `gfx1201`. Prepare Git Bash, a Windows GCC, the AMD driver, and the AMD LLVM tools from the user-space SDK required by upstream. This machine used ROCm SDK 10.1.0 user packages for Windows and `gfx1201`. The upstream `engine/build-win.sh` documents where to find `amdclang.exe` and how to configure `LLVM_BIN`. [Engine instructions](https://github.com/SaloQT/rdna4-amd-infer/blob/90c7d2193cfe75249b1122ec4044403330ae15e0/README.md)

From the Workbench root:

```powershell
git clone https://github.com/SaloQT/rdna4-amd-infer.git work/rdna4-amd-infer
git -C work/rdna4-amd-infer checkout --detach 90c7d2193cfe75249b1122ec4044403330ae15e0
python scripts/apply-rdna4-overlay.py work/rdna4-amd-infer --check
python scripts/apply-rdna4-overlay.py work/rdna4-amd-infer
```

Then run `sh build-win.sh` from the `engine` directory in that copy. The recipe verifies every original file and every result with SHA-256. A second run reports zero changes. Upstream explains its licensing situation in the README. The Workbench material contains the insertions and replacements needed to prepare a local copy. [Upstream license note](https://github.com/SaloQT/rdna4-amd-infer#readme)

The fixes serve two purposes.

- The GGUF reader accepts the mainline `loop.start`, `loop.end`, and `loop.count` keys. When loop queries arrive per layer, the Q, K, V, and FFN rows are split into the two buffers expected by the engine plan. Reading the aggregated format is preserved and the layer range is checked.
- Inkling tool calls can contain literal tabs and line breaks inside JSON strings. The engine parser preserves them as data and serializes them with escapes, including when an edit arrives over streaming. The test in `engine/tests/inkling_tool_whitespace_test.c` checks the complete response, streaming, and ordinary text handling.

To run that test in PowerShell, from `engine` and with the headers generated by the build:

```powershell
$sources = @(
    'src/common.c', 'src/gguf.c', 'src/model.c', 'src/plan.c', 'src/cpu.c',
    'src/hip.c', 'src/gen.c', 'prof/sm_profiler.c', 'src/tok.c', 'src/json.c',
    'src/chat.c', 'src/vision.c', 'tests/inkling_tool_whitespace_test.c'
)
gcc -std=c11 -O1 -g -D_GNU_SOURCE -D_FILE_OFFSET_BITS=64 -Ibuild `
    -o build/inkling-tool-whitespace-test.exe @sources `
    -lm -lws2_32 -lpthread -lole32 -lwindowscodecs -luuid
.\build\inkling-tool-whitespace-test.exe
```

## Weights and startup

The tested input file was `Inkling-2-Mini-AD-IQ3_XXS.gguf` from `AtomicChat/Inkling-2-Mini-GGUF`, revision `309509848b3151419aa26d069eb03db57fd29a00`. The source file's SHA-256 was `4c0646204264788895b595704045a413f9ba13537aa8268b006428802bacaa9d`. For the 256K profile, only `output.weight` was requantized from Q8_0 to Q4_K. The [requant-inkling-head.py](../scripts/requant-inkling-head.py) script reproduces that step on Windows with NumPy and a ggml DLL that exports `ggml_quantize_chunk`.

```powershell
hf download AtomicChat/Inkling-2-Mini-GGUF Inkling-2-Mini-AD-IQ3_XXS.gguf `
    --revision 309509848b3151419aa26d069eb03db57fd29a00 --local-dir work/models
python scripts/requant-inkling-head.py work/models/Inkling-2-Mini-AD-IQ3_XXS.gguf `
    work/models/Inkling-2-Mini-AD-IQ3_XXS-fast.gguf C:/path/to/ggml-base.dll
```

Format details and the original files are in the [official model](https://huggingface.co/thinkingmachines/Inkling-2-Mini) and the [GGUF used here](https://huggingface.co/AtomicChat/Inkling-2-Mini-GGUF/tree/309509848b3151419aa26d069eb03db57fd29a00).

First prepare [the Copilot configuration and local key](copilot.md#compact-proxy). Then start the process in PowerShell 7:

```powershell
.\scripts\start-inkling.ps1 `
    -Engine work/rdna4-amd-infer/engine/build/ie-serve.exe `
    -Kernels work/rdna4-amd-infer/engine/build/ie_kernels.hsaco `
    -Model work/models/Inkling-2-Mini-AD-IQ3_XXS-fast.gguf
```

The engine and auxiliary `.hsaco` objects must stay together in the build directory. The engine listens on `127.0.0.1:8090` and the proxy on `127.0.0.1:8091`. `-Context` sets the process's physical capacity. The limits configured in Copilot must fit within that capacity.

On the 16 GiB RX 9070 XT, add `-Draft work/models/Inkling-2-Mini-DSpark-Q4_K.gguf` to the previous command to accelerate output. The main model verifies the tokens proposed by DSpark. This profile uses five proposals per step, a 0.6 threshold, and an 8,192-token global draft window. Disabling the engine's auxiliary Q8 weight copy (`IE_INKLING_Q8_REPACK=0`) freed 326 MiB of VRAM. The trial kept the model's experts on the GPU (`IE_MOE_CACHE_SLOTS` unset), 262,144 context, and the client's 24,576-token reserve.

To restore context after switching from another agent, pass `-PromptCacheDirectory` with a private folder on a fast SSD. The files contain conversation tokens. The profile uses up to 8 GB of disk and disables the permanent RAM copy. The engine patch bounds the write queue even when a single checkpoint exceeds its budget. The widget repository publishes its engine patches.

## Validated widget profile with OpenCode

The reference is upstream commit `43abb7f3d59d1c2db78e8042734f32c8197fb822`. In a checkout of that revision, apply `rdna4/main-43abb7f-widget.patch` with `git apply` and build from `engine` with `build-win.sh`. The patch preserves prefill progress, checkpoint writing, and tool recognition from earlier profiles. It includes HIP failure capture and encrypted history. The host uses the Windows execution path that avoids the persistent H17 driver by default.

Keep the executable and modules from that build together in a versioned directory. Use the same Inkling Mini configuration with 262144 context, `--chunk 512`, and `IE_INK_GLOB_KV=q4rot`. Omit `--dspark`, `--draft`, and `--draft-pmin` for the direct-generation profile that completed the session. Choose a separate cache directory for the review. The widget's kernel menu selects the module for the next run; to return to an earlier host, restore its executable, arguments, and cache as well.

With PowerShell 7.5 or later, `scripts/replay-inkling-incident.ps1 -Incident FOLDER` lists the saved requests without printing the text. Add `-Port PORT` to replay them in order against a test engine with the same configuration. The script consumes the streaming response and leaves tool calls unexecuted. If the history begins after rotation or the cache already contained checkpoints at startup, the initial state can differ. To check a full dump with a controlled CPU failure, run `python tests/check_gpu_full_dump.py PATCHED_CHECKOUT`.

## DSpark status (December 2026)

Before the W1 placement fix, DSpark was **disabled in the widget profile**. With the draft enabled, the engine died five times in eight replays of the same 11-request session (HIP 719 + `LiveKernelEvent 141`), with and without the disk cache, and also with the diagnostic patch's per-dispatch synchronization. The diagnostic ring that survived one of those crashes names the in-flight kernel: `ie_dspark_gemv_q4k_zsync_r5` (RNN projection, grid 96), draft step 0, with the device idle and valid arguments. Without the draft, the same workload, binary, and modules complete 16 of 16 requests, including engine restarts. The report with the reproduction recipe, crash matrix, and ring dump is in `rdna4/dspark-hip719-report.md`. Measurement harnesses are kept outside this repository.

### Fix applied (December 3, 2026)

The reproducible trigger was the drafter's 54.7 MB `markov.w1.weight` table, pinned in host memory and read directly by GPU kernels on every draft step. Moving the same bytes to VRAM eliminated every observed failure: 8 of 8 complete zero-sync replays and 3 of 3 legacy replays, with 11 of 11 requests each. In an A/B test with 128 output tokens, five alternating runs per side and no tracing, the median improved from 121.2 tok/s with the table in host memory to 136.7 tok/s with the table in VRAM, 12.8% faster. It costs about 55 MB of VRAM and changes no kernels or synchronization. The patch is in `rdna4/patches/dspark-w1-vram.patch`; `IE_DS_W1_HOST=1` restores the previous layout. The widget profile is active with five drafts, a 0.6 threshold, and the `main-43abb7f-dspark-w1vram.1` executable; the engine started with 3.95 GB of free VRAM and a real request measured 138.9 tok/s.
