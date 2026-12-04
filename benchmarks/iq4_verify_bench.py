"""Compare Inkling's installed and candidate IQ4 verification kernel on the same AMD GPU."""
import argparse
from array import array
import ctypes as c
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import struct


P, U, F, I, Z = c.c_void_p, c.c_uint32, c.c_float, c.c_int, c.c_size_t
ref = c.byref
hip = c.CDLL("amdhip64_7.dll")


def call(name, *args):
    code = getattr(hip, "hip" + name)(*args)
    if code:
        error = hip.hipGetErrorString
        error.restype = c.c_char_p
        raise RuntimeError(f"{name}: {error(code)!r} ({code})")


class Buffers:
    def __init__(self):
        self.all = []

    def put(self, data):
        p = P()
        call("Malloc", ref(p), Z(len(data)))
        self.all.append(p)
        call("Memcpy", p, c.c_char_p(data), Z(len(data)), I(1))
        return p

    def close(self):
        for p in reversed(self.all):
            call("Free", p)


def copy_out(ptr, count):
    buf = c.create_string_buffer(count)
    call("Memcpy", buf, ptr, Z(count), I(2))
    return buf.raw


def unpack_floats(raw):
    values = array("f")
    values.frombytes(raw)
    return values


def compare(kernels, tokens, tree, history, rounds, banks=1):
    rng = random.Random(5218 + tokens)
    rows, nb, k = 2304, 36, 8
    experts = 128 if banks > 1 else 24
    buf = Buffers()
    floats = lambda n: array("f", (rng.uniform(-0.5, 0.5) for _ in range(n))).tobytes()
    u32s = lambda xs: array("I", xs).tobytes()
    pitch = rows * 4
    try:
        xdata = b"".join(rng.randbytes(nb * 32) + floats(nb) for _ in range(tokens * k))
        x = buf.put(xdata)
        slots = [[] for _ in range(experts)]
        routes = bytearray()
        for t in range(tokens):
            chosen = rng.sample(range(experts), k)
            routes += u32s(chosen) + floats(k)
            for slot, e in enumerate(chosen):
                slots[e].append(t * k + slot)
        indices, packs = [], []
        active_slots = [s for s in slots if s]
        for e, queue in enumerate(active_slots):
            for i in range(0, len(queue), 4):
                pack = queue[i:i + 4]
                packs.append(e | len(indices) << 8 | len(pack) << 20)
                indices.extend(pack)
        blocks = rows * nb * len(active_slots)
        weights = [buf.put(rng.randbytes(blocks * 16)) for _ in range(banks)]
        scales = [buf.put(struct.pack("<e", 1 / 256) * blocks) for _ in range(banks)]
        route = buf.put(bytes(routes))
        index = buf.put(u32s(indices))
        descriptors = buf.put(u32s(packs))
        count = buf.put(u32s([len(packs)]))
        v = buf.put(floats(rows * 4))
        ring_initial = floats(rows * 4)
        residual = buf.put(floats(tokens * rows))
        parents = sum(((t - 1) // 2) << (4 * t) for t in range(1, tokens)) if tree else 0xffffffff
        outputs, launch_args = [], []
        for _ in kernels:
            size_y, size_out = pitch * tokens * k, pitch * tokens
            # NaNs as sentinels also catch missing stores in both variants.
            sentinel = struct.pack("<I", 0x7fc00000)
            y = buf.put(sentinel * (size_y // 4))
            out = buf.put(sentinel * (size_out // 4))
            hist = buf.put(sentinel * (size_out // 4)) if history else P()
            ring = buf.put(ring_initial)
            counter = buf.put(bytes((rows // 32) * 4))
            args = [P(weights[0].value), P(scales[0].value), x, y, U(rows), U(nb), index, descriptors, count,
                    U(rows * nb * 4), U(rows * nb), U(nb * 36), U(pitch), U(1),
                    route, U(k), U(k * 8), v, ring, residual, out, hist, F(.75),
                    U(31), U(tokens), U(pitch * k), U(pitch), U(pitch), U(rows), counter, U(parents)]
            pointers = (P * len(args))(*(c.addressof(value) for value in args))
            launch_args.append((args, pointers))
            fields = [(y, size_y), (out, size_out), (ring, len(ring_initial))]
            if history:
                fields.append((hist, size_out))
            outputs.append(fields)

        def launch(j, bank=0):
            args, pointers = launch_args[j]
            args[0].value, args[1].value = weights[bank].value, scales[bank].value
            call("ModuleLaunchKernel", kernels[j], U(rows // 32), U(tokens * k), U(1),
                 U(256), U(1), U(1), U(0), P(), pointers, P())

        digest = hashlib.sha256()
        for bank in range(banks):
            snapshots = []
            for j in range(2):
                launch(j, bank)
                call("DeviceSynchronize")
                fields = [copy_out(p, n) for p, n in outputs[j]]
                for raw in fields:
                    if not all(map(math.isfinite, unpack_floats(raw))):
                        raise RuntimeError(f"Missing or nonfinite result for kernel {j}, T={tokens}")
                snapshots.append(fields)
            if snapshots[0] != snapshots[1]:
                differing = [name for name, a, b in zip(("Y", "out", "ring", "hist"), *snapshots) if a != b]
                raise RuntimeError(f"Output mismatch T={tokens}, tree={tree}, history={history}: {differing}")
            digest.update(b"".join(snapshots[0]))
        result = dict(tokens=tokens, tree=tree, history=history, packs=len(packs),
                      active_experts=len(active_slots), banks=banks, weight_bytes=banks * blocks * 18,
                      output_sha256=digest.hexdigest())
        if not rounds:
            return result
        a, b = P(), P()
        call("EventCreate", ref(a))
        call("EventCreate", ref(b))
        try:
            timings = [[], []]
            for i in range(rounds + 2):
                for j in ((0, 1) if i % 2 == 0 else (1, 0)):
                    call("EventRecord", a, P())
                    for n in range(12):
                        launch(j, n % banks)
                    call("EventRecord", b, P())
                    call("EventSynchronize", b)
                    ms = F()
                    call("EventElapsedTime", ref(ms), a, b)
                    if i >= 2:
                        timings[j].append(ms.value * 1000 / 12)
            result["median_us"] = [round(statistics.median(x), 2) for x in timings]
            result["paired_speedup"] = round(statistics.median(x/y for x,y in zip(*timings)), 3)
            result["samples_us"] = [[round(z, 2) for z in x] for x in timings]
        finally:
            call("EventDestroy", a)
            call("EventDestroy", b)
        return result
    finally:
        buf.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("installed", type=Path)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    device_count = I()
    call("Init", U(0))
    call("GetDeviceCount", ref(device_count))
    for device in range(device_count.value):
        name = c.create_string_buffer(256)
        call("DeviceGetName", name, I(len(name)), I(device))
        if b"9070 XT" in name.value:
            break
    else:
        raise RuntimeError("RX 9070 XT was not found")
    call("SetDevice", I(device))
    free, total = Z(), Z()
    call("MemGetInfo", ref(free), ref(total))
    if free.value < 384 * 1024**2:
        raise RuntimeError(f"Insufficient free VRAM for an isolated comparison ({free.value} bytes)")
    result = {"device": name.value.decode(), "free_bytes": free.value, "modules": [], "cases": []}
    kernels, modules = [], []
    for path in (args.installed, args.candidate):
        module, fn = P(), P()
        call("ModuleLoad", ref(module), c.c_char_p(bytes(str(path.resolve()), "utf8")))
        modules.append(module)
        call("ModuleGetFunction", ref(fn), module, b"ie_inkling_gexp_iq4nl_wave_ver_r13")
        kernels.append(fn)
        result["modules"].append(hashlib.sha256(path.read_bytes()).hexdigest())
    for t, tree, hist, rounds in [(2, False, True, 11), (4, False, True, 11),
                                  (6, False, True, 11), (8, False, True, 11),
                                  (6, True, True, 0), (3, False, False, 0), (9, False, True, 0)]:
        row = compare(kernels, t, tree, hist, rounds)
        result["cases"].append(row)
        print({k:v for k,v in row.items() if k not in ("samples_us", "output_sha256")}, flush=True)
    for t in (4, 6):
        row = compare(kernels, t, False, True, 15, banks=4)
        result["cases"].append(row)
        print({k:v for k,v in row.items() if k not in ("samples_us", "output_sha256")}, flush=True)
    for module in modules:
        call("ModuleUnload", module)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
