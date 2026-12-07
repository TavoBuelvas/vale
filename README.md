# 💜 Vale · Asistente de finanzas personales por voz en Google Cloud

Proyecto final de **Computación en la Nube** · Maestría en Inteligencia Artificial y Ciencia de Datos · Universidad Autónoma de Occidente · **Grupo 12**

**App en producción:** https://vale-app-128251707530.us-central1.run.app

## Qué es Vale

Le dices a Vale *"salí a cine con mi novia y me gasté 200 mil"* y ella lo convierte en un movimiento ordenado: **gasto · $200.000 · entretenimiento · gusto · ocasional**. Tú confirmas con un toque, ves cómo va tu mes frente a la regla **50/30/20** (necesidades, gustos y ahorro) y, el día 1 de cada mes, Vale te escribe un resumen con un consejo.

![Cómo funciona Vale](docs/como_funciona.png)

## Arquitectura

Serverless y orientada a eventos, con 11 servicios de Google Cloud. La API es privada: solo la app y Cloud Scheduler pueden invocarla.

![Arquitectura de Vale](docs/arquitectura.png)

| Servicio | Uso |
| :--- | :--- |
| Cloud Run | App (Streamlit, pública) y API (FastAPI, privada); escalan a cero |
| Vertex AI · Gemini 3.8 Flash | Entiende audio y texto con un esquema JSON obligatorio; escribe el resumen mensual |
| Firestore | Movimientos y resúmenes de cada persona |
| Pub/Sub | Evento `movimiento-registrado` con suscripción directa a BigQuery |
| BigQuery | Tabla `vale.movimientos` particionada por mes |
| Cloud Scheduler | Resumen mensual el día 1 a las 7:00 a. m. (hora de Colombia) |
| IAM | `sa-vale-api`, `sa-vale-app`, `sa-vale-scheduler` con mínimo privilegio |
| Cloud Build + Artifact Registry | Construcción y almacenamiento de las imágenes |
| Cloud Logging | Registros de cada llamada |
| Cloud Billing | Presupuesto mensual con alertas al 50, 80 y 100 % |

## Estructura del repositorio

```
vale/
├── api/        API FastAPI + corazón de IA (vale_ia.py) + scripts de prueba
├── app/        App Streamlit (registro por voz y tablero del mes)
├── infra/      Script de toda la infraestructura (gcloud y bq)
├── pruebas/    Frases de prueba y resultados de precisión
└── docs/       Diagramas
```

## Rutas de la API

| Método y ruta | Qué hace |
| :--- | :--- |
| `GET /salud` | Estado de la API |
| `POST /interpretar` | Audio o texto → movimiento sugerido (no guarda) |
| `POST /movimientos` | Guarda el movimiento confirmado en Firestore y publica el evento |
| `GET /movimientos?usuario&mes` | Movimientos del mes, totales y reparto 50/30/20 |
| `DELETE /movimientos/{id}` | Borra un movimiento |
| `POST /resumen` · `GET /resumen` | Genera o lee el resumen del mes |
| `POST /resumenes/generar` | Lo llama Cloud Scheduler el día 1 |

## Cómo desplegarlo

En Cloud Shell, desde la raíz del repositorio:

```bash
bash infra/crear_infraestructura.sh
```

El presupuesto se crea en la consola: **Facturación → Presupuestos y límites**.

## Resultados

Prueba con 20 frases colombianas ([detalle](pruebas/resultados.md)): **100 %** en valor, **100 %** en categoría y **95 %** en naturaleza, con **3,5 s** de respuesta promedio.

```bash
cd api && pip install -r requirements.txt
python3 probar.py "me gasté 40 lucas en pola con los parceros"
python3 probar.py --frases ../pruebas/frases_prueba.csv
```

## Equipo

- Gustavo Adolfo Buelvas Macea
- Willy Daniel Rosero
- Sahin Pérez

Profesor: Juan Guillermo Gómez Torres
