import argparse
import ctypes
import os
import struct
from pathlib import Path

import numpy as np


def copy_bytes(source, destination, remaining):
    while remaining:
        block = source.read(min(remaining, 16 * 1024 ** 2))
        if not block:
            raise ValueError("Unexpected end of GGUF")
        destination.write(block)
        remaining -= len(block)


def requant_head(source_path, destination_path, dll_path):
    if destination_path.exists() or source_path == destination_path:
        raise FileExistsError("Choose a new output GGUF path")
    with os.add_dll_directory(str(dll_path.parent)):
        dll = ctypes.CDLL(str(dll_path))
    quant = dll.ggml_quantize_chunk
    quant.argtypes = [
        ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int64, ctypes.c_int64,
        ctypes.c_int64, ctypes.c_void_p,
    ]
    quant.restype = ctypes.c_size_t
    sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
    temporary = destination_path.with_suffix(".part")

    with source_path.open("rb") as source:
        def read(fmt):
            fmt = "<" + fmt
            return struct.unpack(fmt, source.read(struct.calcsize(fmt)))[0]

        def string():
            return source.read(read("Q")).decode("utf-8")

        def next_value(kind):
            if kind == 8:
                source.seek(read("Q"), 1)
            elif kind == 9:
                element_kind, count = read("I"), read("Q")
                if element_kind in sizes:
                    source.seek(count * sizes[element_kind], 1)
                else:
                    for _ in range(count):
                        next_value(element_kind)
            else:
                source.seek(sizes[kind], 1)

        assert source.read(4) == b"GGUF" and read("I") == 3
        count, metadata = read("Q"), read("Q")
        alignment = 32
        for _ in range(metadata):
            key, kind = string(), read("I")
            if key == "general.alignment":
                assert kind == 4
                alignment = read("I")
            else:
                next_value(kind)

        def aligned(value):
            return (value + alignment - 1) // alignment * alignment

        offsets = []
        head = None
        for _ in range(count):
            name = string()
            dimensions = [read("Q") for _ in range(read("I"))]
            entry_start = source.tell()
            kind, offset = read("I"), read("Q")
            offsets.append((entry_start, offset))
            if name == "output.weight":
                assert kind == 8 and len(dimensions) == 2 and dimensions[0] % 256 == 0
                head = (entry_start, offset, *dimensions)
        data_start = aligned(source.tell())
        if head is None:
            raise ValueError("No Q8_0 output.weight tensor found")
        entry_start, head_offset, cols, rows = head
        old_size = rows * (cols // 32) * 34
        new_size = rows * (cols // 256) * 144
        shrink = aligned(old_size) - aligned(new_size)
        source.seek(0)
        header = bytearray(source.read(data_start))
        struct.pack_into("<I", header, entry_start, 12)
        for offset_address, offset in offsets:
            if offset > head_offset:
                struct.pack_into("<Q", header, offset_address + 4, offset - shrink)
        with temporary.open("xb") as destination:
            destination.write(header)
            copy_bytes(source, destination, head_offset)
            for start in range(0, rows, 2048):
                batch = min(2048, rows - start)
                row_blocks = batch * (cols // 32)
                size = batch * (cols // 256) * 144
                blocks = np.frombuffer(source.read(row_blocks * 34), np.uint8).reshape(row_blocks, 34)
                scales = blocks[:, :2].copy().view("<f2").astype("<f4")
                values = (scales * blocks[:, 2:].view(np.int8)).reshape(-1)
                output = np.empty(size, dtype=np.uint8)
                actual = quant(12, values.ctypes.data, output.ctypes.data, 0, batch, cols, None)
                if actual != size:
                    raise ValueError("Quantization produced an unexpected number of bytes")
                destination.write(output)
            destination.write(bytes(aligned(new_size) - new_size))
            source.seek(data_start + head_offset + aligned(old_size))
            copy_bytes(source, destination, source_path.stat().st_size - source.tell())
    if temporary.stat().st_size != source_path.stat().st_size - shrink:
        raise ValueError("Requantized GGUF length does not match expected offsets")
    os.rename(temporary, destination_path)
    print(f"Only output.weight changed from Q8_0 to Q4_K, saved {shrink / 1e6:.1f} MB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Requantize an Inkling GGUF output tensor from Q8_0 to Q4_K.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("ggml_dll", type=Path)
    args = parser.parse_args()
    requant_head(args.source.resolve(strict=True), args.output.resolve(), args.ggml_dll.resolve(strict=True))
