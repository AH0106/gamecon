import os
import sys
from pathlib import Path
import streamlit as st
from pymongo import MongoClient
from dotenv import load_dotenv

# Cargar variables de entorno
RAIZ = Path(__file__).resolve().parent
load_dotenv(RAIZ / ".env")

DEFAULT_URI = "mongodb+srv://cristobalcastro1_db_user:1234@cluster0.towey3r.mongodb.net/GameCon?retryWrites=true&w=majority"
MONGO_URI = os.getenv("MONGO_URI") or DEFAULT_URI
MONGO_DB = os.getenv("MONGO_DB", "bdgamecon")

sys.path.append(str(RAIZ / "src"))
from recomendaciones import obtener_perfil_asistente
from spark_client import SparkNoDisponibleError, buscar_en_spark, obtener_estado_spark

# Configuración de Streamlit
st.set_page_config(page_title="GAMECON · Buscador de Stands", page_icon="🎮", layout="wide")


@st.cache_resource
def get_db():
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=4000)
    return client, client[MONGO_DB]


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

    # Si paso de 0 workers a >0 (o viceversa), refrescar la pagina para actualizar el buscador
    if prev_vivos is not None and (prev_vivos == 0) != (vivos == 0):
        st.rerun(scope="app")


def mostrar_error_spark(err):
    st.error(
        f"{err}\n\nStreamlit sigue en línea, pero el buscador requiere al menos 1 worker de Spark activo.",
        title="Buscador distribuido no disponible",
    )
    if st.button("🔄 Reintentar búsqueda"):
        st.rerun()


# Barra lateral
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

    total_stands = db.stands.count_documents({})
    st.metric("Total Stands en BD", f"{total_stands:,}")

    st.divider()
    panel_estado_spark()

    tags_disponibles = sorted(t for t in db.stands.distinct("tags") if t)

    st.divider()
    modo = st.radio("Modo de búsqueda:", ["🔍 Buscar por Tags", "👤 Recomendador por Asistente"])


# Vista 1: Busqueda directa por tags (Spark Coseno TF-IDF)
if modo == "🔍 Buscar por Tags":
    st.title("🔍 Buscador de Stands por Tags (Spark)")
    st.caption("Calcula similitud de coseno TF-IDF distribuida en los workers de Apache Spark.")

    default_tags = [t for t in ["action", "role-playing"] if t in tags_disponibles]
    tags_seleccionados = st.multiselect(
        "Elige uno o más tags:",
        options=tags_disponibles,
        default=default_tags,
    )

    col_filtro, col_limite = st.columns([2, 1])
    with col_filtro:
        dominio_filtro = st.selectbox("Filtrar por dominio:", ["Todos", "Juegos", "Anime", "Comics/Manga"])
    with col_limite:
        top_k = st.slider("Resultados máximos:", min_value=5, max_value=30, value=10)

    if not tags_seleccionados:
        st.info("👆 Selecciona al menos un tag arriba para buscar stands.")
    else:
        try:
            resultados, meta = buscar_en_spark(
                tags_seleccionados,
                dominio=dominio_filtro,
                top_n=top_k,
            )
            st.caption(
                f"⚡ Spark Coseno TF-IDF · Tiempo: `{meta.get('elapsed_ms', 0)} ms` · "
                f"Particiones: `{meta.get('particiones', 0)}` · "
                f"Workers activos: `{meta.get('alive_workers', 0)}`"
            )
            st.subheader(f"Resultados encontrados ({len(resultados)})")

            if not resultados:
                st.warning("No hay stands que coincidan con esos tags y filtro.")
            else:
                for i, st_doc in enumerate(resultados, 1):
                    dominio = st_doc.get("dominio", "General")
                    icono = "🎮" if dominio == "juego" else ("⛩️" if dominio == "anime" else "📚")
                    coincidencias = st_doc.get("coincidencias", 0)
                    matched = st_doc.get("tags_coincidentes", [])
                    todos_tags = st_doc.get("tags", [])
                    score = st_doc.get("puntaje", 0)

                    with st.container():
                        st.markdown(f"### {i}. {icono} {st_doc['nombre']}")
                        st.write(
                            f"📍 **{st_doc.get('ubicacion', 'Sin ubicación')}** · *Dominio:* {dominio.upper()} · "
                            f"**Similitud Coseno:** `{score:.3f}` · **Coincidencias:** `{coincidencias}`"
                        )

                        tags_html = " ".join(
                            f"**:green[`{t}`]**" if t in matched else f"`{t}`"
                            for t in todos_tags
                        )
                        st.write("Tags del stand: " + tags_html)
                        st.divider()
        except SparkNoDisponibleError as err:
            mostrar_error_spark(err)


# Vista 2: Recomendador por asistente (Perfil Mongo + Coseno en Spark)
else:
    st.title("👤 Recomendador de Asistentes")

    asistentes_cursor = db.asistentes.find({}, {"_id": 1, "nombre": 1}).sort("nombre", 1)
    opciones_asistentes = {f"{a['nombre']} ({a['_id']})": a["_id"] for a in asistentes_cursor}

    sel_asistente = st.selectbox("Selecciona un Asistente:", list(opciones_asistentes.keys()))
    asistente_id = opciones_asistentes[sel_asistente]

    asistente = db.asistentes.find_one({"_id": asistente_id})
    if asistente:
        c1, c2 = st.columns(2)
        with c1:
            st.write("**Intereses Declarados:**")
            st.write(" ".join(f"`{t}`" for t in asistente.get("intereses_declarados", [])))
        with c2:
            st.write("**Intereses Deducidos:**")
            ded = asistente.get("intereses_deducidos", {})
            top_ded = sorted(ded.items(), key=lambda x: -x[1])[:8]
            st.write(" ".join(f"`{t} (+{p})`" for t, p in top_ded) if ded else "*Sin interacciones*")

        st.divider()
        _, gustos = obtener_perfil_asistente(asistente_id)
        st.write("**Tags usados para recomendar:** " + " ".join(f"`{t}`" for t in gustos))

        try:
            recs, meta = buscar_en_spark(gustos, top_n=5)
            st.caption(
                f"⚡ Spark Coseno TF-IDF · Tiempo: `{meta.get('elapsed_ms', 0)} ms` · "
                f"Particiones: `{meta.get('particiones', 0)}` · "
                f"Workers activos: `{meta.get('alive_workers', 0)}`"
            )
            st.subheader("Top 5 Stands Recomendados:")
            for j, r in enumerate(recs, 1):
                dom = r.get("dominio", "General")
                ico = "🎮" if dom == "juego" else ("⛩️" if dom == "anime" else "📚")
                st.write(
                    f"**{j}. {ico} {r['nombre']}** ({r.get('ubicacion')}) — "
                    f"Coseno: `{r['puntaje']:.3f}` · Coincidencias: `{r['coincidencias']}` "
                    f"({', '.join(r['tags_coincidentes'])})"
                )
        except SparkNoDisponibleError as err:
            mostrar_error_spark(err)
