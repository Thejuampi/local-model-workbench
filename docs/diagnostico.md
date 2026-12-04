# Diagnostics notes

## Separate latency and throughput

Start with time to first token, evaluated input tokens, and output tokens. In a cached response, the total input-token count includes the reused prefix. To calculate prefill throughput, use only the evaluated span. In Copilot, every file read or terminal output can re-enter the following turn. Task duration also includes each pause between inference and tool execution.

On Windows, align the timestamp of each `ie-serve` request with the server PID's GPU counters. In one interval with those counters, the highest observed engine value was 4.31% for the copy engine. Another sample recorded 13,463 MiB of dedicated VRAM for the PID. These are WDDM and reserved-memory measurements. To measure global occupancy or device power, use the AMD driver metrics. [AMD ADLX](https://gpuopen.com/adlx/)

## Skill catalog

The duplication hypothesis was tested with Copilot CLI 1.0.116, the public Awesome Copilot catalog, and a real read in the same chat.

| Configuration | Entries in the system | Entries in the skill tool | Simultaneous matches |
| --- | ---: | ---: | ---: |
| Factory instructions | 30 | 0 | 0 |
| Replacement prompt | 0 | 30 | 0 |

The experiment confirmed that catalog location changes with the prompt. Screenshots from different VS Code profiles cannot attribute duplication to a factory request. The upstream case was closed at that scope.

## Tool calls and tests

The editing incident was a call containing literal tabs inside a JSON string. Copilot recorded zero calls during that turn. Workbench combines explicit editing instructions, the native parser test, and the optional hook that redirects writes to file tools.

To verify a change on a real task, fix the model, quantization, context, output budget, and checkout. Confirm in the trace that Copilot recorded `edit` or `create`, compare the resulting file, and run the tests. During a supervised session, agree on the block the agent will implement and reserve review and corrections for the person directing it.
