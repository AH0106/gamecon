"""Simula visitas, favoritos y asistencias a charlas en MongoDB."""
import random
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.perfil_deducido import db, registrar_interaccion  # noqa: E402
from mongo.recomendaciones import recomendar_stands  # noqa: E402

SEMILLA = 42
STANDS_POR_ASISTENTE = 4
TOP_CANDIDATOS = 10
PROB_FAVORITO = 0.3
FECHAS = ["07-11-2026", "08-11-2026", "09-11-2026"]


def simular():
    random.seed(SEMILLA)
    db.interacciones.delete_many({})
    db.asistentes.update_many({}, {"$set": {"intereses_deducidos": {}}})

    total = 0
    for asis in db.asistentes.find({}, {"intereses_declarados": 1}):
        gustos = asis.get("intereses_declarados", [])
        if not gustos:
            continue

        candidatos = recomendar_stands(asis["_id"], top_n=TOP_CANDIDATOS) or []
        stands = random.sample(candidatos, min(STANDS_POR_ASISTENTE, len(candidatos)))
        for s in stands:
            tipo = "favorito" if random.random() < PROB_FAVORITO else "visita"
            registrar_interaccion(asis["_id"], s["_id"], tipo, s["tags"], random.choice(FECHAS))
            total += 1

        charla = list(db.presentaciones.aggregate([
            {"$match": {"tags": {"$in": gustos}}},
            {"$sample": {"size": 1}},
        ]))
        if charla:
            c = charla[0]
            registrar_interaccion(asis["_id"], c["_id"], "asistencia", c["tags"], c["fecha"])
            total += 1

    con_perfil = db.asistentes.count_documents({"intereses_deducidos": {"$ne": {}}})
    print(f"-> {total} interacciones registradas ({db.interacciones.count_documents({})} en MongoDB).")
    print(f"-> {con_perfil} asistentes con intereses deducidos.")


if __name__ == "__main__":
    simular()
