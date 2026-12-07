"""Corazón de Vale: convierte una frase (audio o texto) en un movimiento financiero estructurado.

Usa Gemini en Vertex AI con un esquema JSON obligatorio, así la respuesta siempre trae
los mismos campos y valores permitidos.
"""
import os
import time
from typing import Literal, Optional

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

PROJECT_ID = os.environ.get("PROJECT_ID", "proyecto-uao-513102")
LOCATION = os.environ.get("GEMINI_LOCATION", "global")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")

Categoria = Literal[
    "hogar", "alimentacion", "transporte", "salud", "educacion", "servicios",
    "entretenimiento", "compras", "deudas", "ahorro", "salario", "otros_ingresos", "otros",
]


class Movimiento(BaseModel):
    entendido: bool = Field(description="false si la frase no describe un gasto o ingreso, o falta el valor")
    tipo: Literal["gasto", "ingreso"]
    valor: int = Field(description="Valor en pesos colombianos, número entero sin puntos")
    categoria: Categoria
    naturaleza: Literal["necesidad", "gusto", "ahorro", "no_aplica"]
    frecuencia: Literal["fijo", "ocasional"]
    descripcion: str = Field(description="Descripción corta, máximo 6 palabras")
    transcripcion: str = Field(description="Lo que dijo la persona, palabra por palabra")
    confianza: Literal["alta", "media", "baja"]
    pregunta: Optional[str] = Field(default=None, description="Si confianza es baja, qué preguntarle a la persona")


INSTRUCCIONES = """Eres Vale, una asistente de finanzas personales para personas en Colombia.
Recibes una frase hablada o escrita y la conviertes en UN movimiento financiero.

Reglas del valor (pesos colombianos):
- "mil" = 1.000; "200 mil" = 200000; "una luca" = 1000; "20 lucas" = 20000.
- "un palo" o "un millón" = 1000000; "un millón 200" o "un palo 200" = 1200000.
- Devuelve el valor como número entero, sin puntos ni signos.

Tipo: "ingreso" si la persona recibe dinero (sueldo, quincena, pago, venta, regalo en dinero); si no, "gasto".

Naturaleza (regla 50/30/20):
- "necesidad": lo indispensable para vivir o trabajar: arriendo, servicios, mercado, transporte al trabajo, salud, educación, cuotas de deudas, y el almuerzo diario sencillo (corrientazo, menú del día, almuerzo del trabajo).
- "gusto": lo que mejora la vida pero se puede evitar: salidas, restaurantes, cine, ropa no esencial, domicilios por antojo, suscripciones de entretenimiento.
- "ahorro": dinero que la persona guarda o invierte.
- "no_aplica": para todos los ingresos.

Frecuencia: "fijo" si se repite cada mes con un valor parecido (arriendo, servicios, plan de celular, cuota, salario); si no, "ocasional".

Confianza:
- "alta" si el valor y la categoría son claros.
- "media" si la categoría es discutible.
- "baja" si el valor es ambiguo o no se entiende; en ese caso escribe en "pregunta" lo que le preguntarías.

Si la frase no habla de dinero, responde entendido=false, valor=0, tipo="gasto", categoria="otros", naturaleza="no_aplica", frecuencia="ocasional", confianza="baja".
"""

_cliente = None


def _client():
    global _cliente
    if _cliente is None:
        _cliente = genai.Client(vertexai=True, project=PROJECT_ID, location=LOCATION)
    return _cliente


def interpretar(texto: Optional[str] = None, audio: Optional[bytes] = None,
                mime_type: str = "audio/wav") -> Movimiento:
    """Interpreta un texto o un audio y devuelve un Movimiento validado."""
    if not texto and not audio:
        raise ValueError("Envía un texto o un audio")
    partes = []
    if audio:
        partes.append(types.Part.from_bytes(data=audio, mime_type=mime_type))
        partes.append("Interpreta el movimiento financiero de este audio.")
    else:
        partes.append(f"Frase: {texto}")

    config = types.GenerateContentConfig(
        system_instruction=INSTRUCCIONES,
        response_mime_type="application/json",
        response_schema=Movimiento,
        temperature=0,
    )
    # Si Gemini está congestionado (429) o caído un momento (503), reintenta: 1 s, 2 s, 4 s.
    for intento in range(4):
        try:
            respuesta = _client().models.generate_content(model=MODEL, contents=partes, config=config)
            break
        except errors.APIError as e:
            if e.code not in (429, 500, 503) or intento == 3:
                raise
            time.sleep(2 ** intento)
    mov = respuesta.parsed
    if mov is None:  # respaldo: validar el JSON a mano
        mov = Movimiento.model_validate_json(respuesta.text)
    if mov.entendido and mov.valor <= 0:
        mov.entendido, mov.confianza = False, "baja"
    return mov


# ---------- Resumen mensual ----------

class Resumen(BaseModel):
    titulo: str = Field(description="Frase corta y cálida que resume el mes, máximo 8 palabras")
    resumen: str = Field(description="2 o 3 frases sobre cómo le fue en el mes, con cifras redondeadas")
    logro: str = Field(description="Una cosa que hizo bien este mes")
    alerta: str = Field(description="El punto más importante a cuidar, con la categoría o naturaleza concreta")
    consejo: str = Field(description="Un consejo práctico y concreto para el próximo mes")


INSTRUCCIONES_RESUMEN = """Eres Vale, una asistente de finanzas personales para personas en Colombia.
Recibes los números de un mes de una persona y le escribes un resumen corto, cálido y honesto,
en español de Colombia, tuteando, como una amiga que sabe de finanzas. Sin regaños ni tecnicismos.

Usa la regla 50/30/20: 50 % de los ingresos para necesidades, 30 % para gustos, 20 % para ahorro.
- Si no hay ingresos registrados, no calcules porcentajes sobre ingresos: anímala a registrarlos.
- Redondea las cifras (por ejemplo "unos 950 mil", "1,2 millones").
- Nombra categorías concretas (por ejemplo "entretenimiento", "domicilios").
- Si el mes va bien, celébralo; si no, di la verdad con tacto y da un paso concreto.
"""


def resumir(datos_mes: dict) -> Resumen:
    """Convierte los totales de un mes en un resumen escrito por Vale."""
    datos = {k: datos_mes[k] for k in ("mes", "totales", "por_naturaleza", "por_categoria")}
    datos["cantidad_movimientos"] = len(datos_mes.get("movimientos", []))
    config = types.GenerateContentConfig(
        system_instruction=INSTRUCCIONES_RESUMEN,
        response_mime_type="application/json",
        response_schema=Resumen,
        temperature=0.4,  # un poco de variedad en la redacción, sin inventar cifras
    )
    import json
    partes = [f"Datos del mes (valores en pesos colombianos):\n{json.dumps(datos, ensure_ascii=False)}"]
    for intento in range(4):
        try:
            respuesta = _client().models.generate_content(model=MODEL, contents=partes, config=config)
            break
        except errors.APIError as e:
            if e.code not in (429, 500, 503) or intento == 3:
                raise
            time.sleep(2 ** intento)
    return respuesta.parsed or Resumen.model_validate_json(respuesta.text)
