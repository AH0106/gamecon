import sys
from pathlib import Path
import streamlit as st

RAIZ = Path(__file__).resolve().parent
SRC_DIR = RAIZ / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.conexion import MONGO_DB, conectar_mongo  # noqa: E402
from spark.spark_client import obtener_estado_spark  # noqa: E402
from streamlit_app.vistas import (  # noqa: E402
    vista_buscar_tags,
    vista_presentaciones,
    vista_recomendador_asistente,
    vista_registro_datos,
)

st.set_page_config(page_title="GAMECON · Buscador de Stands", page_icon="🎮", layout="wide")


@st.cache_resource
def get_db():
    return conectar_mongo(timeout_ms=4000)


try:
    client, db = get_db()
    client.admin.command("ping")
    mongo_ok = True
except Exception as e:
    mongo_ok = False
    error_msg = str(e)


@st.fragment(run_every=3)
def panel_estado_spark():
    """Actualiza el estado del clúster Spark cada 3 segundos sin recargar la página."""
    estado = obtener_estado_spark()
    st.caption("**Motor de Búsqueda (Apache Spark)**")
    if not estado["online"]:
        st.error("Spark Master fuera de línea", title="Spark Offline")
        return

    vivos = estado["alive_workers"]
    prev_vivos = st.session_state.get("spark_prev_alive")
    st.session_state["spark_prev_alive"] = vivos

    total = max(estado["total_workers"], 3)
    if vivos > 0:
        st.success(f"Master: `{estado['master_status']}` · Workers: `{vivos}/{total}`")
    else:
        st.error(f"Master activo · Workers: `0/{total}`", title="Sin workers disponibles")

    for i, w in enumerate(estado["workers"], 1):
        icono = "🟢" if w["state"] == "ALIVE" else "🔴"
        st.caption(f"{icono} Worker {i} (`{w['host']}`): **{w['state']}**")

    if prev_vivos is not None and (prev_vivos == 0) != (vivos == 0):
        st.rerun(scope="app")


with st.sidebar:
    st.title("🎮 GAMECON 2026")
    st.caption("Buscador Distribuido en Spark + MongoDB")

    if mongo_ok:
        st.success(f"🟢 MongoDB: `{MONGO_DB}`")
        nodos = list(client.nodes)
        if nodos:
            st.caption(f"**Host Activo:** `{nodos[0][0]}`")
    else:
        st.error("🔴 Error de conexión a MongoDB")
        st.code(error_msg)
        st.stop()

    c_st, c_as = st.columns(2)
    c_st.metric("Stands", f"{db.stands.count_documents({}):,}")
    c_as.metric("Asistentes", f"{db.asistentes.count_documents({}):,}")

    st.divider()
    panel_estado_spark()

    st.divider()
    simular_carga = st.toggle(
        "Simular carga (~5s en workers)",
        value=False,
        help="Mantiene ocupadas las particiones para poder botar workers en medio de una búsqueda.",
    )

    tags_disponibles = sorted(t for t in db.stands.distinct("tags") if t)

    st.divider()
    vista = st.radio(
        "Navegación:",
        [
            "🔍 Buscar por Tags",
            "👤 Recomendador por Asistente",
            "🎤 Presentaciones",
            "➕ Asistentes y Stands",
        ],
    )


if vista == "🔍 Buscar por Tags":
    vista_buscar_tags(tags_disponibles, simular_carga)
elif vista == "👤 Recomendador por Asistente":
    vista_recomendador_asistente(db, simular_carga)
elif vista == "🎤 Presentaciones":
    vista_presentaciones(db, tags_disponibles)
else:
    vista_registro_datos(db, tags_disponibles)
