"""Vistas de la aplicación Streamlit para GameCon."""
import re
import streamlit as st

from limpieza.procesar_tags import normalizar
from mongo.recomendaciones import obtener_perfil_asistente
from spark.spark_client import SparkNoDisponibleError, buscar_en_spark, recargar_spark

DOMINIO_LABELS = {
    "Todos": None,
    "Juegos": "juego",
    "Anime": "anime",
    "Comics/Manga": "manga_comic",
}

DOMINIO_ICONOS = {
    "juego": "🎮",
    "anime": "⛩️",
    "manga_comic": "📚",
}


def mostrar_error_spark(err):
    st.error(
        f"{err}\n\nStreamlit sigue en línea, pero el buscador requiere al menos 1 worker de Spark activo.",
        title="Buscador distribuido no disponible",
    )
    if st.button("🔄 Reintentar búsqueda"):
        st.rerun()


def _siguiente_id(coleccion, prefijo: str) -> str:
    """Genera el siguiente identificador correlativo tipo ASIS_0101 o PRES_0021."""
    max_num = 0
    for doc in coleccion.find({"_id": {"$regex": f"^{prefijo}[0-9]+$"}}, {"_id": 1}):
        m = re.search(r"(\d+)$", str(doc["_id"]))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{prefijo}{max_num + 1:04d}"


def vista_buscar_tags(tags_disponibles, simular_carga: bool):
    st.title("🔍 Buscador de Stands por Tags (Spark)")
    st.caption("Calcula similitud de coseno TF-IDF distribuida en los workers de Apache Spark.")

    tags_seleccionados = st.multiselect(
        "Elige uno o más tags:",
        options=tags_disponibles,
        default=[],
        placeholder="Selecciona tags para iniciar la búsqueda...",
    )

    col_filtro, col_limite = st.columns([2, 1])
    with col_filtro:
        dominio_filtro = st.selectbox("Filtrar por dominio:", list(DOMINIO_LABELS.keys()))
    with col_limite:
        top_k = st.slider("Resultados máximos:", min_value=5, max_value=30, value=10)

    if not tags_seleccionados:
        st.info("Selecciona al menos un tag arriba para consultar el catálogo en Spark.")
        return

    try:
        with st.spinner("Calculando similitud de coseno en Apache Spark..."):
            resultados, meta = buscar_en_spark(
                tags_seleccionados,
                dominio=dominio_filtro,
                top_n=top_k,
                delay_ms=2500 if simular_carga else 0,
            )
        nodos_usados = meta.get("workers_particiones") or []
        detalle_nodos = f" · Contenedores usados: `{len(nodos_usados)}`" if nodos_usados else ""
        st.caption(
            f"⚡ Spark Coseno TF-IDF · Tiempo: `{meta.get('elapsed_ms', 0)} ms` · "
            f"Particiones: `{meta.get('particiones', 0)}` · "
            f"Workers activos: `{meta.get('alive_workers', 0)}`{detalle_nodos}"
        )
        st.subheader(f"Resultados encontrados ({len(resultados)})")

        if not resultados:
            st.warning("No hay stands que coincidan con esos tags y filtro.")
            return

        for i, st_doc in enumerate(resultados, 1):
            dominio = st_doc.get("dominio", "juego")
            icono = DOMINIO_ICONOS.get(dominio, "🎪")
            coincidencias = st_doc.get("coincidencias", 0)
            matched = st_doc.get("tags_coincidentes", [])
            todos_tags = st_doc.get("tags", [])
            score = st_doc.get("puntaje", 0)

            with st.container(border=True):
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
    except SparkNoDisponibleError as err:
        mostrar_error_spark(err)


def vista_recomendador_asistente(db, simular_carga: bool):
    st.title("👤 Recomendador de Asistentes")

    col_sel, col_btn = st.columns([4, 1], vertical_alignment="bottom")
    with col_sel:
        asistentes_cursor = db.asistentes.find({}, {"_id": 1, "nombre": 1}).sort("nombre", 1)
        opciones = {f"{a.get('nombre', 'Sin nombre')} ({a['_id']})": a["_id"] for a in asistentes_cursor}
        if not opciones:
            st.warning("No hay asistentes registrados en la base de datos.")
            return
        sel_asistente = st.selectbox("Selecciona un Asistente:", list(opciones.keys()))
    with col_btn:
        if st.button("🔄 Actualizar", width="stretch"):
            st.rerun()

    asistente_id = opciones[sel_asistente]
    asistente = db.asistentes.find_one({"_id": asistente_id})
    if not asistente:
        return

    c1, c2 = st.columns(2)
    with c1:
        st.write("**Intereses Declarados:**")
        declarados = asistente.get("intereses_declarados", [])
        st.write(" ".join(f"`{t}`" for t in declarados) if declarados else "*Ninguno*")
    with c2:
        st.write("**Intereses Deducidos:**")
        ded = asistente.get("intereses_deducidos", {})
        top_ded = sorted(ded.items(), key=lambda x: -x[1])[:8]
        st.write(" ".join(f"`{t} (+{p})`" for t, p in top_ded) if ded else "*Sin interacciones*")

    st.divider()
    _, gustos = obtener_perfil_asistente(asistente_id)
    st.write("**Tags usados para recomendar:** " + (" ".join(f"`{t}`" for t in gustos) if gustos else "*Sin tags*"))

    if not gustos:
        st.info("Este asistente no tiene intereses declarados ni deducidos todavía.")
        return

    try:
        with st.spinner("Calculando recomendaciones en Apache Spark..."):
            recs, meta = buscar_en_spark(
                gustos,
                top_n=5,
                delay_ms=2500 if simular_carga else 0,
            )
        nodos_usados = meta.get("workers_particiones") or []
        detalle_nodos = f" · Contenedores usados: `{len(nodos_usados)}`" if nodos_usados else ""
        st.caption(
            f"⚡ Spark Coseno TF-IDF · Tiempo: `{meta.get('elapsed_ms', 0)} ms` · "
            f"Particiones: `{meta.get('particiones', 0)}` · "
            f"Workers activos: `{meta.get('alive_workers', 0)}`{detalle_nodos}"
        )
        st.subheader("Top 5 Stands Recomendados:")
        for j, r in enumerate(recs, 1):
            dom = r.get("dominio", "juego")
            ico = DOMINIO_ICONOS.get(dom, "🎪")
            st.write(
                f"**{j}. {ico} {r['nombre']}** ({r.get('ubicacion')}) — "
                f"Coseno: `{r['puntaje']:.3f}` · Coincidencias: `{r['coincidencias']}` "
                f"({', '.join(r['tags_coincidentes'])})"
            )
    except SparkNoDisponibleError as err:
        mostrar_error_spark(err)


def vista_presentaciones(db, tags_disponibles):
    st.title("🎤 Presentaciones y Charlas")
    st.caption("Agenda de charlas registradas en MongoDB (`presentaciones`).")

    if st.toggle("➕ Registrar nueva presentación", value=False):
        with st.form("form_nueva_presentacion", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                pres_id = st.text_input("ID:", value=_siguiente_id(db.presentaciones, "PRES_"))
                titulo = st.text_input("Título de la charla:")
                dominio = st.selectbox("Dominio:", ["juego", "anime", "manga_comic"])
            with c2:
                lugar = st.text_input("Lugar / Escenario:", value="Zona 1 - Escenario Principal")
                fecha = st.text_input("Fecha (DD-MM-AAAA):", value="07-11-2026")
                h_col1, h_col2 = st.columns(2)
                hora_inicio = h_col1.text_input("Inicio:", value="15:00")
                hora_termino = h_col2.text_input("Término:", value="16:00")
            tags_pres = st.multiselect("Tags asociados:", options=tags_disponibles, default=[])

            if st.form_submit_button("Guardar presentación", type="primary"):
                pid = pres_id.strip().upper()
                if not pid or not titulo.strip():
                    st.error("Debes ingresar un ID y un título.")
                elif db.presentaciones.find_one({"_id": pid}):
                    st.error(f"Ya existe una presentación con ID `{pid}`.")
                else:
                    db.presentaciones.insert_one({
                        "_id": pid,
                        "titulo": titulo.strip(),
                        "dominio": dominio,
                        "fecha": fecha.strip(),
                        "hora_inicio": hora_inicio.strip(),
                        "hora_termino": hora_termino.strip(),
                        "tags": tags_pres,
                        "lugar": lugar.strip(),
                    })
                    st.success(f"Presentación `{titulo.strip()}` ({pid}) agregada.")
                    st.rerun()

    fechas = sorted(f for f in db.presentaciones.distinct("fecha") if f)
    f_col1, f_col2 = st.columns(2)
    with f_col1:
        filtro_dom = st.selectbox("Dominio:", list(DOMINIO_LABELS.keys()), key="pres_dom")
    with f_col2:
        filtro_fecha = st.selectbox("Fecha:", ["Todas"] + fechas, key="pres_fecha")

    query = {}
    if DOMINIO_LABELS[filtro_dom]:
        query["dominio"] = DOMINIO_LABELS[filtro_dom]
    if filtro_fecha != "Todas":
        query["fecha"] = filtro_fecha

    charlas = list(db.presentaciones.find(query).sort([("fecha", 1), ("hora_inicio", 1)]))
    st.subheader(f"Agenda ({len(charlas)} charlas)")

    if not charlas:
        st.info("No hay presentaciones que coincidan con los filtros seleccionados.")
        return

    for ch in charlas:
        dom = ch.get("dominio", "juego")
        ico = DOMINIO_ICONOS.get(dom, "🎤")
        with st.container(border=True):
            st.markdown(f"### {ico} {ch.get('titulo', 'Sin título')} (`{ch.get('_id')}`)")
            st.write(
                f"📅 **{ch.get('fecha', '')}** · 🕒 `{ch.get('hora_inicio', '')} - {ch.get('hora_termino', '')}` · "
                f"📍 **{ch.get('lugar', 'Sin lugar')}** · *Dominio:* {dom.upper()}"
            )
            tags = ch.get("tags", [])
            if tags:
                st.write("Tags: " + " ".join(f"`{t}`" for t in tags))


def vista_registro_datos(db, tags_disponibles):
    st.title("➕ Ingresar Asistentes y Stands")
    st.caption("Registra nuevos documentos directo en `bdgamecon` y sincroniza el índice de Spark.")

    col_asis, col_stand = st.columns(2)

    with col_asis:
        st.subheader("Nuevo Asistente")
        with st.form("form_nuevo_asistente", clear_on_submit=True):
            asis_id = st.text_input("ID del asistente:", value=_siguiente_id(db.asistentes, "ASIS_"))
            nombre = st.text_input("Nombre completo:", placeholder="Ej. Carla Fuentes")
            intereses = st.multiselect(
                "Intereses declarados:",
                options=tags_disponibles,
                default=[],
                placeholder="Elige sus tags favoritos...",
            )

            if st.form_submit_button("Registrar asistente", type="primary", width="stretch"):
                aid = asis_id.strip().upper()
                if not aid or not nombre.strip():
                    st.error("Completa el ID y el nombre del asistente.")
                elif db.asistentes.find_one({"_id": aid}):
                    st.error(f"Ya existe un asistente con ID `{aid}`.")
                else:
                    db.asistentes.insert_one({
                        "_id": aid,
                        "nombre": nombre.strip(),
                        "intereses_declarados": intereses,
                        "intereses_deducidos": {},
                    })
                    st.success(f"Asistente **{nombre.strip()}** (`{aid}`) guardado en MongoDB.")

    with col_stand:
        st.subheader("Nuevo Stand")
        with st.form("form_nuevo_stand", clear_on_submit=True):
            nombre_stand = st.text_input("Nombre del stand / estudio:", placeholder="Ej. Studio Indie Sur")
            dominio_stand = st.selectbox("Dominio:", ["juego", "anime", "manga_comic"])
            ubicacion_stand = st.text_input("Ubicación:", placeholder="Ej. Zona Juegos - Stand 900")
            tags_sel = st.multiselect(
                "Tags existentes:",
                options=tags_disponibles,
                default=[],
                placeholder="Selecciona uno o más tags...",
            )
            tags_extra = st.text_input(
                "Tags nuevos (opcional, separados por coma):",
                placeholder="Ej. pixel_art, indie",
            )

            if st.form_submit_button("Registrar stand y actualizar Spark", type="primary", width="stretch"):
                extra_norm = [normalizar(t) for t in tags_extra.split(",") if t.strip()]
                tags_final = sorted(set(tags_sel + extra_norm))

                if not nombre_stand.strip() or not tags_final:
                    st.error("Ingresa el nombre del stand y al menos un tag.")
                else:
                    ubicacion_final = ubicacion_stand.strip() or f"Zona {dominio_stand.capitalize()} - Nuevo"
                    db.stands.insert_one({
                        "nombre": nombre_stand.strip(),
                        "dominio": dominio_stand,
                        "ubicacion": ubicacion_final,
                        "tags": tags_final,
                    })
                    for tag in tags_final:
                        db.tags.update_one(
                            {"_id": tag},
                            {
                                "$inc": {"frecuencia": 1},
                                "$addToSet": {"dominios": dominio_stand},
                                "$setOnInsert": {"nivel": "especifico"},
                            },
                            upsert=True,
                        )
                    st.success(f"Stand **{nombre_stand.strip()}** guardado en MongoDB.")
                    try:
                        info = recargar_spark()
                        st.info(f"Spark Driver actualizado: `{info.get('total_stands', 0)}` stands indexados.")
                    except SparkNoDisponibleError as err:
                        st.warning(f"Guardado en MongoDB, pero Spark no recargó aún: {err}")
