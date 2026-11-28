"""Compara el plan de ejecución de MongoDB con y sin índice multikey sobre tags."""
import json
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.conexion import conectar_mongo  # noqa: E402

_, db = conectar_mongo()

CONSULTA = {"tags": {"$in": ["isekai", "mecha"]}}
NOMBRE_INDICE = "idx_tags"


def medir():
    plan = db.stands.find(CONSULTA).explain()
    stats = plan["executionStats"]
    plan_txt = json.dumps(plan["queryPlanner"]["winningPlan"])
    etapa = "IXSCAN" if "IXSCAN" in plan_txt else ("COLLSCAN" if "COLLSCAN" in plan_txt else "otra")
    return {
        "etapa": etapa,
        "docs_examinados": stats["totalDocsExamined"],
        "claves_examinadas": stats["totalKeysExamined"],
        "devueltos": stats["nReturned"],
        "ms": stats["executionTimeMillis"],
    }


if __name__ == "__main__":
    total = db.stands.count_documents({})
    if NOMBRE_INDICE in db.stands.index_information():
        db.stands.drop_index(NOMBRE_INDICE)
    antes = medir()
    db.stands.create_index("tags", name=NOMBRE_INDICE)
    despues = medir()

    print(f"Consulta: {CONSULTA} (colección stands: {total} documentos)\n")
    print(f"{'':20}{'SIN índice':>14}{'CON índice':>14}")
    for k in antes:
        print(f"{k:20}{str(antes[k]):>14}{str(despues[k]):>14}")
