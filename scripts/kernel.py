"""List, build and select a pinned Inkling kernel for the Windows RDNA4 backend."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "rdna4/kernel-versions.json").read_text())
VERSIONS = MANIFEST["versions"]
MODULE = "ie_inkling_kernels.hsaco"


def setting(name):
    if os.getenv(name):
        return os.environ[name]
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                return winreg.QueryValueEx(key, name)[0]
        except FileNotFoundError:
            pass
    return None


def installed_path():
    override = setting("IE_INKLING_KERNELS")
    if override == "0":
        raise ValueError("IE_INKLING_KERNELS disables the module.")
    if override:
        if not Path(override).is_absolute():
            raise ValueError("Use --installed to resolve the relative IE_INKLING_KERNELS setting.")
        return Path(override)
    engine = setting("INKLING_WIDGET_ENGINE")
    args = json.loads(setting("INKLING_WIDGET_ENGINE_ARGUMENTS") or "[]")
    if "--hsaco" in args:
        index = args.index("--hsaco") + 1
        if index == len(args):
            raise ValueError("Missing --hsaco path in widget settings.")
        path = Path(args[index])
        if path.is_absolute():
            return path.with_name(MODULE)
        if engine:
            return (Path(engine).parent / path).with_name(MODULE)
    if engine:
        return Path(engine).with_name(MODULE)
    raise ValueError("Use --installed PATH or configure the widget engine first.")


def identify(data):
    digest = hashlib.sha256(data).hexdigest()
    for version, info in VERSIONS.items():
        if info["sha256"] == digest:
            return version
    raise ValueError(f"Unrecognized kernel SHA-256 {digest}")


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        stage = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            stage.unlink(missing_ok=True)
            raise
    try:
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def cache_path(cache, version):
    return cache / (VERSIONS[version]["sha256"] + ".hsaco")


def save(cache, data):
    version = identify(data)
    path = cache_path(cache, version)
    cache.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != data:
        atomic_write(path, data)
    return version


def select(cache, installed, version):
    before = installed.read_bytes()
    current = save(cache, before)
    if current == version:
        return
    path = cache_path(cache, version)
    if not path.is_file():
        raise ValueError(f"Build or import {version} first. See the build and import subcommands.")
    data = path.read_bytes()
    if identify(data) != version:
        raise ValueError(f"Cached module does not match {version}")
    if installed.read_bytes() != before:
        raise ValueError("Installed module changed during selection. Retry.")
    atomic_write(installed, data)


def build(checkout, llvm, cache, version):
    checkout = checkout.resolve(strict=True)
    if llvm is None:
        llvm = Path(os.getenv("LLVM_BIN") or
                    checkout / ".rocm-venv/Lib/site-packages/_rocm_sdk_core/lib/llvm/bin")
    file = "engine/kernels/ie_inkling_r13_repack_iq4_q8.inc"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        wd = Path(tmp)
        archive = wd / "source.zip"
        subprocess.run(["git", "-C", checkout, "archive", "--format=zip", "-o", archive.resolve(),
                        MANIFEST["base"], "engine/kernels", "engine/core"], check=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(wd)
        origin = VERSIONS[version].get("verifier_revision")
        if origin:
            revised = subprocess.check_output(["git", "-C", checkout, "show", f"{origin}:{file}"]).decode("utf8")
            path = wd / file
            base = path.read_text(encoding="utf8")
            symbol = "KERNEL ie_inkling_gexp_iq4nl_wave_ver_r13("
            helpers = "static inline __attribute__((always_inline)) u32 ink_r13_rp_iq4_map_fast("
            def end(text):
                return text.index("\n}\n", text.index(symbol)) + 2
            revised = base[:base.index(symbol)] + revised[revised.index(helpers):end(revised)] + base[end(base):]
            path.write_text(revised, encoding="utf8", newline="\n")
        clang = llvm.resolve() / "amdclang.exe"
        flags = ["--target=amdgcn-amd-amdhsa", "-mcpu=" + MANIFEST["target"], "-nogpulib", "-O3"]
        def run(*cmd):
            subprocess.run(cmd, cwd=wd, check=True)
        ir = wd / "kernel.ll"
        run(clang, "-x", "c", "-std=c11", *flags, "-S", "-emit-llvm", "-o", ir,
            "engine/kernels/ie_inkling_kernels.c")
        text = re.sub(r'^(attributes #\d+ = \{[^\n]*?)"target-cpu"',
                      r'\1"amdgpu-flat-work-group-size"="256,256" "target-cpu"',
                      ir.read_text(), flags=re.MULTILINE)
        ir.write_text(text, newline="\n")
        run(clang, *flags, "-c", "-o", "kernel.o", ir)
        run(clang.with_name("ld.lld.exe"), "-shared", "-o", MODULE, "kernel.o")
        data = (wd / MODULE).read_bytes()
        if identify(data) != version:
            raise ValueError(f"Rebuilt module differs from {version}")
        save(cache, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", type=Path, help="Module path (default: detect from widget)")
    parser.add_argument("--cache", type=Path, default=ROOT / "work/kernel-cache")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    select_cmd = sub.add_parser("use")
    select_cmd.add_argument("version", choices=VERSIONS)
    ingest = sub.add_parser("import")
    ingest.add_argument("module", type=Path)
    make = sub.add_parser("build")
    make.add_argument("version", choices=VERSIONS)
    make.add_argument("checkout", type=Path)
    make.add_argument("--llvm", type=Path)
    opts = parser.parse_args()
    if opts.command == "build":
        build(opts.checkout, opts.llvm, opts.cache, opts.version)
        print(f"Built and verified {opts.version}")
    elif opts.command == "import":
        print(f"Saved {save(opts.cache, opts.module.read_bytes())}")
    else:
        if opts.command == "use":
            path = opts.installed or installed_path()
            select(opts.cache, path, opts.version)
            current = identify(path.read_bytes())
        else:
            try:
                path = opts.installed or installed_path()
                current = identify(path.read_bytes())
            except (OSError, ValueError) as error:
                print(f"Installed module: {error}", file=sys.stderr)
                current = None
        for version in VERSIONS:
            state = "selected for startup" if current == version else "available to build"
            cached = cache_path(opts.cache, version)
            if version != current and cached.is_file():
                digest = hashlib.sha256(cached.read_bytes()).hexdigest()
                state = "cached" if digest == VERSIONS[version]["sha256"] else "cache damaged; rebuild"
            print(f"{version}: {state}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
