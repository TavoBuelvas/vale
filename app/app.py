"""App de Vale (Streamlit) — corre en Cloud Run y habla con la API privada.

Dos pestañas:
  🎙️ Registrar  -> hablas (o escribes), Vale entiende, tú confirmas o corriges, se guarda.
  📊 Mi mes     -> totales, regla 50/30/20, gastos por categoría y lista de movimientos.
"""
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "https://vale-api-128251707530.us-central1.run.app").rstrip("/")
COLOMBIA = timezone(timedelta(hours=-5))

CATEGORIAS = ["hogar", "alimentacion", "transporte", "salud", "educacion", "servicios",
              "entretenimiento", "compras", "deudas", "ahorro", "salario", "otros_ingresos", "otros"]
NATURALEZAS = ["necesidad", "gusto", "ahorro", "no_aplica"]
ETIQUETA = {"necesidad": "Necesidades", "gusto": "Gustos", "ahorro": "Ahorro"}
META = {"necesidad": 0.50, "gusto": 0.30, "ahorro": 0.20}


def pesos(v) -> str:
    return "$" + f"{int(v):,}".replace(",", ".")


# ---------- Carné para entrar a la API privada ----------

@st.cache_resource
def _caja_token():
    return {"token": None, "vence": 0}


def token() -> str:
    """En Cloud Run: carné de la cuenta sa-vale-app. En Cloud Shell: el carné de quien está conectado."""
    caja = _caja_token()
    if caja["token"] and time.time() < caja["vence"]:
        return caja["token"]
    try:
        import google.auth.transport.requests
        import google.oauth2.id_token
        tok = google.oauth2.id_token.fetch_id_token(google.auth.transport.requests.Request(), API_URL)
    except Exception:
        tok = subprocess.run(["gcloud", "auth", "print-identity-token"],
                             capture_output=True, text=True, check=True).stdout.strip()
    caja.update(token=tok, vence=time.time() + 45 * 60)  # los carnés duran 1 hora
    return tok


class _SinRespuesta:
    """Respuesta de mentiras cuando la red falla: la app sigue en pie y muestra un aviso."""
    status_code = 0
    def json(self):
        return {}


def api(metodo: str, ruta: str, **kwargs):
    try:
        headers = {"Authorization": f"Bearer {token()}"}
        return requests.request(metodo, f"{API_URL}{ruta}", headers=headers, timeout=45, **kwargs)
    except Exception:  # sin internet, tiempo agotado, etc.
        return _SinRespuesta()


@st.cache_data(ttl=300, show_spinner=False)
def cargar_resumen(usuario: str, mes: str):
    r = api("GET", "/resumen", params={"usuario": usuario, "mes": mes})
    return r.json() if r.status_code == 200 else None


@st.cache_data(ttl=120, show_spinner=False)
def cargar_mes(usuario: str, mes: str):
    """Pide el mes a la API y lo guarda 2 minutos, para no repetir la consulta en cada clic."""
    r = api("GET", "/movimientos", params={"usuario": usuario, "mes": mes})
    return r.json() if r.status_code == 200 else None


# ---------- Página ----------

st.set_page_config(page_title="Vale", page_icon="💜", layout="centered")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@500;600;700&display=swap');
.block-container {padding-top: 1.5rem; max-width: 780px;}
h1, h2, h3 {font-family: 'Poppins', sans-serif !important;}

/* Encabezado */
.vale-hero {background: linear-gradient(135deg, #6D28D9 0%, #9333EA 55%, #EC4899 100%);
  border-radius: 24px; padding: 28px 30px 24px; color: white; margin-bottom: 18px;
  box-shadow: 0 12px 30px rgba(109, 40, 217, .25);}
.vale-hero h1 {color: white !important; font-size: 2.6rem; margin: 0; padding: 0; line-height: 1.1;}
.vale-hero p {margin: 6px 0 16px; opacity: .92; font-size: 1.05rem;}
.vale-pasos {display: flex; gap: 8px; flex-wrap: wrap;}
.vale-pasos span {background: rgba(255,255,255,.18); border: 1px solid rgba(255,255,255,.3);
  border-radius: 999px; padding: 4px 12px; font-size: .85rem;}

/* Pestañas */
button[data-baseweb="tab"], button[role="tab"] {font-size: 1.05rem; padding: 10px 18px;}
button[data-baseweb="tab"] p, button[role="tab"] p {font-size: 1.05rem; font-weight: 600;}

/* Grabadora: tarjeta grande con botón redondo */
div[data-testid="stAudioInput"] > label p {font-family: 'Poppins', sans-serif; font-size: 1.15rem;
  font-weight: 600; color: #4C1D95;}
div[data-testid="stAudioInput"] > div {border: 2px solid #C4B5FD !important; border-radius: 22px !important;
  background: #FAF5FF !important; min-height: 96px; padding: 10px 18px !important; gap: 14px;}
button[data-testid="stAudioInputActionButton"] {width: 68px !important; height: 68px !important;
  min-width: 68px; border-radius: 50% !important; color: white !important;
  background: linear-gradient(135deg, #7C3AED, #DB2777) !important;
  box-shadow: 0 8px 20px rgba(124, 58, 237, .35); transition: transform .15s ease;
  animation: vale-pulso 2.4s ease-in-out infinite;}
button[data-testid="stAudioInputActionButton"]:hover {transform: scale(1.07);}
button[data-testid="stAudioInputActionButton"] svg {width: 32px !important; height: 32px !important;}
@keyframes vale-pulso {0%,100% {box-shadow: 0 0 0 0 rgba(124,58,237,.45);}
  60% {box-shadow: 0 0 0 14px rgba(124,58,237,0);}}
span[data-testid="stAudioInputWaveformTimeCode"] {font-size: 1rem; color: #6D28D9;}

/* Tarjetas de totales */
div[data-testid="stMetric"] {background: #FAF5FF; border: 1px solid #E9D5FF; border-radius: 18px;
  padding: 14px 18px;}
div[data-testid="stMetricValue"] {font-family: 'Poppins', sans-serif; font-size: 1.45rem; color: #3B0764;}

/* Regla 50/30/20 */
.regla {margin: 6px 0 18px;}
.regla-fila {display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px;}
.regla-nombre {font-weight: 600; font-size: 1.02rem;}
.regla-dato {color: #6B7280; font-size: .92rem;}
.regla-chip {border-radius: 999px; padding: 2px 10px; font-size: .78rem; font-weight: 600; margin-left: 8px;}
.chip-ok {background: #DCFCE7; color: #166534;} .chip-mal {background: #FEE2E2; color: #991B1B;}
.regla-pista {position: relative; height: 14px; background: #F3F4F6; border-radius: 999px;}
.regla-barra {height: 14px; border-radius: 999px;}
.regla-meta {position: absolute; top: -4px; width: 3px; height: 22px; background: #111827; border-radius: 2px;}
.regla-meta span {position: absolute; top: 22px; left: -14px; font-size: .72rem; color: #374151; white-space: nowrap;}
/* Resumen de Vale */
.vale-resumen {background: linear-gradient(135deg, #F5F3FF, #FDF2F8); border: 1px solid #E9D5FF;
  border-radius: 20px; padding: 20px 22px; margin: 4px 0 10px;}
.vale-resumen h4 {font-family: 'Poppins', sans-serif; color: #4C1D95; margin: 0 0 8px; font-size: 1.2rem;}
.vale-resumen p {margin: 0 0 12px; color: #1F1B2E; line-height: 1.5;}
.vale-resumen .punto {background: white; border-radius: 12px; padding: 8px 12px; margin-top: 8px; font-size: .95rem;}
.vale-resumen small {color: #6B7280;}
</style>""", unsafe_allow_html=True)

st.markdown("""<div class="vale-hero">
  <h1>💜 Vale</h1>
  <p>Tu asistente de finanzas personales. Cuéntale en qué gastaste o cuánto te entró.</p>
  <div class="vale-pasos"><span>🎙️ Habla</span><span>✅ Confirma</span><span>📊 Mira tu mes</span></div>
</div>""", unsafe_allow_html=True)

with st.sidebar:
    st.header("Tu cuenta")
    usuario = st.text_input("Tu correo", value=st.session_state.get("usuario", ""),
                            placeholder="nombre@correo.com").strip().lower()
    st.session_state["usuario"] = usuario
    hoy = datetime.now(COLOMBIA)
    # Últimos 6 meses contando mes a mes (restar 31 días se saltaba noviembre)
    meses = [f"{(hoy.year * 12 + hoy.month - 1 - i) // 12}-{(hoy.month - 1 - i) % 12 + 1:02d}" for i in range(6)]
    mes = st.selectbox("Mes", meses)

if not usuario or "@" not in usuario:
    st.info("👈 Escribe tu correo en el panel de la izquierda para empezar.")
    st.stop()

tab_registrar, tab_mes = st.tabs(["🎙️ Registrar", "📊 Mi mes"])


# ---------- Pestaña 1: Registrar ----------

def limpiar_entradas():
    """Cambia la 'ronda': la grabadora y la caja de texto se crean de nuevo, vacías."""
    st.session_state["ronda"] = st.session_state.get("ronda", 0) + 1
    st.session_state.pop("ultima_audio", None)
    st.session_state.pop("ultimo_texto", None)


def formulario(sugerido: dict, origen: str, clave: str):
    """Muestra lo que Vale entendió para que la persona lo confirme o lo corrija."""
    with st.form(f"confirmar_{clave}"):
        c1, c2 = st.columns(2)
        tipo = c1.radio("Tipo", ["gasto", "ingreso"], horizontal=True,
                        index=["gasto", "ingreso"].index(sugerido.get("tipo", "gasto")))
        valor = c2.number_input("Valor (COP)", min_value=0, step=1000, value=int(sugerido.get("valor", 0)))
        c3, c4 = st.columns(2)
        categoria = c3.selectbox("Categoría", CATEGORIAS,
                                 index=CATEGORIAS.index(sugerido.get("categoria", "otros")))
        naturaleza = c4.selectbox("Naturaleza", NATURALEZAS,
                                  index=NATURALEZAS.index(sugerido.get("naturaleza", "necesidad")))
        c5, c6 = st.columns(2)
        frecuencia = c5.radio("Frecuencia", ["ocasional", "fijo"], horizontal=True,
                              index=["ocasional", "fijo"].index(sugerido.get("frecuencia", "ocasional")))
        descripcion = c6.text_input("Descripción", value=sugerido.get("descripcion", ""))
        guardar = st.form_submit_button("✅ Confirmar y guardar", type="primary", width="stretch")
    if st.button("✖️ Descartar", key=f"descartar_{clave}"):
        st.session_state.pop("sugerido", None)
        limpiar_entradas()
        st.rerun()
    if guardar:
        if valor <= 0:
            st.error("El valor debe ser mayor que cero.")
            return
        r = api("POST", "/movimientos", json=dict(
            usuario=usuario, tipo=tipo, valor=int(valor), categoria=categoria, naturaleza=naturaleza,
            frecuencia=frecuencia, descripcion=descripcion, origen=origen))
        if r.status_code == 201:
            st.session_state.pop("sugerido", None)
            st.session_state["guardado"] = f"Guardado: {descripcion or categoria} por {pesos(valor)}"
            cargar_mes.clear()
            limpiar_entradas()
            st.rerun()
        else:
            st.error("No se pudo guardar. Revisa tu conexión e intenta de nuevo." if r.status_code == 0
                     else f"No se pudo guardar ({r.status_code}). Intenta de nuevo.")


def entender(texto=None, audio=None):
    with st.spinner("Vale está escuchando…" if audio else "Vale está leyendo…"):
        if audio:
            r = api("POST", "/interpretar", files={"audio": ("nota.wav", audio, "audio/wav")})
        else:
            r = api("POST", "/interpretar", data={"texto": texto})
    origen = "voz" if audio else "texto"
    if r.status_code == 200:
        st.session_state["sugerido"] = (r.json(), origen)
    else:  # Gemini no respondió: registro manual (plan B)
        st.session_state["sugerido"] = ({"entendido": True, "manual": True}, "manual")


with tab_registrar:
    if msg := st.session_state.pop("guardado", None):
        st.success(msg, icon="💜")
    if aviso := st.session_state.pop("aviso", None):
        st.info(f"🤔 {aviso}")

    ronda = st.session_state.get("ronda", 0)
    audio = st.audio_input("Toca el micrófono y cuéntale a Vale", key=f"audio_{ronda}")
    texto = st.text_input("…o escríbelo y presiona Enter", key=f"texto_{ronda}",
                          placeholder="Ej.: pagué el arriendo 800 mil")

    # Vale entiende sola apenas terminas de grabar o presionas Enter (sin botón extra).
    # Si hay las dos cosas, gana la más reciente.
    huella_audio = hash(audio.getvalue()) if audio else None
    if audio and huella_audio != st.session_state.get("ultima_audio"):
        st.session_state["ultima_audio"] = huella_audio
        entender(audio=audio.getvalue())
    elif texto and texto != st.session_state.get("ultimo_texto"):
        st.session_state["ultimo_texto"] = texto
        entender(texto=texto)

    if "sugerido" in st.session_state:
        sug, origen = st.session_state["sugerido"]
        if sug.get("manual"):
            st.warning("Vale no pudo entender en este momento. Registra el movimiento a mano.")
            formulario({}, "manual", "manual")
        elif not sug.get("entendido"):
            st.session_state["aviso"] = sug.get("pregunta") or "No entendí un gasto o ingreso. ¿Me lo repites con el valor?"
            st.session_state.pop("sugerido")
            limpiar_entradas()
            st.rerun()
        else:
            if origen == "voz":
                st.markdown(f"🗣️ *“{sug.get('transcripcion', '')}”*")
            if sug.get("confianza") != "alta" and sug.get("pregunta"):
                st.info(f"🤔 {sug['pregunta']}")
            st.markdown("**Esto entendió Vale. Revísalo y confirma:**")
            formulario(sug, origen, "ia")
    else:
        with st.expander("✍️ Registrar a mano"):
            formulario({}, "manual", "mano")


# ---------- Pestaña 2: Mi mes ----------

with tab_mes:
    datos = cargar_mes(usuario, mes)
    if datos is None:
        st.error("No se pudo cargar tu mes. Revisa tu conexión.")
        if st.button("🔄 Reintentar"):
            cargar_mes.clear()
            st.rerun()
        st.stop()
    t = datos["totales"]

    c1, c2, c3 = st.columns(3)
    c1.metric("Ingresos", pesos(t["ingresos"]))
    c2.metric("Gastos", pesos(t["gastos"]))
    c3.metric("Balance", pesos(t["balance"]) if t["balance"] >= 0 else "-" + pesos(-t["balance"]))

    if not datos["movimientos"]:
        st.info("Aún no tienes movimientos este mes. Ve a 🎙️ Registrar y cuéntale a Vale tu primer gasto.")
        st.stop()

    st.subheader("💬 Vale te cuenta tu mes")
    resumen = cargar_resumen(usuario, mes)
    if resumen:
        st.markdown(f"""<div class="vale-resumen">
          <h4>{resumen['titulo']}</h4>
          <p>{resumen['resumen']}</p>
          <div class="punto">🌟 <b>Lo que hiciste bien:</b> {resumen['logro']}</div>
          <div class="punto">⚠️ <b>Para cuidar:</b> {resumen['alerta']}</div>
          <div class="punto">💡 <b>Para el próximo mes:</b> {resumen['consejo']}</div>
        </div>""", unsafe_allow_html=True)
    else:
        st.caption("Vale lee tus números y te escribe cómo te fue, con un consejo. "
                   "El día 1 de cada mes lo hace sola con el mes anterior.")
    if st.button("✨ Pídele a Vale tu resumen" if not resumen else "🔄 Actualizar resumen"):
        with st.spinner("Vale está revisando tu mes…"):
            r = api("POST", "/resumen", params={"usuario": usuario, "mes": mes})
        if r.status_code == 200:
            cargar_resumen.clear()
            st.rerun()
        else:
            st.error("Vale no pudo escribir el resumen ahora. Intenta en un momento.")

    st.subheader("Regla 50/30/20")
    base = t["ingresos"] or t["gastos"]  # sin ingresos registrados, se compara contra lo gastado
    if not t["ingresos"]:
        st.caption("Aún no registras ingresos este mes: los porcentajes se calculan sobre tus gastos.")
    COLOR = {"necesidad": "#7C3AED", "gusto": "#EC4899", "ahorro": "#10B981"}
    html = '<div class="regla">'
    for nat in ("necesidad", "gusto", "ahorro"):
        real = datos["por_naturaleza"][nat]
        pct = real / base if base else 0
        meta = META[nat]
        if nat == "ahorro":
            ok = pct >= meta
            chip = "Meta cumplida" if ok else f"Faltan {pesos((meta - pct) * base)}"
        else:
            ok = pct <= meta
            chip = "Vas bien" if ok else f"Te pasaste {pct*100 - meta*100:.0f} pts"
        html += f"""<div style="margin-bottom:26px">
          <div class="regla-fila"><span class="regla-nombre">{ETIQUETA[nat]}
            <span class="regla-chip {'chip-ok' if ok else 'chip-mal'}">{chip}</span></span>
            <span class="regla-dato">{pesos(real)} · {pct:.0%}</span></div>
          <div class="regla-pista"><div class="regla-barra" style="width:{min(pct, 1)*100:.1f}%;background:{COLOR[nat]}"></div>
            <div class="regla-meta" style="left:{meta*100:.0f}%"><span>meta {meta:.0%}</span></div></div></div>"""
    st.markdown(html + "</div>", unsafe_allow_html=True)

    if datos["por_categoria"]:
        st.subheader("¿En qué se va la plata?")
        cat = pd.DataFrame({"Categoría": list(datos["por_categoria"]), "Valor": list(datos["por_categoria"].values())})
        st.bar_chart(cat, x="Categoría", y="Valor", horizontal=True, color="#7C3AED")

    st.subheader("Movimientos")
    df = pd.DataFrame(datos["movimientos"])
    df["fecha"] = pd.to_datetime(df["fecha"], utc=True, format="ISO8601").dt.tz_convert("America/Bogota")
    tabla = pd.DataFrame({
        "Fecha": df["fecha"].dt.strftime("%d/%m %H:%M"),
        "Descripción": df["descripcion"],
        "Tipo": df["tipo"],
        "Valor": df["valor"].map(pesos),
        "Categoría": df["categoria"],
        "Naturaleza": df["naturaleza"],
    })
    st.dataframe(tabla, hide_index=True, width="stretch")

    with st.expander("🗑️ Borrar un movimiento mal registrado"):
        opciones = {f"{f} · {d} · {v}": i for f, d, v, i in
                    zip(tabla["Fecha"], tabla["Descripción"], tabla["Valor"], df["id"])}
        elegido = st.selectbox("Movimiento", list(opciones))
        if st.button("Borrar"):
            if api("DELETE", f"/movimientos/{opciones[elegido]}", params={"usuario": usuario}).status_code == 204:
                cargar_mes.clear()
                st.rerun()
