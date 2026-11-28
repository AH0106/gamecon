"""Registro de interacciones y actualización del perfil deducido."""
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.conexion import conectar_mongo  # noqa: E402

_, db = conectar_mongo()

PESOS = {"favorito": 2, "visita": 1, "asistencia": 1}


def registrar_interaccion(asistente_id, objetivo_id, tipo_interaccion, tags_objetivo, fecha=None):
    """Registra una interacción y actualiza el perfil deducido del asistente."""
    db.interacciones.insert_one({
        "asistente_id": asistente_id,
        "objetivo_id": objetivo_id,
        "tipo": tipo_interaccion,
        "fecha": fecha,
    })

    peso = PESOS.get(tipo_interaccion, 1)
    incrementos = {f"intereses_deducidos.{tag}": peso for tag in tags_objetivo}
    if incrementos:
        db.asistentes.update_one({"_id": asistente_id}, {"$inc": incrementos})
