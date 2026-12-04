"""Compute weighted prefill/decode and median TTFT from a numeric request CSV."""

import argparse
import csv
from pathlib import Path
from statistics import median


def summarize(rows):
    input_tokens = sum(int(row["input_evaluated"]) for row in rows)
    input_ms = sum(float(row["input_ms"]) for row in rows)
    output_tokens = sum(int(row["output_tokens"]) for row in rows)
    output_ms = sum(float(row["output_ms"]) for row in rows)
    ttft = [float(row["ttft_ms"]) for row in rows if row["ttft_ms"]]
    return 1000 * input_tokens / input_ms, 1000 * output_tokens / output_ms, median(ttft) / 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "benchmarks" / "copilot-requests.csv",
    )
    args = parser.parse_args()
    groups = {}
    with args.csv.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            groups.setdefault(row["profile"], []).append(row)
    print("| Profile | Requests | Input tok/s | Output tok/s | Median TTFT (s) |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for profile, rows in groups.items():
        prefill, decode, ttft = summarize(rows)
        print(f"| {profile} | {len(rows)} | {prefill:.1f} | {decode:.1f} | {ttft:.3f} |")


if __name__ == "__main__":
    main()
