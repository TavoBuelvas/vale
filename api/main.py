"""API de Vale (FastAPI) — corre en Cloud Run.

Rutas:
  GET  /salud                      ¿Está viva la API?
  POST /interpretar                Audio o texto -> movimiento sugerido (NO se guarda todavía)
  POST /movimientos                La persona confirmó -> se guarda en Firestore y se avisa a Pub/Sub
  GET  /movimientos?usuario&mes    Movimientos del mes + totales para el tablero
  DELETE /movimientos/{id}         Borrar un movimiento mal registrado
  POST /resumen?usuario&mes        Vale escribe el resumen del mes (y lo guarda)
  GET  /resumen?usuario&mes        El resumen guardado
  POST /resumenes/generar          Lo llama Cloud Scheduler el día 1: resume el mes anterior de todos
"""
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from google.cloud import firestore, pubsub_v1
from google.genai import errors
from pydantic import BaseModel, Field

from vale_ia import Categoria, Movimiento, interpretar, resumir

PROJECT_ID = os.environ.get("PROJECT_ID", "proyecto-uao-513102")
TOPICO = os.environ.get("TOPICO", "movimiento-registrado")
COLOMBIA = timezone(timedelta(hours=-5))  # los meses se cuentan en hora colombiana, no en UTC

# Tipo de audio según la extensión (los navegadores y curl a veces lo reportan mal)
TIPOS_AUDIO = {".wav": "audio/wav", ".mp3": "audio/mp3", ".ogg": "audio/ogg", ".opus": "audio/ogg",
               ".flac": "audio/flac", ".aac": "audio/aac", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".webm": "audio/webm"}

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("vale-api")

app = FastAPI(title="Vale API", version="1.0",
              description="Asistente de finanzas personales por voz · Grupo 12 · UAO")

_db = None
_publisher = None


def db():
    global _db
    if _db is None:
        _db = firestore.Client(project=PROJECT_ID)
    return _db


def publisher():
    global _publisher
    if _publisher is None:
        _publisher = pubsub_v1.PublisherClient()
    return _publisher


def movimientos_de(usuario: str):
    return db().collection("usuarios").document(usuario).collection("movimientos")


# ---------- Modelos de entrada y salida ----------

class MovimientoNuevo(BaseModel):
    """Lo que la app envía cuando la persona confirma (o corrige) lo que Vale entendió."""
    usuario: str = Field(description="Correo de la persona (viene del login de la app)")
    tipo: Literal["gasto", "ingreso"]
    valor: int = Field(gt=0)
    categoria: Categoria
    naturaleza: Literal["necesidad", "gusto", "ahorro", "no_aplica"]
    frecuencia: Literal["fijo", "ocasional"] = "ocasional"
    descripcion: str = ""
    origen: Literal["voz", "texto", "manual"] = "voz"
    fecha: Optional[datetime] = Field(default=None, description="Si no se envía, se usa la hora actual")


class MovimientoGuardado(MovimientoNuevo):
    id: str
    fecha: datetime


# ---------- Rutas ----------

@app.get("/salud")
def salud():
    return {"estado": "ok", "servicio": "vale-api", "hora": datetime.now(timezone.utc).isoformat()}


@app.post("/interpretar", response_model=Movimiento)
async def interpretar_movimiento(
    texto: Optional[str] = Form(default=None, description="Frase escrita, p. ej. 'pagué el arriendo 800 mil'"),
    audio: Optional[UploadFile] = File(default=None, description="Nota de voz (wav, mp3, ogg, m4a, webm)"),
):
    """Entiende la frase con Gemini. No guarda nada: la app muestra el resultado para que la persona confirme."""
    if not texto and not audio:
        raise HTTPException(400, "Envía un texto o un audio")
    try:
        if audio:
            datos = await audio.read()
            ext = "." + (audio.filename or "").rsplit(".", 1)[-1].lower()
            mime = TIPOS_AUDIO.get(ext) or audio.content_type or "audio/wav"  # la extensión manda
            return interpretar(audio=datos, mime_type=mime)   # el audio vive solo en memoria
        return interpretar(texto=texto)
    except errors.APIError as e:
        log.error("Gemini falló: %s", e)
        # 503 = la app debe ofrecer el registro manual
        raise HTTPException(503, "Vale no pudo entender en este momento. Registra el movimiento a mano.")


@app.post("/movimientos", response_model=MovimientoGuardado, status_code=201)
def guardar_movimiento(mov: MovimientoNuevo):
    """Guarda el movimiento confirmado en Firestore y publica el evento para BigQuery."""
    datos = mov.model_dump()
    datos["id"] = uuid.uuid4().hex[:12]
    datos["fecha"] = mov.fecha or datetime.now(timezone.utc)

    movimientos_de(mov.usuario).document(datos["id"]).set(datos)

    # Evento para BigQuery (mismas columnas que la tabla vale.movimientos)
    evento = {k: datos[k] for k in ("id", "usuario", "tipo", "valor", "categoria",
                                    "naturaleza", "descripcion", "origen")}
    evento["fecha"] = datos["fecha"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00:00")
    try:
        ruta = publisher().topic_path(PROJECT_ID, TOPICO)
        publisher().publish(ruta, json.dumps(evento, ensure_ascii=False).encode("utf-8")).result(timeout=10)
    except Exception as e:  # si Pub/Sub falla, el movimiento ya quedó guardado; solo se registra el error
        log.error("No se pudo publicar en Pub/Sub: %s", e)
    return datos


@app.get("/movimientos")
def listar_movimientos(
    usuario: str = Query(description="Correo de la persona"),
    mes: Optional[str] = Query(default=None, description="AAAA-MM, por defecto el mes actual"),
):
    """Movimientos del mes y totales por tipo y por naturaleza (para el tablero y la regla 50/30/20)."""
    return datos_del_mes(usuario, mes)


def datos_del_mes(usuario: str, mes: Optional[str]) -> dict:
    ahora = datetime.now(COLOMBIA)
    try:
        anio, m = map(int, (mes or ahora.strftime("%Y-%m")).split("-"))
        inicio = datetime(anio, m, 1, tzinfo=COLOMBIA)
        fin = datetime(anio + (m == 12), m % 12 + 1, 1, tzinfo=COLOMBIA)
    except ValueError:
        raise HTTPException(400, "El mes debe venir como AAAA-MM, por ejemplo 2026-11")

    consulta = (movimientos_de(usuario)
                .where(filter=firestore.FieldFilter("fecha", ">=", inicio))
                .where(filter=firestore.FieldFilter("fecha", "<", fin))
                .order_by("fecha", direction=firestore.Query.DESCENDING))
    lista = [d.to_dict() for d in consulta.stream()]

    ingresos = sum(x["valor"] for x in lista if x["tipo"] == "ingreso")
    gastos = sum(x["valor"] for x in lista if x["tipo"] == "gasto")
    por_naturaleza = {n: sum(x["valor"] for x in lista if x["tipo"] == "gasto" and x["naturaleza"] == n)
                      for n in ("necesidad", "gusto", "ahorro")}
    por_categoria = {}
    for x in lista:
        if x["tipo"] == "gasto":
            por_categoria[x["categoria"]] = por_categoria.get(x["categoria"], 0) + x["valor"]

    return {
        "usuario": usuario,
        "mes": inicio.strftime("%Y-%m"),
        "totales": {"ingresos": ingresos, "gastos": gastos, "balance": ingresos - gastos},
        "por_naturaleza": por_naturaleza,
        "por_categoria": dict(sorted(por_categoria.items(), key=lambda kv: -kv[1])),
        "movimientos": lista,
    }


@app.delete("/movimientos/{mov_id}", status_code=204)
def borrar_movimiento(mov_id: str, usuario: str = Query()):
    """Borra un movimiento mal registrado."""
    ref = movimientos_de(usuario).document(mov_id)
    if not ref.get().exists:
        raise HTTPException(404, "No existe ese movimiento")
    ref.delete()


# ---------- Resumen mensual ----------

def resumenes_de(usuario: str):
    return db().collection("usuarios").document(usuario).collection("resumenes")


def crear_resumen(usuario: str, mes: Optional[str]) -> Optional[dict]:
    datos = datos_del_mes(usuario, mes)
    if not datos["movimientos"]:
        return None
    texto = resumir(datos).model_dump()
    resumen = {**texto, "mes": datos["mes"], "usuario": usuario,
               "totales": datos["totales"], "creado": datetime.now(timezone.utc)}
    resumenes_de(usuario).document(datos["mes"]).set(resumen)
    return resumen


@app.post("/resumen")
def generar_resumen(usuario: str = Query(), mes: Optional[str] = Query(default=None)):
    """Vale lee los totales del mes y escribe un resumen con un logro, una alerta y un consejo."""
    try:
        resumen = crear_resumen(usuario, mes)
    except errors.APIError as e:
        log.error("Gemini falló en el resumen: %s", e)
        raise HTTPException(503, "Vale no pudo escribir el resumen en este momento.")
    if resumen is None:
        raise HTTPException(404, "No hay movimientos en ese mes para resumir")
    return resumen


@app.get("/resumen")
def ver_resumen(usuario: str = Query(), mes: Optional[str] = Query(default=None)):
    """Devuelve el resumen guardado del mes, si existe."""
    mes = mes or datetime.now(COLOMBIA).strftime("%Y-%m")
    doc = resumenes_de(usuario).document(mes).get()
    if not doc.exists:
        raise HTTPException(404, "Aún no hay resumen de ese mes")
    return doc.to_dict()


@app.post("/resumenes/generar")
def generar_todos(mes: Optional[str] = Query(default=None, description="Por defecto, el mes anterior")):
    """Para Cloud Scheduler (día 1 de cada mes): resume el mes anterior de cada persona."""
    if not mes:
        primero = datetime.now(COLOMBIA).replace(day=1)
        mes = (primero - timedelta(days=1)).strftime("%Y-%m")
    hechos, sin_datos, fallidos = [], 0, []
    # list_documents incluye a los usuarios que solo existen como carpeta de movimientos
    for ref in db().collection("usuarios").list_documents():
        try:
            if crear_resumen(ref.id, mes):
                hechos.append(ref.id)
            else:
                sin_datos += 1
        except Exception as e:
            log.error("Resumen falló para %s: %s", ref.id, e)
            fallidos.append(ref.id)
    log.info("Resúmenes %s: %d hechos, %d sin datos, %d fallidos", mes, len(hechos), sin_datos, len(fallidos))
    return {"mes": mes, "generados": len(hechos), "sin_movimientos": sin_datos, "fallidos": len(fallidos)}
