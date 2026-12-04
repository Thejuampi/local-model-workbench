# RDNA4 en Windows

## Versiones del kernel

Desde el widget, abrí **Details → Kernel** y elegí la versión para el próximo arranque. El menú marca cuál está corriendo. Para agregar estas versiones en otra instalación, elegí **Import versions…** y abrí `rdna4/kernel-versions.json` de este repo. El widget comprueba y guarda los módulos disponibles. El widget incluye un selector nativo de versiones.

| Versión del módulo | Etiqueta Git de Workbench | Qué contiene |
| --- | --- | --- |
| `r87` | `rdna4-r87` | Kernel de referencia de la instalación medida en la RX 9070 XT |
| `r87-iq4` | `rdna4-r87-iq4.1` | R87 con el verificador de expertos IQ4 que probamos por separado en la GPU |

Para administrar el módulo predeterminado desde la raíz de Workbench:

```powershell
python scripts/kernel.py list
python scripts/kernel.py use r87-iq4
python scripts/kernel.py use r87
```

El comando detecta el módulo de la instalación configurada, guarda la versión anterior en `work/kernel-cache`, verifica los SHA-256 y reemplaza el archivo de forma atómica. El widget usa ese archivo al elegir **Use engine default**. Una versión elegida explícitamente desde el widget tiene prioridad en los motores que inicia. Para una instalación independiente, pasá `--installed RUTA_AL_MODULO` antes de `list` o `use`.

En una máquina nueva, reconstruí la versión con el checkout del motor y el LLVM del SDK indicados abajo. También podés importar una copia exacta que ya tengas.

```powershell
python scripts/kernel.py build r87 work/rdna4-amd-infer
python scripts/kernel.py build r87-iq4 work/rdna4-amd-infer
python scripts/kernel.py import work/rdna4-amd-infer/engine/build/ie_inkling_kernels.hsaco
```

El bloque de versiones identifica el módulo de GPU `ie_inkling_kernels.hsaco`. Para reproducir el ejecutable del widget y el backend que acompañan a R87, aplicá el overlay del siguiente apartado, seguido de los parches `rdna4-prefill-progress.patch` y `rdna4-checkpoint-writer.patch`, en ese orden, antes de compilar. Los parches del widget están disponibles en su repositorio de origen.

Para reproducir el ejecutable usado tras los bloqueos en Windows, aplicá también este parche desde la raíz de Workbench antes de compilar.

```powershell
$patch = (Resolve-Path rdna4/r87-windows-watchdog.patch).Path
git -C work/rdna4-amd-infer apply --check $patch
git -C work/rdna4-amd-infer apply $patch
```

En una RX 9070 XT registramos dos `LiveKernelEvent 141` que coincidieron con errores HIP 719 del motor R87. El parche desactiva por defecto en Windows la ruta H17 exacta, que espera a otros grupos de trabajo dentro de la GPU. Al iniciar, el bit 142 de la máscara de kernels debe estar apagado (`mask3 & 0x4000` vale cero en el log del motor). El cambio funciona con ambos módulos del selector. Si ocurre otro error HIP, el log también indica la función y la línea del host que lo detectó. Esa línea ayuda a investigar el fallo asíncrono. Los eventos por sí solos no identifican qué kernel se bloqueó. [Definición de LiveKernelEvent 141](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x141---video-engine-timeout-detected)

Para reconstruir `r87-iq4`, el clon del upstream debe contener la revisión del nuevo verificador. Si preparaste un clon superficial con solo R87, agregá `git -C work/rdna4-amd-infer fetch origin 7fd2ec490ef64797806c220ffd6238a74f462082`. El build usa los objetos de Git aunque ese checkout tenga cambios locales. Para recuperar también los scripts y el perfil de una fecha, usá `git switch --detach <etiqueta>` en Workbench.

## Motor y compatibilidad

Para diagnosticar un fallo durante el muestreo DSpark, aplicá `rdna4/r87-dspark-diagnostics.patch` después de `r87-windows-watchdog.patch` y recompilá el ejecutable. El widget activa la captura mediante `INKLING_WIDGET_GPU_DIAGNOSTICS=1`. El registro circular identifica la posición, la capa, el paso del borrador y el kernel o transferencia que esperaba el host. Una espera por trabajo anterior a esa sección figura como `prior-device-work`. La sincronización cambia los tiempos de ejecución y puede cambiar la frecuencia de un fallo. Reproducir un incidente requiere contrastar también el estado de caché, el módulo y el driver.

Para incluir sensores de AMD, compilá el lector con MinGW y el SDK oficial ADLX. Dejá `InklingAdlxSample.exe` junto a `ie-serve.exe`. El supervisor lo inicia y lo cierra con el motor durante el diagnóstico. [SDK ADLX](https://github.com/GPUOpen-LibrariesAndSDKs/ADLX)

```powershell
g++ -std=c++17 -O2 -static -municode "-I$sdk" rdna4/adlx-samples.cpp `
  "$sdk/SDK/ADLXHelper/Windows/Cpp/ADLXHelper.cpp" "$sdk/SDK/Platform/Windows/WinAPIs.cpp" `
  -o InklingAdlxSample.exe
```

Los cuerpos de solicitud grabados por el widget pueden contener datos privados. No los incluyas en un informe público.

La revisión probada es `90c7d2193cfe75249b1122ec4044403330ae15e0` de `SaloQT/rdna4-amd-infer`. Los kernels del build se dirigen a `gfx1201`. Prepará Git Bash, un GCC de Windows, el driver AMD y las herramientas AMD LLVM del SDK de usuario que requiere el upstream. Para este equipo se usaron los paquetes de usuario ROCm SDK 10.1.0 para Windows y `gfx1201`. El propio `engine/build-win.sh` documenta dónde buscar `amdclang.exe` y cómo configurar `LLVM_BIN`. [Instrucciones del motor](https://github.com/SaloQT/rdna4-amd-infer/blob/90c7d2193cfe75249b1122ec4044403330ae15e0/README.md)

Desde la raíz de Workbench:

```powershell
git clone https://github.com/SaloQT/rdna4-amd-infer.git work/rdna4-amd-infer
git -C work/rdna4-amd-infer checkout --detach 90c7d2193cfe75249b1122ec4044403330ae15e0
python scripts/apply-rdna4-overlay.py work/rdna4-amd-infer --check
python scripts/apply-rdna4-overlay.py work/rdna4-amd-infer
```

Después ejecutá `sh build-win.sh` desde el directorio `engine` de esa copia. La receta valida cada archivo original y cada resultado con SHA-256. Una segunda ejecución reporta cero cambios. El upstream explica su situación de licencia en el README. El material de Workbench contiene las inserciones y sustituciones necesarias para preparar una copia local. [Nota de licencia del upstream](https://github.com/SaloQT/rdna4-amd-infer#readme)

Las correcciones tienen dos propósitos.

- El lector de GGUF acepta las claves `loop.start`, `loop.end` y `loop.count` de mainline. Cuando las consultas del bucle vienen por capa, las filas Q, K, V y FFN se reparten en los dos buffers que espera el plan del motor. Se conserva la lectura del formato agregado y se controla el rango de capas.
- Las llamadas Inkling marcadas como herramientas pueden contener tabulaciones y saltos literales en cadenas. El parser del motor los conserva como datos y los serializa con escape, incluso cuando una edición llega por streaming. La prueba en `engine/tests/inkling_tool_whitespace_test.c` verifica la respuesta completa, el streaming y el tratamiento del texto ordinario.

Para correr esa prueba en PowerShell, desde `engine` y con los headers generados por el build:

```powershell
$sources = @(
    'src/common.c', 'src/gguf.c', 'src/model.c', 'src/plan.c', 'src/cpu.c',
    'src/hip.c', 'src/gen.c', 'prof/sm_profiler.c', 'src/tok.c', 'src/json.c',
    'src/chat.c', 'src/vision.c', 'tests/inkling_tool_whitespace_test.c'
)
gcc -std=c11 -O1 -g -D_GNU_SOURCE -D_FILE_OFFSET_BITS=64 -Ibuild `
    -o build/inkling-tool-whitespace-test.exe @sources `
    -lm -lws2_32 -lpthread -lole32 -lwindowscodecs -luuid
.\build\inkling-tool-whitespace-test.exe
```

## Pesos y arranque

El archivo de entrada probado fue `Inkling-2-Mini-AD-IQ3_XXS.gguf` de `AtomicChat/Inkling-2-Mini-GGUF`, revisión `309509848b3151419aa26d069eb03db57fd29a00`. El SHA-256 del archivo de origen fue `4c0646204264788895b595704045a413f9ba13537aa8268b006428802bacaa9d`. Para el perfil de 256K se recuantizó solo `output.weight` de Q8_0 a Q4_K. El script [requant-inkling-head.py](../scripts/requant-inkling-head.py) reproduce ese paso en Windows con NumPy y una DLL de ggml que exponga `ggml_quantize_chunk`.

```powershell
hf download AtomicChat/Inkling-2-Mini-GGUF Inkling-2-Mini-AD-IQ3_XXS.gguf `
    --revision 309509848b3151419aa26d069eb03db57fd29a00 --local-dir work/models
python scripts/requant-inkling-head.py work/models/Inkling-2-Mini-AD-IQ3_XXS.gguf `
    work/models/Inkling-2-Mini-AD-IQ3_XXS-fast.gguf C:/path/to/ggml-base.dll
```

El detalle del formato y los archivos originales está en el [modelo oficial](https://huggingface.co/thinkingmachines/Inkling-2-Mini) y en el [GGUF utilizado](https://huggingface.co/AtomicChat/Inkling-2-Mini-GGUF/tree/309509848b3151419aa26d069eb03db57fd29a00).

Prepará primero [la configuración de Copilot y su clave local](copilot.md#proxy-compacto). Luego iniciá el proceso en PowerShell 7:

```powershell
.\scripts\start-inkling.ps1 `
    -Engine work/rdna4-amd-infer/engine/build/ie-serve.exe `
    -Kernels work/rdna4-amd-infer/engine/build/ie_kernels.hsaco `
    -Model work/models/Inkling-2-Mini-AD-IQ3_XXS-fast.gguf
```

El motor y los objetos `.hsaco` auxiliares van juntos en el directorio de build. El motor responde en `127.0.0.1:8090` y el proxy en `127.0.0.1:8091`. `-Context` ajusta la capacidad física del proceso. Los límites configurados en Copilot deben caber dentro de esa capacidad.

En la RX 9070 XT de 16 GiB, agregá `-Draft work/models/Inkling-2-Mini-DSpark-Q4_K.gguf` al comando anterior para acelerar la salida. El modelo principal verifica los tokens que adelanta DSpark. Este perfil usa cinco propuestas por paso, umbral 0,6 y ventana global del borrador de 8.192 tokens. Desactivar la copia auxiliar de pesos Q8 del motor (`IE_INKLING_Q8_REPACK=0`) liberó 326 MiB de VRAM. El ensayo mantuvo los expertos del modelo en la GPU (`IE_MOE_CACHE_SLOTS` sin definir), el contexto de 262.144 y la reserva del cliente de 24.576 tokens.

Para recuperar el contexto al volver de otro agente, pasá `-PromptCacheDirectory` con una carpeta privada en un SSD rápido. Los archivos contienen tokens de las conversaciones. El perfil usa hasta 8 GB de disco y desactiva la copia permanente en RAM. El parche del motor limita la cola de escritura incluso si un solo checkpoint supera su presupuesto. El repositorio del widget publica sus parches del motor.


## Perfil del widget validado con OpenCode

La referencia es el commit `43abb7f3d59d1c2db78e8042734f32c8197fb822` del autor. En un checkout de esa revisión, aplicá `rdna4/main-43abb7f-widget.patch` con `git apply` y compilá desde `engine` con `build-win.sh`. El parche conserva el progreso de precarga, la escritura de checkpoints y el reconocimiento de herramientas de los perfiles anteriores. Incluye la captura de fallos HIP y el historial cifrado. El host utiliza el camino de ejecución de Windows que evita el controlador persistente H17 por defecto.

Configurá el ejecutable y los módulos de esa compilación juntos, en una carpeta versionada. Usá la misma configuración de Inkling Mini con contexto 262144, `--chunk 512` y `IE_INK_GLOB_KV=q4rot`. Omití `--dspark`, `--draft` y `--draft-pmin` para el perfil de generación directa que completó la sesión. Elegí un directorio de caché propio para la revisión. El menú de kernels del widget selecciona el módulo de la próxima ejecución; para volver a un host anterior restaurá también su ejecutable, sus argumentos y su caché.

Con PowerShell 7.5 o posterior, `scripts/replay-inkling-incident.ps1 -Incident CARPETA` enumera las solicitudes guardadas sin imprimir el texto. Agregá `-Port PUERTO` para repetirlas en orden sobre un motor de prueba con la misma configuración. El script consume la respuesta en streaming y deja las llamadas a herramientas sin ejecutar. Si el historial comienza después de la rotación o la caché ya tenía checkpoints al arrancar, el estado inicial puede diferir. Para comprobar el volcado completo con un fallo controlado de CPU, ejecutá `python tests/check_gpu_full_dump.py CHECKOUT_CON_PARCHE`.

## Estado de DSpark (diciembre 2026)

El borrador DSpark está **desactivado en el perfil del widget** hasta que el motor corrija el defecto de `rdna4/dspark-hip719-report.md`. Con el borrador activo, el motor murió cinco veces en ocho repeticiones de la misma sesión de 11 solicitudes (HIP 719 + `LiveKernelEvent 141`), con y sin caché de disco, y también con la sincronización por dispatch del parche de diagnóstico. El anillo de diagnóstico que sobrevivió a una de esas caídas nombra el kernel en vuelo: `ie_dspark_gemv_q4k_zsync_r5` (proyección RNN, grid 96), paso 0 del borrador, con el dispositivo en reposo y argumentos válidos. Sin el borrador, la misma carga, el mismo binario y los mismos módulos completan 16 de 16 solicitudes, incluidos los reinicios del motor. El informe con la receta de reproducción, la matriz de caídas y el volcado del anillo está en rdna4/dspark-hip719-report.md. Los harnesses de medición se conservan fuera de este repositorio.


### Correccion aplicada (3 de diciembre de 2026)

La causa reproducible fue la tabla `markov.w1.weight` del borrador, de 54,7 MB, fijada en memoria
host y leida directamente por kernels de la GPU en cada paso del borrador. Mover los mismos bytes a
VRAM elimino todos los fallos observados: 8 de 8 repeticiones completas del camino zero-sync y 3 de
3 del camino legacy, con 11 de 11 solicitudes cada una. En una prueba A/B de 128 tokens de salida,
cinco ejecuciones alternadas por lado y sin trazas, la mediana paso de 121,2 tok/s con la tabla en
memoria host a 136,7 tok/s con la tabla en VRAM (12,8% mas rapido). Cuesta unos 55 MB de VRAM y no
modifica kernels ni agrega sincronizaciones. El parche esta en
`rdna4/patches/dspark-w1-vram.patch`; `IE_DS_W1_HOST=1` restaura la disposicion anterior. El perfil
del widget quedo activado con cinco borradores, umbral 0,6 y el ejecutable
`main-43abb7f-dspark-w1vram.1`; el motor arranco con 3,95 GB de VRAM libre y una solicitud real
midio 138,9 tok/s.
