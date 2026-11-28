"""Genera asistentes simulados en asistentes_simulados.csv."""
import random
from pathlib import Path
import faker
import pandas as pd

fake = faker.Faker("es_CL")
NUM_USUARIOS = 100

TAGS_VALIDOS = [
    "action", "adventure", "fantasy", "sci-fi", "horror", "mystery",
    "romance", "slice_of_life", "sports", "supernatural", "suspense",
    "isekai", "mecha", "psychological", "strategy", "role-playing",
    "shooter", "racing", "comedy", "drama",
]


def generar_asistentes_csv():
    datos = []
    for i in range(1, NUM_USUARIOS + 1):
        gustos = random.sample(TAGS_VALIDOS, 3)
        datos.append({
            "asistente_id": f"ASIS_{i:04d}",
            "nombre": fake.name(),
            "gustos_declarados": ", ".join(gustos),
        })

    df = pd.DataFrame(datos)
    raiz = Path(__file__).resolve().parents[2]
    ruta_salida = raiz / "asistentes_simulados.csv"
    df.to_csv(ruta_salida, index=False, encoding="utf-8")
    print(f"Se generaron {NUM_USUARIOS} asistentes en: {ruta_salida}")
    return df


if __name__ == "__main__":
    generar_asistentes_csv()
