# Notas de diagnóstico

## Separar latencia y rendimiento

Buscá primero tiempo hasta el primer token, tokens evaluados de entrada y tokens de salida. En una respuesta con caché, el total de tokens de entrada incluye el prefijo reutilizado. Para calcular el rendimiento de prefill, usá solo el tramo evaluado. En Copilot, cada lectura o salida de terminal puede volver a entrar al turno siguiente. La duración de la tarea también incluye cada pausa entre inferencia y herramienta.

En Windows, alineá la hora de cada request de `ie-serve` con los contadores de GPU del PID del servidor. En un intervalo con esos contadores, el mayor valor de motor observado fue de 4,31 % en el motor de copia. Otra muestra registró 13.463 MiB de VRAM dedicada para el PID. Son medidas de WDDM y memoria reservada. Para medir ocupación global o potencia del dispositivo, usá las métricas del driver AMD. [AMD ADLX](https://gpuopen.com/adlx/)

## Catálogo de skills

Se comprobó la hipótesis de duplicación con Copilot CLI 1.0.116, el catálogo público de Awesome Copilot y una lectura real en el mismo chat.

| Configuración | Entradas en el sistema | Entradas en la herramienta skill | Coincidencias simultáneas |
| --- | ---: | ---: | ---: |
| Instrucciones de fábrica | 30 | 0 | 0 |
| Prompt de reemplazo | 0 | 30 | 0 |

El experimento confirmó que la ubicación del catálogo cambia con el prompt. Las capturas de perfiles diferentes de VS Code no permiten atribuir duplicación a una solicitud de fábrica. El caso upstream quedó cerrado con ese alcance.

## Llamadas de herramienta y pruebas

El incidente de edición fue una llamada con tabulaciones literales en una cadena JSON. Copilot registró cero llamadas en ese turno. Workbench reúne instrucciones explícitas de edición, la prueba del parser nativo y el hook opcional de redirección a las herramientas de archivo.

Para comprobar un cambio en una tarea real, fijá el modelo, la cuantización, el contexto, el presupuesto de salida y el checkout. Verificá en la traza que Copilot registró `edit` o `create`, compará el archivo obtenido y corré las pruebas. Durante una sesión supervisada, acordá el bloque que implementa el agente y reservá la revisión y las correcciones para quien lo dirige.
