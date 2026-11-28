"""Cliente HTTP para consultar el servicio Spark Driver y Spark Master UI desde Streamlit."""
import json
import os
import urllib.error
import urllib.request

SPARK_DRIVER_URL = os.getenv("SPARK_DRIVER_URL", "http://localhost:8090")
SPARK_MASTER_UI = os.getenv("SPARK_MASTER_UI", "http://localhost:8080")


class SparkNoDisponibleError(Exception):
    """Error lanzado cuando el clúster Spark no puede responder la búsqueda."""


def obtener_estado_spark(master_ui_url=None):
    """Obtiene el estado en vivo de Spark Master y sus workers."""
    base_url = (master_ui_url or SPARK_MASTER_UI).rstrip("/")
    url = f"{base_url}/json/"
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        # Deduplicar por host para no mostrar entradas DEAD obsoletas al reiniciar contenedores
        por_host = {}
        for w in data.get("workers", []):
            host = w.get("host", "") or w.get("id", "")
            item = {
                "id": w.get("id", ""),
                "host": host,
                "state": w.get("state", "UNKNOWN"),
                "cores": w.get("cores", 0),
                "coresused": w.get("coresused", 0),
                "lastheartbeat": w.get("lastheartbeat", 0),
            }
            prev = por_host.get(host)
            if prev is None:
                por_host[host] = item
            elif item["state"] == "ALIVE" and prev["state"] != "ALIVE":
                por_host[host] = item
            elif item["state"] == prev["state"] and item["lastheartbeat"] > prev["lastheartbeat"]:
                por_host[host] = item

        workers = sorted(por_host.values(), key=lambda x: x["host"])
        alive = sum(1 for w in workers if w["state"] == "ALIVE")
        return {
            "online": True,
            "master_status": data.get("status", "UNKNOWN"),
            "alive_workers": alive,
            "total_workers": len(workers),
            "workers": workers,
            "active_apps": len(data.get("activeapps", [])),
        }
    except Exception as e:
        return {
            "online": False,
            "master_status": "OFFLINE",
            "alive_workers": 0,
            "total_workers": 0,
            "workers": [],
            "active_apps": 0,
            "error": str(e),
        }


def buscar_en_spark(tags, dominio=None, top_n=10, pesos_tags=None, delay_ms=0):
    """Envía una búsqueda de similitud de coseno al Spark Driver."""
    url = f"{SPARK_DRIVER_URL.rstrip('/')}/buscar"
    payload = json.dumps({
        "tags": tags,
        "dominio": dominio,
        "top_n": top_n,
        "pesos_tags": pesos_tags or {},
        "delay_ms": delay_ms,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    timeout_http = max(20, int((delay_ms or 0) / 1000 * 8 + 20))
    try:
        with urllib.request.urlopen(req, timeout=timeout_http) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("resultados", []), data.get("meta", {})
    except urllib.error.HTTPError as e:
        detalle = e.read().decode("utf-8", errors="replace")
        try:
            msg = json.loads(detalle).get("error", detalle)
        except Exception:
            msg = detalle
        raise SparkNoDisponibleError(msg) from e
    except Exception as e:
        raise SparkNoDisponibleError(f"No se pudo conectar con Spark Driver ({SPARK_DRIVER_URL}): {e}") from e


def recargar_spark():
    """Solicita a Spark Driver recargar el catálogo de stands desde MongoDB."""
    url = f"{SPARK_DRIVER_URL.rstrip('/')}/reload"
    req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise SparkNoDisponibleError(f"No se pudo recargar el catálogo en Spark: {e}") from e
