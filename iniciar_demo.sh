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
$DOCKER_CMD up -d

echo ""
echo "Servicios activos:"
echo "- Streamlit:   http://localhost:8501"
echo "- Spark UI:    http://localhost:8080"
echo "- Spark:       5 workers (worker-1 al worker-5)"
echo "- Mongo:       5 nodos replica set (27017 - 27021)"
echo ""
echo "Comandos para la demo:"
echo "1. Correr calculo distribuido Spark:"
echo "   $DOCKER_CMD exec -it gamecon-spark-master /opt/spark/bin/spark-submit /app/spark_demo.py"
echo "2. Matar worker en vivo:"
echo "   $DOCKER_CMD stop gamecon-spark-worker-2"
echo "3. Matar primario de Mongo:"
echo "   $DOCKER_CMD stop gamecon-mongo1"
