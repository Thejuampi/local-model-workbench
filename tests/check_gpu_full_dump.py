"""Verify the patched Windows fatal HIP path with a CPU-only process."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    src = parser.parse_args().checkout.resolve() / "engine" / "src"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "probe.c"
        source.write_text('''#include "common.h"
int main(void) {
  unsigned char *heap = ie_alloc(1024 * 1024);
  unsigned char *marker = heap + 900000;
  for (unsigned i = 0; i < 32; i++) marker[i] = (unsigned char)(3u + 17u * i);
  printf("%p\\n", (void *)marker);
  fflush(stdout);
  ie_die("HIP error %d (CPU fixture)", 719);
}
''')
        exe = folder / "probe.exe"
        subprocess.run(["gcc", "-std=c11", "-D_GNU_SOURCE", "-I", str(src),
                        str(source), str(src / "common.c"), "-static", "-o", str(exe)], check=True)
        env = {**os.environ, "IE_DS_DIAG_REPLAY": str(folder / "request.dpapi")}
        run = subprocess.run([exe], env=env, capture_output=True, timeout=30)
        assert run.returncode == 1 and b"dump: complete" in run.stderr, run.stderr
        address = int(run.stdout.strip(), 16)
        data = (folder / "engine-full.dmp").read_bytes()
        _, _, count, directory, _, _, flags = struct.unpack_from("<IIIIIIQ", data)
        assert data.startswith(b"MDMP") and flags & 2, "Missing full-memory flag"
        streams = (struct.unpack_from("<III", data, directory + 12 * i) for i in range(count))
        rva = next(rva for kind, size, rva in streams if kind == 9)
        ranges, offset = struct.unpack_from("<QQ", data, rva)
        for i in range(ranges):
            start, size = struct.unpack_from("<QQ", data, rva + 16 + i * 16)
            if start <= address and address + 32 <= start + size:
                at = offset + address - start
                assert data[at:at + 32] == bytes((3 + 17 * i) % 256 for i in range(32))
                print(f"Verified live heap bytes at the recorded address in {ranges} full-memory ranges.")
                return
            offset += size
        raise AssertionError("The dump omitted the private heap allocation")


if __name__ == "__main__":
    main()
