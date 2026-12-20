# WhatsApp Support Bot

Proyecto independiente para soporte por WhatsApp con WAHA NOWEB, Rails 8, MySQL, Solid Queue y un servicio FastAPI de respuestas RAG con Gemini. Incluye una integración opcional con Telegram que consulta el mismo índice de conocimiento.

## Componentes

- `waha/`: Compose local para WAHA, Rails, MySQL y FastAPI.
- `rails-backend/`: webhooks autenticados, conversaciones, respuestas, handoff y trabajos de entrega.
- `rag-service/`: respuestas con fuentes e indexación versionada de PDFs y archivos de texto.
- `telegram_bot.py` y `rag_engine.py`: puente opcional para mantener Telegram sobre el mismo índice.
- `openspec/changes/whatsapp-support-bot/`: propuesta, diseño, especificaciones y estado de implementación.
- `docs/implementation-plan-v3.html`: plan fuente utilizado para esta implementación.

## Requisitos

- Docker Engine con Docker Compose.
- Python 3 para el iniciador y el panel local. Una clave de Google AI Studio si eliges Gemini.
- Un número secundario de WhatsApp para pruebas. WAHA NOWEB funciona como una sesión de WhatsApp Web; conserva la sesión en el volumen `waha_sessions`.

## Iniciar WhatsApp localmente

Desde la raíz del proyecto, prepara `.env` con secretos distintos y una clave de Google:

```bash
cp .env.example .env
```

Edita `.env` y reemplaza todos los valores `replace-with-*`. Mantén `.env` privado y fuera de Git.

En Linux con Docker Compose v2 y Python 3, selecciona el modo en el `.env` de la raíz y ejecuta `./bin/bot` desde la raíz. El iniciador mantiene el mismo proyecto Docker y los mismos volúmenes al cambiar de modo. Si el archivo ya existe, edítalo sin reemplazarlo.

| BOT_MODE | Procesamiento de WhatsApp | Configuración necesaria |
| --- | --- | --- |
| `rails_gemini` (predeterminado) | Rails recibe eventos de WAHA y Solid Queue procesa y entrega respuestas con Gemini | `GOOGLE_API_KEY` |
| `n8n_ollama` | Rails recibe y almacena el evento firmado. n8n consulta los pendientes, decide si necesita documentos, consulta RAG con Ollama y solicita a Rails el registro y entrega. Su trabajador permanece apagado. | `FLOW_TOKEN` aleatorio y los dos modelos de Ollama |

En ambos modos se requieren los secretos de WAHA y RAG del archivo de ejemplo. El bot empieza deshabilitado. Para cambiar de modo, cierra el panel con Ctrl+C, cambia `BOT_MODE` y vuelve a ejecutar `./bin/bot`. Los contenedores siguen funcionando cuando cierras el panel. Para detener todo desde la raíz usa `docker compose --env-file .env -p waha -f waha/docker-compose.yml --profile '*' stop`.

**Panel de consulta.** Abre `http://127.0.0.1:8088` mientras corre el iniciador. Puedes cambiar `PANEL_PORT` en el archivo. El panel actualiza el estado de los contenedores, los eventos recientes y los modelos instalados cada diez segundos. Los eventos muestran servicio, fecha, nivel o resultado HTTP para evitar divulgar conversaciones y claves. Rails, WAHA y RAG conservan los puertos definidos en tu archivo.

**Preparar n8n y Ollama en la PC de destino.** Configura `BOT_MODE=n8n_ollama` y genera un `FLOW_TOKEN` con `openssl rand -hex 32`. Arranca con `./bin/bot`. En otra terminal, desde la raíz, descarga los modelos allí una sola vez:

```bash
cd waha
docker compose --env-file ../.env --profile n8n_ollama exec ollama ollama pull qwen3.5:4b
docker compose --env-file ../.env --profile n8n_ollama exec ollama ollama pull embeddinggemma
```

Puedes elegir otros modelos locales mediante `OLLAMA_CHAT_MODEL` y `OLLAMA_EMBEDDING_MODEL`. El arranque comprueba el modo y deja la descarga de modelos a cargo del operador. Cuando prepares los documentos, ejecuta el comando de indexación de este README en cada modo que vayas a usar. Se comparten los archivos fuente, mientras que cada modelo de búsqueda usa su propio índice.

1. Abre n8n en `http://127.0.0.1:5678`, crea el usuario local e importa `n8n/support.json` desde el editor.
2. Crea dos credenciales **Header Auth**. Para los nodos que llaman a Rails usa el nombre de cabecera `X-Flow-Token` y el valor de `FLOW_TOKEN`. Para **Consultar Ollama** usa `X-RAG-Shared-Secret` y el valor de `RAG_SHARED_SECRET`.
3. Publica el flujo una sola vez. Cada diez segundos comprueba los pendientes. Un error de conexión con el servicio de IA deja el mensaje pendiente. El volumen de n8n conserva el usuario, las credenciales y el flujo entre arranques.
4. Vincula la sesión WAHA con un número de prueba. Mantén el webhook global que viene configurado. Habilita el bot como se indica abajo, pregunta por un dato conocido y verifica en WhatsApp que llegue una sola respuesta.

Para los siguientes comandos de operación, entra en `waha/`.

MySQL solo está disponible dentro de la red privada de Compose. Abre el panel de WAHA, inicia la sesión `default` y vincula el número secundario de prueba. El bot empieza deshabilitado. Habilítalo después de configurar respuestas iniciales:

```bash
docker compose --env-file ../.env exec rails bin/rails runner 'BusinessFaq.create!(question: "¿Cuál es el horario?", answer: "Atendemos de lunes a viernes, de 9:00 a 17:00.")'
docker compose --env-file ../.env exec rails bin/rails bot:enable
```

Las preguntas frecuentes se comparan después de normalizar mayúsculas, acentos y puntuación. Las preguntas restantes consultan RAG si `ai_enabled` está activo. Cuando la evidencia es insuficiente, el bot usa el texto de fallback y deriva a soporte humano al alcanzar el límite configurado.

## Neon para producción

La configuración de Neon está en `neon.ts`. Rails usa PostgreSQL en producción mediante `DATABASE_URL`; `QUEUE_DATABASE_URL` es opcional y, si no se define, el Solid Queue de producción comparte la conexión PostgreSQL principal. La aplicación usa `DATABASE_URL` (con pooler) para atender tráfico. Conserva el valor `DATABASE_URL_UNPOOLED` para ejecutar migraciones con una conexión directa. No compartas ni subas `.env`.

Configura `DATABASE_URL` (pooler), `DATABASE_URL_UNPOOLED` (migraciones) y `SECRET_KEY_BASE` como variables del entorno de despliegue; genera esta última con `bin/rails secret`. Antes de iniciar Rails por primera vez en producción, ejecuta `bin/rails db:prepare` con `DATABASE_URL` apuntando temporalmente a `DATABASE_URL_UNPOOLED`. El Compose local sigue usando MySQL y no requiere credenciales de Neon.

## Base de conocimiento

En el panel local `http://127.0.0.1:8088/`, abre **Documentos del bot**, selecciona un PDF con texto o un TXT en UTF-8 de hasta 20 MB y pulsa **Subir e indexar**. El panel guarda el archivo en `rag_documents/` y actualiza el índice del modo activo. Los PDF escaneados necesitan OCR antes de subirlos. Para usar los mismos documentos después de cambiar de modo, indexa en ese modo con el comando de abajo.

Coloca PDFs o archivos UTF-8 `.txt` en `rag_documents/` y publícalos con:

```bash
cd waha
docker compose --env-file ../.env exec rag-service python -m app.index
```

Los índices se construyen como snapshots y se activan mediante un puntero atómico. Se conservan las páginas de los PDF y los snapshots anteriores para procesos que aún los estén usando. No edites los archivos de Chroma mientras el servicio esté activo.

### Integración opcional con Telegram

Telegram puede compartir el índice activo y publicar un PDF desde una cuenta administradora. Instala las dependencias desde la raíz:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Configura `TELEGRAM_BOT_TOKEN` y `TELEGRAM_ADMIN_IDS`, además de `RAG_SHARED_SECRET` y `RAG_BASE_URL=http://127.0.0.1:8000`, y ejecuta:

```bash
python telegram_bot.py
```

## Operaciones

El bot puede deshabilitarse globalmente. Para poner una conversación en soporte humano o devolverla al bot, usa el `chat_id` guardado por WAHA (puede terminar en `@lid`):

```bash
docker compose --env-file ../.env exec rails bin/rails bot:disable
docker compose --env-file ../.env exec -e CHAT_ID='CUSTOMER_CHAT_ID@lid' rails bin/rails conversations:handoff
docker compose --env-file ../.env exec -e CHAT_ID='CUSTOMER_CHAT_ID@lid' rails bin/rails conversations:resume
docker compose --env-file ../.env exec rails bin/rails retention:delete_old_messages
docker compose --env-file ../.env logs -f rails rails-worker rag-service waha
```

Un mensaje marcado `delivery_unknown` podría haberse enviado; revisa la conversación en WhatsApp antes de tomar una acción manual. La configuración local no publica un webhook en Internet. Usa un número secundario de prueba y no lo vincules a otro transporte a la vez.

## Pruebas

Las pruebas de FastAPI están en `rag-service/tests/`:

```bash
python -m pip install -r rag-service/requirements-dev.txt
python -m pytest -q rag-service/tests
```

Las pruebas Rails están en `rails-backend/test/` y requieren MySQL. Con el stack iniciado, ejecútalas en el contenedor Rails:

```bash
cd waha
docker compose --env-file ../.env run --rm -e RAILS_ENV=test rails bundle exec rails test
```

## Subirlo a un repositorio privado

Esta carpeta se preparó con un repositorio Git nuevo, sin historial ni remoto. Cuando crees el repositorio privado, agrega su URL y crea el primer commit:

```bash
git remote add origin <URL_DEL_REPOSITORIO_PRIVADO>
git add .
git commit -m "Initial WhatsApp support bot"
git push -u origin main
```
