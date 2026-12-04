# Local Model Workbench

Configuración y mediciones para ejecutar **Inkling 2 Mini** en una **Radeon RX 9070 XT de 16 GB**, con Windows 11, VS Code y GitHub Copilot CLI. El backend RDNA4 y el proxy corren en loopback.

| Quiero… | Dónde |
| --- | --- |
| Preparar el motor, el GGUF y la GPU | [RDNA4 en Windows](docs/rdna4.md) |
| Elegir un kernel o volver a una versión anterior | [Versiones del kernel](docs/rdna4.md#versiones-del-kernel) |
| Usar el modelo y cambiar contexto o razonamiento | [Copilot CLI y VS Code](docs/copilot.md) |
| Entender el prefill y comparar los motores | [Benchmarks](benchmarks/README.md) |
| Revisar las correcciones de herramientas y del contexto | [Notas de diagnóstico](docs/diagnostico.md) |

El perfil de la RX 9070 XT usa **262.144 tokens de contexto**, **24.576 de salida**, KV global **q4rot** y DSpark con cinco propuestas. En la prueba de escritura de 3.072 tokens dio **130,4 tok/s de salida** con el kernel R87. [Mediciones por solicitud](benchmarks/decode-9070xt.csv)

El repositorio reúne scripts propios, plantillas y datos numéricos. El motor se obtiene de su upstream y se prepara localmente con una receta verificada por SHA-256. Los pesos se descargan de su repositorio de modelos. [Upstream RDNA4](https://github.com/SaloQT/rdna4-amd-infer), [Inkling 2 Mini](https://huggingface.co/thinkingmachines/Inkling-2-Mini)

## Verificación

Desde la raíz del repositorio, con Python 3.11 o posterior:

```powershell
python -B -m unittest discover -s tests -v
python -B scripts/summarize-benchmark.py
```

Con OpenCode y el widget activos, `python tests/check_opencode_read.py` abre una sesión archivada con permiso de lectura para el lanzador y le pide a Inkling que lo inspeccione. Comprueba cada intento de herramienta, la ruta y la respuesta. Usá `--full-profile` para medir qué herramienta elige con el menú habitual del agente, o `--session ID` para verificar un turno anterior.
