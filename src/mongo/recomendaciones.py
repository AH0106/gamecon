"""Motor de recomendación TF-IDF y perfiles de asistentes en MongoDB."""
import math
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.conexion import conectar_mongo  # noqa: E402

_, db = conectar_mongo()

TOP_DEDUCIDOS = 5


def calcular_idf(tags):
    """idf(t) = ln(N / df_t) para ponderar rareza de cada tag."""
    n = db.stands.estimated_document_count()
    frec = {t["_id"]: t["frecuencia"] for t in db.tags.find({"_id": {"$in": tags}})}
    return [math.log(n / frec[t]) if frec.get(t) else 0.0 for t in tags]


def normalizar_id(asistente_id: str) -> str:
    limpio = asistente_id.strip()
    if limpio.isdigit():
        return f"ASIS_{int(limpio):04d}"
    if limpio.lower().startswith("asis_"):
        num_part = limpio[5:]
        if num_part.isdigit():
            return f"ASIS_{int(num_part):04d}"
    return limpio.upper()


def obtener_perfil_asistente(asistente_id: str):
    id_busqueda = normalizar_id(asistente_id)
    asistente = db.asistentes.find_one({"_id": id_busqueda})
    if not asistente:
        asistente = db.asistentes.find_one({"_id": asistente_id.strip()})

    if not asistente:
        return None, []

    declarados = asistente.get("intereses_declarados", []) or []
    ded = asistente.get("intereses_deducidos") or {}
    idf_ded = dict(zip(ded, calcular_idf(list(ded))))
    deducidos = sorted(ded, key=lambda t: -ded[t] * idf_ded[t])[:TOP_DEDUCIDOS]
    gustos_totales = sorted(set(declarados + deducidos))
    return asistente, gustos_totales


def recomendar_por_tags(tags: list, dominio: str = None, top_n: int = 10):
    """Recomienda stands usando ranking TF-IDF sobre cualquier lista de tags."""
    if not tags:
        return []

    gustos = sorted(set(tags))
    pesos = calcular_idf(gustos)
    comunes = {"$setIntersection": ["$tags", gustos]}

    match_cond = {"tags": {"$in": gustos}}
    if dominio and dominio not in ("Todos", "todos"):
        dom_map = {"Juegos": "juego", "Anime": "anime", "Comics/Manga": "manga_comic"}
        match_cond["dominio"] = dom_map.get(dominio, dominio.lower())

    pipeline = [
        {"$match": match_cond},
        {"$project": {
            "nombre": 1,
            "dominio": 1,
            "ubicacion": 1,
            "tags": 1,
            "tags_coincidentes": comunes,
            "coincidencias": {"$size": comunes},
            "puntaje": {"$divide": [
                {"$sum": {"$map": {
                    "input": comunes,
                    "as": "t",
                    "in": {"$arrayElemAt": [pesos, {"$indexOfArray": [gustos, "$$t"]}]}
                }}},
                {"$sqrt": {"$size": "$tags"}}
            ]}
        }},
        {"$sort": {"puntaje": -1, "coincidencias": -1, "nombre": 1}},
        {"$limit": top_n}
    ]
    return list(db.stands.aggregate(pipeline))


def recomendar_stands(asistente_id: str, top_n: int = 5):
    asistente, gustos_usuario = obtener_perfil_asistente(asistente_id)
    if not asistente:
        return None
    if not gustos_usuario:
        return []
    return recomendar_por_tags(gustos_usuario, top_n=top_n)


def modo_interactivo():
    print("Recomendador de Stands - GameCon (escribe 'salir' o 'q' para terminar)")
    while True:
        try:
            entrada = input("\nID del asistente: ").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if not entrada or entrada.lower() in ("salir", "exit", "q"):
            break

        asistente, gustos = obtener_perfil_asistente(entrada)
        if not asistente:
            print(f"Error: Asistente '{entrada}' no encontrado.")
            continue

        print(f"\nAsistente: {asistente.get('nombre', 'Sin nombre')} ({asistente['_id']})")
        print(f"Tags a coincidir: {', '.join(gustos) if gustos else 'Sin tags'}")
        if not gustos:
            continue

        top_str = input("Cantidad de recomendaciones [5]: ").strip()
        top_n = int(top_str) if top_str.isdigit() and int(top_str) > 0 else 5
        for i, stand in enumerate(recomendar_stands(asistente["_id"], top_n=top_n) or [], 1):
            print(f"  {i}. {stand['nombre']} [{stand.get('dominio')}] - IDF {stand.get('puntaje', 0):.2f}")


if __name__ == "__main__":
    modo_interactivo()
