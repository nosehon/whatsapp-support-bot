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
- Una clave de Google AI Studio para Gemini.
- Un número secundario de WhatsApp para pruebas. WAHA NOWEB funciona como una sesión de WhatsApp Web; conserva la sesión en el volumen `waha_sessions`.

## Iniciar WhatsApp localmente

Desde la raíz del proyecto, prepara `.env` con secretos distintos y una clave de Google:

```bash
cp .env.example .env
```

Edita `.env` y reemplaza todos los valores `replace-with-*`. Mantén `.env` privado y fuera de Git.

Construye las imágenes de Rails y FastAPI con:

```bash
npm run build
```

Inicia los servicios:

```bash
cd waha
docker compose --env-file ../.env up --build -d
```

Los servicios locales quedan disponibles en:

- Rails: `http://127.0.0.1:3000/up`
- WAHA: `http://127.0.0.1:3001`
- Salud de RAG: `http://127.0.0.1:8000/health`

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

Configura `TELEGRAM_BOT_TOKEN` y `TELEGRAM_ADMIN_IDS`, además de `GOOGLE_API_KEY`, `RAG_SHARED_SECRET` y `RAG_BASE_URL=http://127.0.0.1:8000`, y ejecuta:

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
