#!/usr/bin/env bash
# Script para levantar los servicios de la demo

set -e

if docker compose version >/dev/null 2>&1; then
    DOCKER_CMD="docker compose"
elif sudo docker compose version >/dev/null 2>&1; then
    DOCKER_CMD="sudo docker compose"
else
    DOCKER_CMD="docker-compose"
fi

echo "Iniciando servicios con $DOCKER_CMD..."
$DOCKER_CMD up -d --build

echo ""
echo "Servicios activos:"
echo "- Streamlit:    http://localhost:8501"
echo "- Spark UI:     http://localhost:8080"
echo "- Spark Driver: http://localhost:8090/health"
echo "- Spark:        3 workers (worker-1 al worker-3)"
echo "- Mongo:        5 nodos replica set (27017 - 27021)"
echo ""
echo "Comandos para pruebas de fallo en vivo:"
echo "1. Matar 1 worker (el buscador sigue funcionando):"
echo "   $DOCKER_CMD stop spark-worker-2"
echo "2. Matar todos los workers (Streamlit sigue en linea, el buscador falla):"
echo "   $DOCKER_CMD stop spark-worker-1 spark-worker-2 spark-worker-3"
echo "3. Levantar workers de nuevo:"
echo "   $DOCKER_CMD start spark-worker-1 spark-worker-2 spark-worker-3"
echo "4. Matar primario de Mongo:"
echo "   $DOCKER_CMD stop mongo1"
