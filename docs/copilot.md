# Copilot CLI y VS Code

## Proxy compacto

[compact-tool-proxy.py](../scripts/compact-tool-proxy.py) reenvía `/v1/chat/completions` al motor local. Acorta las descripciones de herramientas conocidas. Cuando Copilot anuncia el revisor integrado `code-review`, orienta a Inkling hacia ese agente si no hay un skill de revisión y completa el argumento obligatorio `name` si falta en la llamada. Los cuatro identificadores de contexto se traducen a `inkling-2-mini` en el cable. El proxy acepta peticiones de loopback con `X-Inkling-Key` o `Authorization: Bearer` y registra tamaños, tiempos y contadores.

Generá una clave local una vez con `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Agregá el objeto de [vscode-chatLanguageModels.example.json](../config/vscode-chatLanguageModels.example.json) al array de `%APPDATA%\Code\User\chatLanguageModels.json`. Usá la misma clave en `apiKey` y en `X-Inkling-Key`. El proxy lee esa entrada, también cuando el cliente es Copilot CLI. Mantené los archivos con claves dentro de tu perfil de usuario.

## TUI de Copilot CLI

Agregá el proveedor y su modelo de [copilot-providers.example.json](../config/copilot-providers.example.json) a `%USERPROFILE%\.copilot\providers.json`. Si el archivo ya contiene entradas, incorporá las nuevas en los arrays `providers` y `models`. Usá la misma clave local del proxy.

Reabrí `copilot` y usá `/model` para elegir **Inkling 2 Mini**. Las flechas izquierda y derecha ajustan el esfuerzo de razonamiento. Para cambiar el presupuesto con una sola entrada, resaltá Inkling, presioná `Ctrl+X`, luego `M` y elegí **Edit model settings**. Ingresá el total y el prompt de la tabla. Guardá con `Enter`, volvé con `Esc` y seleccioná Inkling otra vez. Este camino se verificó en CLI 1.0.116 con el perfil 128K y una solicitud al motor local. El atajo `Tab` del selector depende de las variantes de contexto que anuncia el catálogo del CLI. [Selector de modelos](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/choose-a-model), [Referencia de providers.json](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference#providersjson)

| Perfil | Contexto total | Prompt | Salida |
| --- | ---: | ---: | ---: |
| 74K | 73728 | 49152 | 24576 |
| 128K | 131072 | 106496 | 24576 |
| 200K | 204800 | 180224 | 24576 |
| 256K | 262144 | 237568 | 24576 |

## VS Code e Inkling Fast

La plantilla de VS Code registra los cuatro tamaños como perfiles del mismo backend. El ajuste de instrucciones usa [inkling-compact-prompt.yaml](../config/inkling-compact-prompt.yaml) y los overrides en [vscode-settings.example.json](../config/vscode-settings.example.json). Copiá el YAML a tu directorio `Code\User` y reemplazá la ruta de ejemplo en las entradas `promptOverrideFile` antes de integrarlas en `settings.json`. Estos overrides corresponden al Agent Host de Copilot probado en la máquina.

Copiá [inkling-fast.agent.md](../config/inkling-fast.agent.md) a `%USERPROFILE%\.copilot\agents\`. El agente declara los identificadores con prefijo `customendpoint/` de VS Code y el identificador `provider/id` de CLI. Así `/agent inkling-fast` puede resolver su modelo local con la política `required`. Si renombrás el grupo, actualizá el proveedor, los identificadores del agente, el proxy y el hook.

## Ediciones nativas

Como opción, copiá [inkling-native-edits.example.json](../config/inkling-native-edits.example.json) a `%USERPROFILE%\.copilot\hooks\inkling-native-edits.json` y actualizá la ruta del script. El hook confirma el modelo de la sesión y detecta mediante el AST de PowerShell algunas escrituras directas, como `Set-Content` y `[System.IO.File]::WriteAllText`. La respuesta del hook le indica al agente que use `edit` o `create` y cómo recuperar un match fallido. El flujo verificado fue escritura directa rechazada, reintento con `edit` y verificación por terminal. Las lecturas y los comandos normales de pruebas y formato pasan por la terminal. [Hooks de Copilot](https://docs.github.com/en/copilot/reference/hooks-reference)
