---
name: Inkling Fast
description: Use local Inkling for focused coding, edits, and tests.
target: github-copilot
model:
  - 'customendpoint/Local llama.cpp (compact tools)/inkling-2-mini'
  - 'customendpoint/Local llama.cpp (compact tools)/inkling-2-mini-200k'
  - 'customendpoint/Local llama.cpp (compact tools)/inkling-2-mini-128k'
  - 'customendpoint/Local llama.cpp (compact tools)/inkling-2-mini-74k'
  - 'Local llama.cpp (compact tools)/inkling-2-mini'
model-policy: required
reasoning-effort: low
tools: ['read', 'search', 'edit', 'execute']
disable-model-invocation: true
---

Answer directly. Inspect only the files needed to answer or make the requested edit.