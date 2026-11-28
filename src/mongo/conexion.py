"""Conexión compartida a MongoDB para ETL, recomendador y aplicación web."""
import os
from pathlib import Path
from dotenv import load_dotenv
from pymongo import MongoClient

SRC_DIR = Path(__file__).resolve().parents[1]
RAIZ = SRC_DIR.parent

load_dotenv(SRC_DIR / ".env")
load_dotenv(RAIZ / ".env")

DEFAULT_URI = "mongodb+srv://cristobalcastro1_db_user:1234@cluster0.towey3r.mongodb.net/bdgamecon?retryWrites=true&w=majority"
MONGO_URI = os.getenv("MONGO_URI") or DEFAULT_URI
MONGO_DB = os.getenv("MONGO_DB", "bdgamecon")


def conectar_mongo(timeout_ms: int = 5000):
    """Retorna (client, db) apuntando a la base configurada."""
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=timeout_ms)
    return client, client[MONGO_DB]
