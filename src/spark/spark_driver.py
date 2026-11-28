"""Servicio Spark Driver para búsquedas por similitud de coseno (TF-IDF) en clúster."""
import json
import math
import os
import sys
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pymongo import MongoClient
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, DoubleType, MapType, StringType, StructField, StructType

SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mongo.conexion import MONGO_DB, MONGO_URI  # noqa: E402
from spark.spark_client import obtener_estado_spark  # noqa: E402

SPARK_MASTER_URL = os.getenv("SPARK_MASTER_URL", "spark://spark-master:7077")
SPARK_MASTER_UI = os.getenv("SPARK_MASTER_UI", "http://spark-master:8080")
PARTICIONES = int(os.getenv("SPARK_PARTICIONES", "12"))
QUERY_TIMEOUT_S = float(os.getenv("SPARK_QUERY_TIMEOUT", "15"))

DOMINIO_MAP = {
    "Juegos": "juego",
    "Anime": "anime",
    "Comics/Manga": "manga_comic",
}


def consultar_master_ui():
    """Consulta el estado real de los workers desde Spark Master UI."""
    return obtener_estado_spark(SPARK_MASTER_UI)


class SparkCosineEngine:
    """Mantiene la SparkSession y el DataFrame distribuido de stands vectorizados."""

    def __init__(self):
        self._lock = threading.Lock()
        self.spark = None
        self.stands_df = None
        self.idf_map = {}
        self.total_stands = 0
        self.ready = False
        self.init_error = None

    def inicializar(self):
        try:
            self.init_error = None
            self.spark = (
                SparkSession.builder
                .appName("GameCon-Cosine-Search")
                .master(SPARK_MASTER_URL)
                .config("spark.driver.bindAddress", "0.0.0.0")
                .config("spark.executor.memory", "512m")
                .config("spark.executor.cores", "1")
                .config("spark.task.maxFailures", "4")
                .config("spark.sql.shuffle.partitions", str(PARTICIONES))
                .getOrCreate()
            )
            self.spark.sparkContext.setLogLevel("WARN")
            self._cargar_catalogo()
            self.ready = True
            print(f"Catálogo listo en Spark: {self.total_stands} stands en {PARTICIONES} particiones.")
        except Exception as exc:
            self.init_error = str(exc)
            self.ready = False
            print(f"Error inicializando SparkCosineEngine: {exc}")

    def _cargar_catalogo(self):
        """Carga stands desde MongoDB, calcula IDF y normaliza vectores L2."""
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=8000)
        db = client[MONGO_DB]
        stands = list(db.stands.find({}, {"_id": 1, "nombre": 1, "dominio": 1, "ubicacion": 1, "tags": 1}))
        client.close()

        n = len(stands)
        self.total_stands = n
        df_counts = Counter()
        for s in stands:
            for t in set(s.get("tags") or []):
                df_counts[t] += 1

        self.idf_map = {t: math.log(n / df) for t, df in df_counts.items() if df > 0 and n > 0}

        filas = []
        for s in stands:
            tags = sorted(set(s.get("tags") or []))
            pesos = {t: self.idf_map.get(t, 0.0) for t in tags}
            norma = math.sqrt(sum(v * v for v in pesos.values()))
            pesos_norm = {t: float(v / norma) for t, v in pesos.items()} if norma > 0 else {}
            filas.append((
                str(s["_id"]),
                s.get("nombre", ""),
                s.get("dominio", "juego"),
                s.get("ubicacion", ""),
                tags,
                pesos_norm,
            ))

        schema = StructType([
            StructField("_id", StringType(), False),
            StructField("nombre", StringType(), False),
            StructField("dominio", StringType(), False),
            StructField("ubicacion", StringType(), False),
            StructField("tags", ArrayType(StringType()), False),
            StructField("pesos_norm", MapType(StringType(), DoubleType()), False),
        ])

        if self.stands_df is not None:
            self.stands_df.unpersist(blocking=False)

        rdd = self.spark.sparkContext.parallelize(filas, PARTICIONES)
        self.stands_df = self.spark.createDataFrame(rdd, schema)

        for _ in range(15):
            if consultar_master_ui()["alive_workers"] > 0:
                break
            time.sleep(1)

        if consultar_master_ui()["alive_workers"] > 0:
            self.stands_df.count()

    def recargar(self):
        with self._lock:
            if self.spark is None or self.spark.sparkContext._jsc.sc().isStopped():
                self.inicializar()
            else:
                self._cargar_catalogo()
                self.ready = True
        return {"ok": True, "total_stands": self.total_stands, "particiones": PARTICIONES}

    def ejecutores_activos(self):
        """Cuenta ejecutores vivos en workers (excluyendo al driver)."""
        if self.spark is None:
            return 0
        try:
            infos = self.spark.sparkContext._jsc.sc().statusTracker().getExecutorInfos()
            return max(0, len(infos) - 1)
        except Exception:
            return 0

    def buscar(self, tags, dominio=None, top_n=10, pesos_tags=None, delay_ms=0):
        """Ejecuta similitud de coseno distribuida en los workers de Spark."""
        estado = consultar_master_ui()
        if estado["alive_workers"] == 0:
            raise RuntimeError(
                "Clúster Spark sin workers activos (0/3). "
                "No es posible procesar la búsqueda distribuida."
            )

        if not self.ready or self.stands_df is None or self.spark is None or self.spark.sparkContext._jsc.sc().isStopped():
            with self._lock:
                if not self.ready or self.stands_df is None or self.spark is None or self.spark.sparkContext._jsc.sc().isStopped():
                    self.inicializar()
            if self.init_error:
                raise RuntimeError(f"Error al inicializar Spark Driver: {self.init_error}")
            if not self.ready or self.stands_df is None:
                raise RuntimeError("Spark Driver aún está iniciando el catálogo, reintenta en unos segundos.")

        if not tags:
            return [], {"elapsed_ms": 0.0, "particiones": PARTICIONES, "alive_workers": estado["alive_workers"]}

        delay_ms = max(0, int(delay_ms or 0))
        pesos_tags = pesos_tags or {}
        u_raw = {}
        for t in sorted(set(tags)):
            idf = self.idf_map.get(t, 0.0)
            tf = float(pesos_tags.get(t, 1.0))
            if idf > 0 and tf > 0:
                u_raw[t] = tf * idf

        norma_u = math.sqrt(sum(v * v for v in u_raw.values()))
        if norma_u == 0:
            return [], {"elapsed_ms": 0.0, "particiones": PARTICIONES, "alive_workers": estado["alive_workers"]}
        u_norm = {t: v / norma_u for t, v in u_raw.items()}

        inicio = time.perf_counter()
        job_group = f"cosine_{int(inicio * 1000)}"

        df_q = self.stands_df
        if dominio and dominio not in ("Todos", "todos"):
            dom_norm = DOMINIO_MAP.get(dominio, dominio.lower())
            df_q = df_q.filter(F.col("dominio") == dom_norm)

        query_tags_lit = F.array([F.lit(t) for t in u_norm.keys()])
        df_q = df_q.filter(F.arrays_overlap(F.col("tags"), query_tags_lit))

        score_expr = None
        for t, u_val in u_norm.items():
            term = F.coalesce(F.col("pesos_norm")[t], F.lit(0.0)) * F.lit(float(u_val))
            score_expr = term if score_expr is None else (score_expr + term)

        df_scored = (
            df_q.withColumn("puntaje", score_expr)
            .withColumn("tags_coincidentes", F.array_intersect(F.col("tags"), query_tags_lit))
            .withColumn("coincidencias", F.size(F.col("tags_coincidentes")))
            .filter(F.col("puntaje") > 0)
            .orderBy(F.desc("puntaje"), F.desc("coincidencias"), F.asc("nombre"))
            .limit(int(top_n))
            .select("_id", "nombre", "dominio", "ubicacion", "tags", "tags_coincidentes", "coincidencias", "puntaje")
        )

        resultado = {"rows": None, "error": None, "workers_particiones": []}

        def ejecutar():
            try:
                self.spark.sparkContext.setJobGroup(job_group, "Cosine Search")
                if delay_ms > 0:
                    pausa_s = delay_ms / 1000.0

                    def simular_en_worker(idx, _it):
                        import socket
                        import time as _time
                        _time.sleep(pausa_s)
                        yield (idx, socket.gethostname())

                    info_w = self.stands_df.rdd.mapPartitionsWithIndex(simular_en_worker).collect()
                    resultado["workers_particiones"] = sorted({host for _, host in info_w})

                resultado["rows"] = [r.asDict(recursive=True) for r in df_scored.collect()]
            except Exception as exc:
                resultado["error"] = exc

        hilo = threading.Thread(target=ejecutar, daemon=True)
        hilo.start()

        timeout_s = max(QUERY_TIMEOUT_S, (delay_ms / 1000.0) * 8 + 15)
        deadline = time.monotonic() + timeout_s
        while hilo.is_alive():
            if time.monotonic() > deadline or consultar_master_ui()["alive_workers"] == 0:
                self.spark.sparkContext.cancelJobGroup(job_group)
                hilo.join(timeout=1)
                raise RuntimeError(
                    "Búsqueda cancelada: los workers de Spark dejaron de responder (0 activos)."
                )
            hilo.join(timeout=0.25)

        if resultado["error"] is not None:
            raise RuntimeError(f"Fallo en Spark al ejecutar la búsqueda: {resultado['error']}")

        elapsed_ms = (time.perf_counter() - inicio) * 1000.0
        estado_final = consultar_master_ui()
        meta = {
            "elapsed_ms": round(elapsed_ms, 1),
            "particiones": self.stands_df.rdd.getNumPartitions(),
            "alive_workers": estado_final["alive_workers"],
            "total_workers": estado_final["total_workers"],
            "active_executors": self.ejecutores_activos(),
            "workers_particiones": resultado["workers_particiones"],
        }
        return resultado["rows"] or [], meta


ENGINE = None


def create_handler(engine):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

        def do_GET(self):
            if self.path == "/health":
                estado = consultar_master_ui()
                estado["ready"] = engine.ready
                estado["init_error"] = engine.init_error
                estado["total_stands"] = engine.total_stands
                estado["particiones"] = PARTICIONES
                estado["active_executors"] = engine.ejecutores_activos()
                self._send_json(200, estado)
                return
            self._send_json(404, {"error": "Ruta no encontrada"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json(400, {"error": "JSON inválido"})
                return

            if self.path == "/buscar":
                try:
                    rows, meta = engine.buscar(
                        tags=body.get("tags", []),
                        dominio=body.get("dominio"),
                        top_n=body.get("top_n", 10),
                        pesos_tags=body.get("pesos_tags"),
                        delay_ms=body.get("delay_ms", 0),
                    )
                    self._send_json(200, {"resultados": rows, "meta": meta})
                except RuntimeError as e:
                    self._send_json(503, {"error": str(e), "estado": consultar_master_ui()})
                except Exception as e:
                    self._send_json(500, {"error": str(e)})
                return

            if self.path == "/reload":
                try:
                    self._send_json(200, engine.recargar())
                except Exception as e:
                    self._send_json(500, {"error": str(e)})
                return

            self._send_json(404, {"error": "Ruta no encontrada"})

    return Handler


def main():
    global ENGINE
    print(f"Iniciando Spark Driver en {SPARK_MASTER_URL}...")
    ENGINE = SparkCosineEngine()
    threading.Thread(target=ENGINE.inicializar, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", 8090), create_handler(ENGINE))
    print("Spark Driver escuchando en http://0.0.0.0:8090")
    server.serve_forever()


if __name__ == "__main__":
    main()
