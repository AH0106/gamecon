"""Demostración de cálculo distribuido en Apache Spark con tolerancia a fallos."""
import sys
import time
from pyspark.sql import SparkSession
from pyspark.sql.functions import count, explode


def main():
    print("Iniciando job distribuido de Spark (GameCon)...")

    master_url = sys.argv[1] if len(sys.argv) > 1 else "spark://spark-master:7077"
    print(f"Conectando a Spark Master: {master_url}...")

    spark = (
        SparkSession.builder
        .appName("GameCon-TFIDF-Demo-Failover")
        .master(master_url)
        .config("spark.executor.memory", "512m")
        .config("spark.executor.cores", "1")
        .config("spark.task.maxFailures", "4")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")
    print("[OK] Conectado al cluster Spark. UI: http://localhost:8080\n")

    datos = [
        (f"Stand_{i}", f"Zona_{i%5}", ["action", "rpg", "sci-fi", "mecha", "comedy"][i % 5:])
        for i in range(1, 20001)
    ]
    df = spark.createDataFrame(datos, ["nombre", "ubicacion", "tags"]).repartition(12)
    print(f"Total registros: {df.count():,} | Particiones: {df.rdd.getNumPartitions()}\n")

    print("Ventana de 40s activa: ejecuta en otra terminal:")
    print("  sudo docker compose stop spark-worker-2\n")

    for i in range(8, 0, -1):
        print(f"  [Procesando particiones... {i*5}s restantes]", flush=True)
        exploded = df.select("nombre", explode("tags").alias("tag"))
        tag_counts = exploded.groupBy("tag").agg(count("nombre").alias("frecuencia")).collect()
        time.sleep(5)

    print("\nCalculo distribuido completado:")
    for row in sorted(tag_counts, key=lambda x: -x["frecuencia"])[:5]:
        print(f"  - Tag: {row['tag']:<12} Frecuencia: {row['frecuencia']:,}")

    spark.stop()


if __name__ == "__main__":
    main()
