"""Prueba automática de resiliencia en Spark: búsqueda normal, caída en vivo, caída total y recuperación."""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

DRIVER_URL = os.getenv("SPARK_DRIVER_URL", "http://localhost:8090")
STREAMLIT_URL = os.getenv("STREAMLIT_URL", "http://localhost:8501")
WORKERS = ["spark-worker-1", "spark-worker-2", "spark-worker-3"]


def docker_compose(*args):
    cmd = ["docker", "compose", *args]
    if os.geteuid() != 0:
        probe = subprocess.run(["docker", "ps"], capture_output=True)
        if probe.returncode != 0:
            cmd = ["sudo", *cmd]
    res = subprocess.run(cmd, text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"Error ejecutando {' '.join(cmd)}: {res.stderr.strip()}")
    return res.stdout.strip()


def http_get(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def http_post(url, body, timeout=40):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def esperar_workers(objetivo, timeout=30):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        _, estado = http_get(f"{DRIVER_URL}/health")
        if estado.get("alive_workers") == objetivo and estado.get("ready"):
            return estado
        time.sleep(1)
    raise TimeoutError(f"Los workers no llegaron a {objetivo} en {timeout}s")


def main():
    print("1. Verificando estado inicial (3/3 workers y driver listo)...")
    docker_compose("start", *WORKERS)
    health = esperar_workers(3)
    print(f"   OK -> alive_workers={health['alive_workers']}, stands={health['total_stands']}, particiones={health['particiones']}")

    print("\n2. Búsqueda normal en Spark (Coseno TF-IDF)...")
    status, data = http_post(f"{DRIVER_URL}/buscar", {"tags": ["action", "mecha"], "top_n": 3})
    assert status == 200 and len(data["resultados"]) == 3, f"Fallo búsqueda normal: {status} {data}"
    top1 = data["resultados"][0]
    print(f"   OK -> Top 1: {top1['nombre']} (Coseno={top1['puntaje']:.3f}) en {data['meta']['elapsed_ms']} ms")

    print("\n3. Búsqueda con carga (~5s) + APAGANDO spark-worker-2 EN VIVO mientras busca...")
    caja = {}

    def correr_busqueda_lenta():
        caja["res"] = http_post(
            f"{DRIVER_URL}/buscar",
            {"tags": ["role-playing", "adventure"], "top_n": 3, "delay_ms": 2500},
            timeout=50,
        )

    hilo = threading.Thread(target=correr_busqueda_lenta)
    hilo.start()
    time.sleep(2)
    print("   -> Ejecutando: docker compose stop spark-worker-2")
    docker_compose("stop", "spark-worker-2")
    hilo.join()

    st_code, payload = caja["res"]
    assert st_code == 200 and len(payload["resultados"]) == 3, f"Debía sobrevivir con 2 workers: {st_code} {payload}"
    print(
        f"   OK -> Sobrevivió a la caída en vivo! Workers finales: {payload['meta']['alive_workers']}/3 "
        f"| Contenedores que procesaron: {payload['meta']['workers_particiones']}"
    )

    print("\n4. Apagando los 2 workers restantes (0/3) y probando caída del buscador...")
    docker_compose("stop", "spark-worker-1", "spark-worker-3")
    time.sleep(1)
    st_code, err_payload = http_post(f"{DRIVER_URL}/buscar", {"tags": ["action"], "top_n": 3})
    assert st_code == 503, f"Se esperaba HTTP 503 sin workers, llegó {st_code}: {err_payload}"
    with urllib.request.urlopen(STREAMLIT_URL, timeout=5) as ui_resp:
        assert ui_resp.status == 200
    print(f"   OK -> Streamlit sigue en línea (HTTP 200) y el buscador falló controlado (HTTP 503): {err_payload['error']}")

    print("\n5. Encendiendo los 3 workers de nuevo y verificando recuperación automática...")
    docker_compose("start", *WORKERS)
    esperar_workers(3)
    st_code, rec_data = http_post(f"{DRIVER_URL}/buscar", {"tags": ["action", "mecha"], "top_n": 3})
    assert st_code == 200 and len(rec_data["resultados"]) == 3, f"No se recuperó: {st_code} {rec_data}"
    print(f"   OK -> Buscador recuperado! Top 1: {rec_data['resultados'][0]['nombre']} en {rec_data['meta']['elapsed_ms']} ms")
    print("\nTODAS LAS PRUEBAS PASARON CORRECTAMENTE.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nFALLO EN LA PRUEBA: {e}", file=sys.stderr)
        sys.exit(1)
