import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID


MODELS = {"inkling-2-mini", "inkling-2-mini-200k", "inkling-2-mini-128k", "inkling-2-mini-74k"}
DISPLAY_PREFIX = "Local llama.cpp (compact tools)/"
DIRECT_WRITES = ("set-content", "add-content", "writealltext", "appendalltext", "writealllines", "appendalllines")


AST_CHECK = r"""
$ErrorActionPreference = 'Stop'
$eventData = [Console]::In.ReadToEnd() | ConvertFrom-Json
$toolName = $eventData.toolName
$arguments = $eventData.toolArgs
if (!$toolName) {
    $toolName = $eventData.tool_name
    $arguments = $eventData.tool_input
}
if ($toolName -notin @('powershell', 'shell', 'bash') -or $arguments.command -isnot [string]) {
    '{}'
    return
}
$tokens = $null
$parseErrors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseInput(
    $arguments.command, [ref]$tokens, [ref]$parseErrors
)
$write = $tree.Find({
    param($node)
    if ($node -is [System.Management.Automation.Language.CommandAst]) {
        $name = $node.GetCommandName() -replace '^.*\\', ''
        return $name -in @('Set-Content', 'Add-Content')
    }
    if ($node -is [System.Management.Automation.Language.InvokeMemberExpressionAst] -and
        $node.Static -and $node.Expression -is [System.Management.Automation.Language.TypeExpressionAst]) {
        return $node.Expression.TypeName.FullName -in @('IO.File', 'System.IO.File') -and
            $node.Member.Value -in @('WriteAllText', 'AppendAllText', 'WriteAllLines', 'AppendAllLines')
    }
    return $false
}, $true)
if ($write) {
    @{
        permissionDecision = 'deny'
        permissionDecisionReason = 'Use the edit tool for existing files or create for new files. If the edit does not match, use view to read the exact lines and retry edit.'
    } | ConvertTo-Json -Compress
} else {
    '{}'
}
"""


def is_inkling_session(event):
    session = event.get("sessionId") or event.get("session_id")
    if not isinstance(session, str):
        return False
    try:
        session_id = str(UUID(session))
        copilot = Path(os.environ.get("COPILOT_HOME") or (Path.home() / ".copilot"))
        transcript = copilot / "session-state" / session_id / "events.jsonl"
        with transcript.open("rb") as stream:
            size = stream.seek(0, 2)
            start = max(0, size - 256 * 1024)
            stream.seek(start)
            lines = stream.read().splitlines()
        for line in reversed(lines[bool(start):]):
            try:
                item = json.loads(line)
            except ValueError:
                continue
            data = item.get("data", {})
            match item.get("type"):
                case "session.usage_record":
                    model = data.get("usage", {}).get("model")
                case "session.model_change":
                    model = data.get("newModel")
                case "session.start":
                    model = data.get("selectedModel")
                case _:
                    continue
            if not isinstance(model, str):
                continue
            label = model.removeprefix("customendpoint/")
            if label.startswith(DISPLAY_PREFIX):
                return label.removeprefix(DISPLAY_PREFIX) in MODELS
            return model in MODELS
    except (OSError, ValueError):
        return False
    return False


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("{}")
        return
    if not isinstance(event, dict):
        print("{}")
        return
    args = event.get("toolArgs") or event.get("tool_input") or {}
    if not isinstance(args, dict):
        print("{}")
        return
    command = args.get("command", "")
    if not isinstance(command, str) or not any(word in command.casefold() for word in DIRECT_WRITES):
        print("{}")
        return
    if not is_inkling_session(event):
        print("{}")
        return
    powershell = os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"),
        r"System32\WindowsPowerShell\v1.0\powershell.exe",
    )
    try:
        result = subprocess.run(
            [powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", AST_CHECK],
            input=json.dumps(event).encode("ascii"),
            capture_output=True,
            timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("{}")
        return
    if result.returncode:
        print("{}")
        return
    sys.stdout.buffer.write(result.stdout)


if __name__ == "__main__":
    main()
