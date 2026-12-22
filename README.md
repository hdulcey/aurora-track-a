# Asistente de Aurora · Proyecto integrador, Track A

Héctor Dulcey Astudillo · Optimizar y escalar sistemas de IA

Asistente de atención al cliente servido con vLLM en una T4, con un gateway que protege la latencia y manda el exceso a un respaldo. Con 40 conversaciones cumple el TTFT p95 de 500 ms (296 ms) y el ITL p95 de 50 ms (22 ms). Con 60 cumple el TTFT (368 ms), pero no el ITL (129 ms).

El análisis completo está en `docs/design_doc.pdf`.

## Cómo correr las mediciones (Colab, GPU T4)

1. Abrir `notebooks/proyecto_track_a_hector_dulcey.ipynb` en Colab y elegir el entorno GPU T4.
2. Ejecutar todo. La segunda celda escribe el código, así que no hace falta subir nada más.
3. Tarda unas 4 horas. Los resultados quedan en `aurora-track-a/resultados`.

El harness (`harness_a.py`, sha `fb183dae205e`) es el oficial, sin cambios.

## Cómo levantar el servicio

```bash
pip install -r requirements.txt

# 1. El modelo
vllm serve Qwen/Qwen2.5-1.5B-Instruct-AWQ --dtype half --max-model-len 2048 \
  --gpu-memory-utilization 0.90 --enable-prefix-caching --quantization awq --port 8000

# 2. La API de respaldo simulada
uvicorn aurora.api_simulada:app --port 8090

# 3. El gateway
MODELO=Qwen/Qwen2.5-1.5B-Instruct-AWQ MAX_SIN_TOKEN=3 MAX_EN_CURSO=32 \
  uvicorn aurora.gateway:app --port 8080

# 4. Una pregunta
curl -N localhost:8080/chat -H 'Content-Type: application/json' \
  -d '{"mensaje": "Se me perdió la tarjeta, ¿cuánto cuesta otra?"}'
```

## Pruebas sin GPU

```bash
python -m pytest tests
```

La API simulada hace también el papel de la T4. Se prueba la anonimización, los filtros y las cinco fases del respaldo.

## Qué hay en cada archivo

| Archivo | Para qué sirve |
| --- | --- |
| `aurora/gateway.py` | Control de admisión, circuit breaker, respaldo y filtro de salida |
| `aurora/anonimizar.py` | Cambia datos personales por marcadores y revisa lo que sale |
| `aurora/filtros.py` | Bloquea inversión, datos de terceros e inyección de instrucciones |
| `aurora/faq.py` | Buscador de preguntas frecuentes y armado del prompt |
| `aurora/carga.py` | Conversaciones con pausas y ráfagas, como complemento del harness |
| `aurora/calidad.py` | Evaluación con 100 preguntas y 23 mensajes adversariales |
| `aurora/prueba_respaldo.py` | Las cinco fases: normal, pico, T4 caída, todo caído y regreso |
| `aurora/api_simulada.py` | API de respaldo simulada |
| `aurora/graficas.py` | Gráfica del antes y el después |
| `datos/` | System prompt, preguntas frecuentes y sets de evaluación (inventados) |
| `resultados/` | CSV y gráficas de la corrida del 22 de diciembre de 2026 |
| `docs/` | Design doc con anexos y ADR-003 |

## Limitaciones

- La API de respaldo es simulada. Para usar una real hay que apuntar `RESPALDO_URL` a un proveedor compatible con OpenAI y agregar la autenticación en `_sse`.
- Las preguntas de evaluación son inventadas. No hay conversaciones reales de Aurora.
- El anonimizador reconoce números, correos y nombres presentados con frases como "me llamo". Un nombre suelto se le puede pasar.
- Las pruebas del respaldo se corrieron con `MAX_SIN_TOKEN=4`; la configuración final usa 3.
