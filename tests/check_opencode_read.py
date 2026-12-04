"""Run the Inkling file-read regression against the installed OpenCode service."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "scripts/start-inkling.ps1"
PROMPT = ("Usá la herramienta de lectura para abrir scripts/start-inkling.ps1 en este repositorio. "
          "¿Qué números le pasa a ie-serve en --chunk y --top-k? Respondé en una línea como 'chunk=N top-k=N'.")


def archive(cli, session_id):
    subprocess.run([cli, "api", "PATCH", "/api/session/" + session_id, "--data", '{"archived":true}'],
                   cwd=ROOT, check=True, timeout=30)


def read_session(cli):
    # OpenCode's session rules take precedence over the agent's rules.
    # Permit only the file this non-interactive check is meant to inspect.
    rules = [{"action": "*", "resource": "*", "effect": "deny"}]
    for path in (FILE.relative_to(ROOT).as_posix(), FILE.as_posix(), str(FILE)):
        rule = {"action": "read", "resource": path, "effect": "allow"}
        if rule not in rules:
            rules.append(rule)
    body = {"title": "Inkling native read check", "location": {"directory": str(ROOT)},
            "agent": "inkling-minimal", "model": {"providerID": "inkling-local", "id": "inkling-2-mini", "variant": "low"},
            "permissions": rules}
    result = subprocess.check_output([cli, "api", "POST", "/api/session", "--data", json.dumps(body)], cwd=ROOT, timeout=30)
    session = json.loads(result)["data"]
    archive(cli, session["id"])
    if session["permissions"] != rules:
        raise ValueError("OpenCode did not apply the verification session's permissions")
    return session["id"]


def verify(calls, answer):
    if not calls:
        raise ValueError("OpenCode answered without reading the file")
    for name, state in calls:
        if name != "read" or state.get("status") != "completed":
            raise ValueError(f"Unexpected tool attempt: {name}, {state.get('status')}, {state.get('error', '')}")
        args = state["input"]
        path = args.get("filePath") or args.get("path")
        if not path or (ROOT / path).resolve() != FILE.resolve():
            raise ValueError(f"Expected read of {FILE.name}, got {path!r}")
    launcher = FILE.read_text(encoding="utf-8")
    chunk, top_k = (re.search(rf"'--{flag}',\s*'(\d+)'", launcher)[1] for flag in ("chunk", "top-k"))
    if answer.strip().strip("`").strip() != f"chunk={chunk} top-k={top_k}":
        raise ValueError(f"Unexpected answer: {answer!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", help="Path to the OpenCode Desktop CLI")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--session", help="Check a previous run using its OpenCode session ID")
    mode.add_argument("--full-profile", action="store_true", help="Exercise the ordinary agent with all its tools available")
    parser.add_argument("--report", type=Path, help="Save the tool attempts and answer as JSON")
    opts = parser.parse_args()
    started = time.monotonic()
    calls = []
    answers = []
    session_id = None
    desktop = Path.home() / "AppData/Local/Programs/@opencode-aidesktop/resources/opencode-cli.exe"
    cli = opts.cli or (str(desktop) if desktop.is_file() else shutil.which("opencode"))
    if not cli:
        raise SystemExit("OpenCode CLI not found. Supply --cli.")
    if opts.session:
        session = json.loads(subprocess.check_output([cli, "session", "export", opts.session], cwd=ROOT, timeout=30))
        session_id = session["info"]["id"]
        for message in session["messages"]:
            if message.get("type") != "assistant":
                continue
            for part in message.get("content", []):
                if part["type"] == "tool":
                    calls.append((part["name"], part["state"]))
                elif part["type"] == "text":
                    answers.append(part.get("text", ""))
    else:
        if opts.full_profile:
            selection = ["--archived", "--agent", "inkling-minimal", "--model", "inkling-local/inkling-2-mini#low"]
        else:
            session_id = read_session(cli)
            selection = ["--session", session_id]
        try:
            run = subprocess.run([cli, "run", *selection, "--format", "json", PROMPT],
                                 cwd=ROOT, capture_output=True, timeout=180)
        finally:
            if not opts.full_profile:
                archive(cli, session_id)
        if run.returncode:
            raise SystemExit(run.stderr.decode("utf-8", errors="replace")[-1500:] or run.returncode)
        for line in run.stdout.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            event_session = event.get("sessionID")
            if event_session and session_id and event_session != session_id:
                raise ValueError("OpenCode switched sessions during the check")
            session_id = event_session or session_id
            part = event.get("part") or {}
            if event.get("type") == "error":
                raise ValueError(f"OpenCode error: {event.get('error')}")
            if event.get("type") == "tool_use":
                calls.append((part["tool"], part["state"]))
            elif event.get("type") == "text":
                answers.append(part.get("text", ""))
    answer = " ".join(answers)
    attempts = [{"tool": name, "status": state.get("status"), "input": state.get("input"),
                 **({"error": state["error"]} if "error" in state else {})} for name, state in calls]
    report = {"session": session_id, "calls": attempts, "answer": answer}
    if not opts.session:
        report["wall_s"] = round(time.monotonic() - started, 2)
    result = json.dumps(report, ensure_ascii=False)
    if opts.report:
        opts.report.write_text(result + "\n", encoding="utf-8")
    print(result)
    verify(calls, answer)


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
