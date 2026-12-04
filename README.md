# Local Model Workbench

Configuration and measurements for running **Inkling 2 Mini** on a 16 GB **Radeon RX 9070 XT** with Windows 11, VS Code, and GitHub Copilot CLI. The RDNA4 backend and proxy run on loopback.

| I want to… | Where |
| --- | --- |
| Prepare the engine, GGUF, and GPU | [RDNA4 on Windows](docs/rdna4.md) |
| Choose a kernel or roll back to an earlier version | [Kernel versions](docs/rdna4.md#kernel-versions) |
| Use the model and change context or reasoning | [Copilot CLI and VS Code](docs/copilot.md) |
| Understand prefill and compare engines | [Benchmarks](benchmarks/README.md) |
| Review tool and context fixes | [Diagnostics notes](docs/diagnostico.md) |

The RX 9070 XT profile uses **262,144 context tokens**, **24,576 output tokens**, global **q4rot** KV, and DSpark with five proposals. In the 3,072-token writing test it produced **130.4 output tok/s** with the R87 kernel. [Per-request measurements](benchmarks/decode-9070xt.csv)

The repository contains its own scripts, templates, and numerical data. The engine comes from its upstream project and is prepared locally with a SHA-256-verified recipe. Model weights are downloaded from their model repository. [Upstream RDNA4](https://github.com/SaloQT/rdna4-amd-infer), [Inkling 2 Mini](https://huggingface.co/thinkingmachines/Inkling-2-Mini)

## Verification

From the repository root, with Python 3.11 or newer:

```powershell
python -B -m unittest discover -s tests -v
python -B scripts/summarize-benchmark.py
```

With OpenCode and the widget running, `python tests/check_opencode_read.py` opens an archived session with read permission for the launcher and asks Inkling to inspect it. It checks every tool attempt, the path, and the answer. Use `--full-profile` to measure which tool the agent chooses with its normal menu, or `--session ID` to verify an earlier turn.
