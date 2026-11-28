"""Carga stands y vocabulario de tags hacia MongoDB (idempotente)."""
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from limpieza.limpieza import obtener_datos_limpios  # noqa: E402
from limpieza.procesar_tags import generar_stands, generar_vocabulario_tags  # noqa: E402
from mongo.conexion import MONGO_DB, conectar_mongo  # noqa: E402


def cargar_datos_a_mongo():
    print(f"Conectando a MongoDB ({MONGO_DB})...")
    _, db = conectar_mongo()

    print("Generando stands y vocabulario desde los datasets...")
    df_games, df_anime, df_comics = obtener_datos_limpios()
    df_stands = generar_stands(df_games, df_anime, df_comics)
    df_tags = generar_vocabulario_tags(df_stands)

    print(f"Cargando {len(df_stands)} stands...")
    db.stands.delete_many({})
    db.stands.insert_many(df_stands.to_dict(orient="records"))
    print(f"-> {db.stands.count_documents({})} stands en MongoDB.")

    db.stands.create_index("tags", name="idx_tags")
    print("-> índice idx_tags creado sobre stands.tags")

    print(f"Cargando {len(df_tags)} tags...")
    db.tags.delete_many({})
    db.tags.insert_many(df_tags.to_dict(orient="records"))
    print(f"-> {db.tags.count_documents({})} tags en MongoDB.")

    print("Carga completada con éxito.")


if __name__ == "__main__":
    cargar_datos_a_mongo()
