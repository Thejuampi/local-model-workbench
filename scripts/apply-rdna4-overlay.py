"""Apply verified local changes to the user's own RDNA4 engine checkout."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile


RECIPE = Path(__file__).resolve().parents[1] / "rdna4"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def patched_file(source, change):
    normalized = source.replace(b"\r\n", b"\n")
    current = sha256(normalized)
    if current == change["after_sha256"]:
        return source
    if current != change["before_sha256"]:
        raise ValueError(f'{change["path"]} differs from the pinned engine revision')

    lines = normalized.splitlines(keepends=True)
    for hunk in reversed(change["hunks"]):
        start = hunk["line"]
        lines[start:start + hunk["delete"]] = [hunk["insert"].encode("utf-8")]
    result = b"".join(lines)
    if sha256(result) != change["after_sha256"]:
        raise ValueError(f'{change["path"]}: overlay checksum mismatch')
    return result.replace(b"\n", b"\r\n") if b"\r\n" in source else result


def checked_path(root, relative):
    path = root / relative
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError(f"Overlay path must stay inside the engine checkout: {relative}")
    return path


def write_atomic(path, before, after):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        stream.write(after)
    try:
        current = path.read_bytes() if path.exists() else None
        if current != before:
            raise ValueError(f"{path.name} changed during overlay preparation")
        if before is not None:
            staged.chmod(path.stat().st_mode)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--check", action="store_true", help="Validate without writing")
    args = parser.parse_args()
    root = args.checkout.resolve(strict=True)
    manifest = json.loads((RECIPE / "overlay.json").read_text(encoding="utf-8"))

    edits = []
    for change in manifest["files"]:
        path = checked_path(root, change["path"])
        before = path.read_bytes()
        after = patched_file(before, change)
        if before != after:
            edits.append((path, before, after))

    test_name = "inkling_tool_whitespace_test.c"
    test_path = checked_path(root, f"engine/tests/{test_name}")
    test_contents = (RECIPE / test_name).read_bytes()
    if not test_path.is_file():
        edits.append((test_path, None, test_contents))
    elif test_path.read_bytes() != test_contents:
        raise ValueError(f"{test_name} already exists with different contents")

    if not args.check:
        for path, before, after in edits:
            write_atomic(path, before, after)
    verb = "Validated" if args.check else "Applied"
    print(f'{verb} {len(edits)} file changes for {manifest["revision"]}.')


if __name__ == "__main__":
    main()
