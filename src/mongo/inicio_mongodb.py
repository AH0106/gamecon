"""Crea las colecciones base del proyecto en MongoDB si no existen."""
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.conexion import conectar_mongo  # noqa: E402


def inicializar_colecciones():
    _, db = conectar_mongo()
    colecciones = ["tags", "stands", "presentaciones", "asistentes", "interacciones"]
    for col in colecciones:
        if col not in db.list_collection_names():
            db.create_collection(col)
            print(f"Colección '{col}' creada.")
        else:
            print(f"Colección '{col}' ya existe.")


if __name__ == "__main__":
    inicializar_colecciones()
