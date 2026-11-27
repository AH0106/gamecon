# GAMECON 2026 - Guía del Proyecto y Demostración

Sistema de recomendación de stands para convención de videojuegos, anime y cómics, respaldado por MongoDB Atlas, procesamiento distribuido con Apache Spark y frontend interactivo en Streamlit.

---

## 1. Arquitectura del Sistema

- **Base de Datos Principal:** MongoDB Atlas (`bdgamecon`)
  - 3,717 stands catalogados por dominio (`juego`, `anime`, `manga_comic`).
  - 81 tags únicos en vocabulario normalizado.
  - 100 asistentes registrados con intereses declarados e interacciones registradas.
  - Índice multikey `idx_tags` sobre el campo `tags` para acelerar consultas.
- **Motor de Recomendación (TF-IDF):** Implementado en Python y MongoDB Aggregation Pipelines (`src/recomendaciones.py`).
- **Frontend Interactivo:** Streamlit (`app.py`), disponible tanto en local como en Docker.
- **Clúster Distribuido (Docker Compose):**
  - **Apache Spark 3.5:** 1 Master + 5 Workers con Web UI en tiempo real.
  - **MongoDB Replica Set:** 5 nodos locales configurados en el replica set `rs0` con elección automática de primario.

---

## 2. Puesta en Marcha (Un solo comando)

Para levantar todo el entorno con Docker (Spark Master, 5 Workers, 5 nodos Mongo y Streamlit):

```bash
sudo docker compose up -d
```
*(o usando el script `./iniciar_demo.sh`)*

### Servicios disponibles:
| Servicio | URL / Puerto | Descripción |
|---|---|---|
| **Streamlit Web** | [http://localhost:8501](http://localhost:8501) | Buscador y recomendador interactivo |
| **Spark Master UI** | [http://localhost:8080](http://localhost:8080) | Panel de control de Spark y estado de los 5 workers |
| **Spark Master Socket** | `spark://localhost:7077` | Puerto de conexión para jobs de Spark |
| **Mongo Replica Set** | Puertos `27017` a `27021` | Nodos `mongo1` a `mongo5` (`rs0`) |

---

## 3. Demostración del Recomendador y TF-IDF

### ¿Cómo demostrar que se está usando TF-IDF?

1. **En la Aplicación Web (Streamlit):**
   - Abrir [http://localhost:8501](http://localhost:8501) (o ejecutar en local: `./venv/bin/streamlit run app.py`).
   - En la vista **"Buscar por Tags"**, seleccionar tags como `action` y `mecha`.
   - El sistema calcula el puntaje con TF-IDF:
     - Tags ultra-frecuentes como `action` tienen un peso **IDF bajo** (aporte marginal al puntaje).
     - Tags raros y específicos como `mecha` o `cyberpunk` tienen un peso **IDF alto**.
     - El score divide la suma de IDFs por $\sqrt{\text{total de tags}}$, evitando que stands con listas enormes de tags genéricos monopolicen los primeros lugares.
   - En la vista **"Recomendador por Asistente"**, seleccionar cualquier asistente:
     - Se muestran los **intereses declarados** más los **intereses deducidos** (ponderados por frecuencia e IDF de sus interacciones pasadas).
     - Muestra el listado de stands ordenados por **Puntaje TF-IDF**.

2. **En el Código Fuente:**
   - Archivo: `src/recomendaciones.py`
   - Función `calcular_idf(tags)`: Calcula $\text{IDF}(t) = \ln(N / df_t)$ consultando la colección `stands` y `tags`.
   - Función `recomendar_por_tags(tags, dominio, top_n)`: Pipeline de agregación de MongoDB que proyecta los pesos calculados y computa el puntaje de similitud normalizado en la base de datos.

3. **Modo Consola Interactivo:**
   ```bash
   python src/recomendaciones.py
   ```
   Permite ingresar IDs como `ASIS_0001` o `1` y ver los puntajes y tags coincidentes en terminal.

---

## 4. Demostración de Apache Spark y Tolerancia a Fallos

### Paso 1: Abrir la interfaz de Spark
Abrir en el navegador [http://localhost:8080](http://localhost:8080). Se apreciará el Spark Master con sus **5 Workers vivos** (`worker-1` a `worker-5`).

### Paso 2: Ejecutar el cálculo distribuido
En una terminal, lanzar el script de prueba dentro del contenedor del Master:

```bash
sudo docker exec -it gamecon-spark-master /opt/spark/bin/spark-submit /app/spark_demo.py
```

El script genera un dataset dividido en **20 particiones** repartidas entre los 5 workers y ejecuta cálculos continuos durante una ventana de 40 segundos.

### Paso 3: Simular caída de workers en vivo
Durante los 40 segundos de ejecución, abrir otra terminal y apagar uno o dos workers:

```bash
sudo docker stop gamecon-spark-worker-2
sudo docker stop gamecon-spark-worker-4
```

### Paso 4: Evidencia
1. En la Web UI (`http://localhost:8080`), los workers detenidos pasarán inmediatamente a estado **`DEAD`**.
2. En la terminal donde corre el script, **el cálculo NO falla ni se interrumpe**: Spark detecta los nodos caídos, recupera el linaje de las particiones afectadas y las reasigna automáticamente a los workers restantes (`worker-1`, `worker-3`, `worker-5`).

---

## 5. Pregunta Clave: ¿Cómo responder si piden "eliminar un worker y pasarle más trabajo al 3ro"?

Si en la evaluación preguntan: *¿Puedo matar el worker 2 y pasarle manualmente la mayoría de las tareas al worker 3?*

**Respuesta conceptual y técnica:**
1. **Abstracción del DAGScheduler:** En arquitecturas modernas como Apache Spark, el programador no asigna tareas manualmente a un nodo físico específico. Spark opera bajo el principio de planificación declarativa: los datos se dividen en particiones lógicas (RDDs/DataFrames) y el `TaskScheduler` asigna tareas a los ejecutores según disponibilidad de hilos (cores).
2. **Re-ejecución por Linaje:** Cuando el `worker-2` muere, Spark marca sus particiones como perdidas y las vuelve a planificar en la cola de tareas pendientes. Los workers que tengan slots libres las toman automáticamente.
3. **Control de carga por recursos:** Si se desea que un nodo en particular (ej. `worker-3`) procese más tareas que los demás, no se le "empujan" tareas a mano, sino que se le configuran **más núcleos o memoria** en su definición (ej. `SPARK_WORKER_CORES=2` o `SPARK_WORKER_CORES=4` en `docker-compose.yml`). Spark asignará proporcionalmente más tareas concurrentes a ese nodo porque tiene mayor capacidad de cómputo disponible.

---

## 6. Demostración de Replicación en MongoDB (Replica Set)

El entorno incluye 5 nodos locales de MongoDB (`mongo1` a `mongo5`) configurados en el replica set `rs0`.

### Ver el estado de los 5 miembros:
```bash
sudo docker exec -it gamecon-mongo1 mongosh --eval "rs.status().members.map(m => ({name: m.name, stateStr: m.stateStr}))"
```
Uno de ellos aparecerá como `PRIMARY` y los otros 4 como `SECONDARY`.

### Demostrar alta disponibilidad (Failover):
1. Quórum de 5 nodos: $\lfloor 5/2 \rfloor + 1 = 3$. El clúster tolera la caída simultánea de hasta **2 nodos** sin perder la capacidad de escritura.
2. Detener el nodo primario actual:
   ```bash
   sudo docker stop gamecon-mongo1
   ```
3. Verificar en cualquiera de los nodos secundarios cómo se eligió automáticamente un nuevo PRIMARY en segundos:
   ```bash
   sudo docker exec -it gamecon-mongo2 mongosh --eval "rs.status().members.map(m => ({name: m.name, stateStr: m.stateStr}))"
   ```

---

## 7. Ejecución Local de Streamlit (Sin Docker)

Si se desea correr el frontend de Streamlit directamente en el host:

```bash
# Activar entorno virtual y ejecutar
./venv/bin/streamlit run app.py
```
Acceder en el navegador a [http://localhost:8501](http://localhost:8501).

---

## 8. Detener los Servicios

Para detener todos los contenedores de la demostración cuando finalice:

```bash
sudo docker compose down
```
