# Benchmarks de Inkling 2 Mini

Mediciones del 25 y 26 de noviembre de 2026 en Windows 11 con una Radeon RX 9070 XT de 16 GB. La carga fue una sesión real de análisis de datos de un dispositivo wearable. Los CSV llevan solo contadores y tiempos. Cada perfil registra sus propias solicitudes y su estado de caché.

| Perfil | Requests | Entrada tok/s | Salida tok/s | TTFT mediana (s) |
| --- | ---: | ---: | ---: | ---: |
| llama.cpp, historial existente | 26 | 165,4 | 18,4 | 6,289 |
| llama.cpp, corrida fría | 3 | 56,2 | 34,1 | 61,338 |
| RDNA4, KV f16, sin draft | 41 | 4.042,3 | 88,7 | 0,749 |
| RDNA4, q4rot con DSpark | 69 | 4.080,0 | 146,1 | 0,415 |
| RDNA4, DSpark con reserva de VRAM, replay | 3 | 1.359,6 | 94,6 | 27,880 |
| RDNA4, q4rot sin draft, perfil instalado | 2 | 4.635,6 | 113,4 | 2,387 |

Calculá la tabla con `python scripts/summarize-benchmark.py`. Entrada y salida son la suma de tokens de su fase dividida por la suma de tiempos de esa fase. TTFT es la mediana por solicitud. Las corridas combinan motores, cuantizaciones, distintos estados de caché y longitudes de conversación. Sirven para comparar los perfiles que se probaron en la práctica y orientar qué variable medir de forma aislada.

## Contexto largo

[context-sweep.csv](context-sweep.csv) guarda el tamaño realmente tokenizado, la parte cacheada, prefill y generación. En la prueba de carga, el punto de **253.970 tokens de entrada** generó **74,6 tok/s**. Al subir a **319.567** y **384.970**, la salida cayó a **29,3** y **16,5 tok/s**, respectivamente. El tamaño útil se decidió junto con la reserva de salida. El perfil 256K de Copilot anuncia **237.568 de prompt** y **24.576 de salida**. Las pruebas largas de carga no establecen una cobertura de recuperación para cualquier texto.

En el control de recuperación, la corrida a **253.972 tokens** recuperó las tres claves sembradas y cerró a **20,1 tok/s**. La calibración y el barrido de carga usaron solicitudes distintas. Compará sus modalidades por separado al retomar las pruebas.

## Repetir una comparación

### Kernel IQ4 de verificación

Con seis tokens y cuatro juegos de pesos rotativos (251 MB en total), el kernel `r87-iq4` dio entre **1,031× y 1,064×** el rendimiento de `r87` en la RX 9070 XT. Cada factor es la mediana de 15 pares de mediciones, alternando qué versión corre primero. Las salidas coincidieron bit por bit. Los casos con pesos reutilizados se informan por separado. [Primera corrida](iq4-backport-9070xt.json) · [Repetición](iq4-backport-repeat-9070xt.json)

Para repetir con las dos copias verificadas del módulo:

```powershell
python benchmarks/iq4_verify_bench.py RUTA_MODULO_R87 RUTA_MODULO_R87_IQ4 --out work/iq4-run.json
```

La exploración inicial comparó R87 con el módulo de la revisión completa `43abb7f3d59d1c2db78e8042734f32c8197fb822`, con un único juego de pesos. El JSON conserva los hashes y tiempos de ese ensayo anterior. Los tok/s de las pruebas de conversación de esa revisión figuran con el perfil `main-ds-lean`. [Primer ensayo](iq4-verify-9070xt.json) · [Pruebas del backend completo](decode-9070xt.csv)

### Generación con DSpark en la RX 9070 XT

El 30 de noviembre se repitió un turno real de herramientas y se pidió escribir una función Go a partir de ese historial. La prueba de escritura sostenida limita cada muestra a 3.072 tokens. La prueba de implementación deja terminar la respuesta. Los tokens de salida que cuenta el servidor incluyen razonamiento, texto y argumentos de herramientas. El tiempo total incluye la espera inicial. [Mediciones por solicitud](decode-9070xt.csv)

Los perfiles usan el mismo IQ3_XXS-fast, contexto físico de 262.144, lote de 512 y KV global q4rot. `r87` es el motor instalado sin borrador. `r87-ds` agrega DSpark con cinco propuestas por paso. Los perfiles con `lean` también desactivan la copia auxiliar Q8 de 326 MiB. `main` corresponde a la revisión `43abb7f`. Las llamadas de herramienta de calibración usan temperatura cero y semilla 42. La escritura de código y la reproducción de los turnos históricos usan temperatura uno.

La fila `edge` usa 235.591 tokens de entrada. La corrida `long-run1` llega desde un contexto de 200K ya restaurado. En `candidates` el motor debe cargar casi los 235K. La columna `output_tok_s` mide solo generación y permite comparar esas filas. Para comparar el tiempo hasta el primer token hay que considerar cuántos tokens se recuperaron de caché.

Con el motor R87, generar 3.072 tokens sobre 22.725 de entrada pasó de 27,76 a 23,56 segundos con DSpark y la copia Q8 desactivada. A 235.591 tokens, la llamada de herramienta pasó de 71,6 a 128,6 tok/s. El perfil con la copia Q8 activa cayó a 37,5 tok/s en ese punto y a 34,1 tok/s en el siguiente pedido corto. Con la copia desactivada, una prueba adicional alcanzó 96,2 tok/s a 260.172 tokens. Esa entrada supera el presupuesto de entrada del cliente y prueba el espacio que una respuesta puede llegar a ocupar dentro del motor.

La revisión `43abb7f` con los mismos ajustes dio 133,1 tok/s en la escritura de 3.072 tokens y 132,2 tok/s en la herramienta a 235.591 tokens. Seis turnos históricos, incluido el que anteriormente terminó con HIP 719, completaron en ambas revisiones. Los argumentos de herramienta y la extensión de las respuestas pueden cambiar con el muestreo.

### Cambio de agente

El 30 de noviembre se reprodujeron dos turnos consecutivos reales por el relay de OpenCode, con un pedido de otro agente entre ellos. Para la prueba larga se amplió el primer resultado de herramienta con cuatro copias de resultados capturados. El turno principal llegó a 200.240 tokens y su continuación a 200.737. Cada perfil arrancó con la caché vacía, usó los mismos pesos IQ3_XXS, contexto de 262.144, temperatura cero y semilla 42. La repetición solicitó lotes de 1.024 y el motor los ajustó a 512. La corrida SATA usó un límite de salida de 512. Las corridas NVMe y la referencia usaron 24.576. Los argumentos generados para las herramientas pueden variar entre una precarga fría y una restauración. [Mediciones por turno](context-switch.csv)

1. Usá una copia desechable del mismo checkout y prepará la misma entrada de trabajo en ambos motores.
2. Reiniciá o limpiá la caché para las mediciones frías. Conservá un prefijo idéntico para las mediciones calientes y anotá los tokens cacheados.
3. Registrá prompt total, prompt evaluado, tiempo de prefill, tokens y tiempo de salida, TTFT y tiempo total por request. Documentá el GGUF, el backend, la capacidad física, el presupuesto del cliente y DSpark.
4. Para el límite largo, incrementá la entrada con el presupuesto de salida fijo. Agregá claves de recuperación con posición conocida para validar algo más que la aceptación del prompt.


## OpenCode en la RX 9070 XT, 1 de diciembre de 2026

Se reconstruyeron las solicitudes de una sesión real de configuración de Copilot usando OpenCode 2.4.3, sus herramientas y los resultados que había guardado. La reconstrucción dio un token menos por entrada. El modelo generó llamadas de herramienta reales; el cliente de prueba validó los argumentos sin aplicarlos otra vez al equipo. Se conservaron 262.144 tokens de contexto, 24.576 de salida y esfuerzo `xhigh`. Las semillas de los dos incidentes históricos son desconocidas.

| Motor y perfil | Solicitudes completadas | Resultado |
| --- | ---: | --- |
| `main@43abb7f` con DSpark | 4/5 | HIP 719 a 41.333 tokens, Windows 141 y 117 |
| Mismo motor con DSpark, H17 y zsync desactivados | 10/11 | HIP 719 a 45.994 tokens |
| Mismo motor con generación directa en GPU y H17 desactivado | 22/22 | Secuencia completa y siete repeticiones tras reiniciar |
| Widget con ese perfil y el host integrado | 15/15 | 10.204 tokens de salida a 109,6 tok/s y 21 llamadas de herramienta válidas. Entrada fría a 4.564 tok/s |

El perfil estable prescinde del borrador DSpark. La comparación muestra una forma de evitar el cuelgue en esta carga. El error asíncrono de HIP conserva abierta la identificación del kernel o del defecto del driver que lo origina. Las velocidades de salida se calcularon dividiendo los tokens por el tiempo de generación acumulado. El CSV contiene los contadores por turno. [Mediciones](opencode-9070xt-watchdog.csv)
