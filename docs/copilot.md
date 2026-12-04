# Copilot CLI and VS Code

## Compact proxy

[compact-tool-proxy.py](../scripts/compact-tool-proxy.py) forwards `/v1/chat/completions` to the local engine. It shortens the descriptions of known tools. When Copilot advertises the built-in `code-review` reviewer, the proxy routes Inkling to that agent if no review skill is available and fills the required `name` argument when it is missing from the call. The four context identifiers are translated to `inkling-2-mini` on the wire. The proxy accepts loopback requests with `X-Inkling-Key` or `Authorization: Bearer` and records sizes, timings, and counters.

Generate a local key once with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Add the object from [vscode-chatLanguageModels.example.json](../config/vscode-chatLanguageModels.example.json) to the array in `%APPDATA%\Code\User\chatLanguageModels.json`. Use the same key for `apiKey` and `X-Inkling-Key`. The proxy reads that entry, including when the client is Copilot CLI. Keep files containing keys inside your user profile.

## Copilot CLI TUI

Add the provider and model from [copilot-providers.example.json](../config/copilot-providers.example.json) to `%USERPROFILE%\.copilot\providers.json`. If the file already contains entries, merge the new ones into the `providers` and `models` arrays. Use the same local proxy key.

Reopen `copilot` and use `/model` to select **Inkling 2 Mini**. The left and right arrow keys adjust reasoning effort. To change the budget from a single entry, highlight Inkling, press `Ctrl+X`, then `M`, and choose **Edit model settings**. Enter the total and prompt values from the table. Save with `Enter`, go back with `Esc`, and select Inkling again. This path was verified with CLI 1.0.116 using the 128K profile and a request to the local engine. The selector's `Tab` shortcut depends on the context variants advertised by the CLI catalog. [Model selector](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/choose-a-model), [providers.json reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference#providersjson)

| Profile | Total context | Prompt | Output |
| --- | ---: | ---: | ---: |
| 74K | 73728 | 49152 | 24576 |
| 128K | 131072 | 106496 | 24576 |
| 200K | 204800 | 180224 | 24576 |
| 256K | 262144 | 237568 | 24576 |

## VS Code and Inkling Fast

The VS Code template registers the four sizes as profiles of the same backend. The instruction override uses [inkling-compact-prompt.yaml](../config/inkling-compact-prompt.yaml) and the overrides in [vscode-settings.example.json](../config/vscode-settings.example.json). Copy the YAML to your `Code\User` directory and replace the example path in the `promptOverrideFile` entries before merging them into `settings.json`. These overrides target the Copilot Agent Host tested on this machine.

Copy [inkling-fast.agent.md](../config/inkling-fast.agent.md) to `%USERPROFILE%\.copilot\agents\`. The agent declares both the VS Code identifiers with the `customendpoint/` prefix and the CLI `provider/id` identifier. This lets `/agent inkling-fast` resolve its local model with the `required` policy. If you rename the group, update the provider, the agent identifiers, the proxy, and the hook.

## Native edits

Optionally, copy [inkling-native-edits.example.json](../config/inkling-native-edits.example.json) to `%USERPROFILE%\.copilot\hooks\inkling-native-edits.json` and update the script path. The hook confirms the session's model and uses the PowerShell AST to detect some direct writes, such as `Set-Content` and `[System.IO.File]::WriteAllText`. The hook's response tells the agent to use `edit` or `create` and how to recover from a failed match. The verified flow was a rejected direct write, a retry with `edit`, and terminal verification. Reads and ordinary test and formatting commands continue through the terminal. [Copilot hooks](https://docs.github.com/en/copilot/reference/hooks-reference)
