"""Local bot status and knowledge document uploads."""
import atexit
import html
import re
import signal
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import unquote

PORT, MODE = int(sys.argv[1]), sys.argv[2]
COMPOSE = ["docker", "compose", "-p", "waha", "--env-file", ".env", "-f", "waha/docker-compose.yml", "--profile", "*"]
SOURCE_DIR = Path(__file__).resolve().parents[1] / "rag_documents"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
UPLOAD_LOCK = Lock()
shutdown_started = False

UPLOAD_FORM = """
<section>
  <h2>Documentos del bot</h2>
  <p>Sube un PDF con texto o un archivo TXT en UTF-8 de hasta 20 MB.</p>
  <form id="documents">
    <label for="document">Archivo</label>
    <input id="document" type="file" accept=".pdf,.txt" required>
    <button type="submit">Subir e indexar</button>
  </form>
  <p id="upload-status" role="status"></p>
</section>
<script>
  const form = document.querySelector('#documents');
  const input = document.querySelector('#document');
  const button = form.querySelector('button');
  const status = document.querySelector('#upload-status');
  setInterval(() => {
    if (!input.files.length && !status.textContent && !form.contains(document.activeElement)) {
      location.reload();
    }
  }, 10000);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const file = input.files[0];
    if (!file || button.disabled) return;
    if (file.size > 20 * 1024 * 1024) {
      status.textContent = 'El archivo supera los 20 MB.';
      return;
    }
    button.disabled = input.disabled = true;
    status.textContent = 'Subiendo e indexando el documento…';
    try {
      const response = await fetch('/documents', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Document-Name': encodeURIComponent(file.name)
        },
        body: file
      });
      status.textContent = await response.text();
      if (response.ok) form.reset();
    } catch {
      status.textContent = 'Se perdió la conexión con el panel. Revisa el estado antes de volver a subir el archivo.';
    } finally {
      button.disabled = input.disabled = false;
    }
  });
</script>
"""

def output(*args):
    try:
        result = subprocess.run(COMPOSE + list(args), capture_output=True, text=True, timeout=6)
        return result.stdout if result.returncode == 0 else "Servicio no disponible"
    except subprocess.TimeoutExpired:
        return "Tiempo de espera agotado"


def stop_services():
    global shutdown_started
    if shutdown_started:
        return
    shutdown_started = True
    try:
        result = subprocess.run(
            COMPOSE + ["stop", "-t", "180"],
            capture_output=True,
            text=True,
            timeout=190,
        )
        if result.returncode != 0:
            print("No se pudieron detener todos los servicios de Docker.", file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired):
        print("No se pudieron detener todos los servicios de Docker.", file=sys.stderr)


def handle_exit(_signum, _frame):
    stop_services()
    raise SystemExit(0)

class Panel(BaseHTTPRequestHandler):
    def local_request(self):
        return self.headers.get("Host") in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    def upload_result(self, code, message):
        body = message.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/documents" or not self.local_request():
            self.send_error(404)
            return
        if self.headers.get("Origin") != f"http://{self.headers['Host']}":
            self.upload_result(403, "Sube el archivo desde el panel local.")
            return
        if self.headers.get_content_type() != "application/octet-stream":
            self.upload_result(415, "Selecciona un archivo en el panel.")
            return

        filename = unquote(self.headers.get("X-Document-Name", ""))
        suffix = Path(filename).suffix.lower()
        if (not filename or filename.startswith(".") or len(filename.encode("utf-8")) > 240
                or any(c in "/\\" or ord(c) < 32 or ord(c) == 127 for c in filename)):
            self.upload_result(400, "El nombre del archivo no es válido.")
            return
        if suffix not in {".pdf", ".txt"}:
            self.upload_result(415, "Solo se admiten archivos PDF y TXT.")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= MAX_UPLOAD_BYTES:
            self.upload_result(413, "El archivo debe contener datos y pesar como máximo 20 MB.")
            return
        try:
            self.connection.settimeout(30)
            data = self.rfile.read(size)
        except TimeoutError:
            self.upload_result(408, "Se agotó el tiempo de carga.")
            return
        if len(data) != size:
            self.upload_result(400, "La carga quedó incompleta.")
            return

        if suffix == ".pdf" and not data.startswith(b"%PDF-"):
            self.upload_result(400, "El archivo no tiene una cabecera PDF válida.")
            return
        if suffix == ".txt":
            try:
                has_text = bool(data.decode("utf-8").strip())
            except UnicodeDecodeError:
                has_text = False
            if not has_text:
                self.upload_result(400, "El TXT debe contener texto en UTF-8.")
                return

        if not UPLOAD_LOCK.acquire(blocking=False):
            self.upload_result(409, "Ya hay un documento en proceso. Vuelve a intentarlo cuando termine.")
            return
        try:
            code, message = self.publish_document(filename, data)
        finally:
            UPLOAD_LOCK.release()
        self.upload_result(code, message)

    def publish_document(self, filename, data):
        container_path = f"/var/lib/rag/sources/{filename}"
        written = False
        published = False
        try:
            exists = subprocess.run(
                COMPOSE + ["exec", "-T", "rag-service", "test", "!", "-e", container_path],
                stdin=subprocess.DEVNULL, capture_output=True,
            )
            if exists.returncode != 0:
                if exists.stderr:
                    return 503, "RAG no está disponible para guardar el documento."
                return 409, "Ya existe un documento con ese nombre. Elige otro nombre."
            subprocess.run(
                COMPOSE + [
                    "exec", "-T", "rag-service", "sh", "-c",
                    'cat > "$1"', "panel-upload", container_path,
                ],
                input=data, capture_output=True, check=True,
            )
            written = True
            subprocess.run(
                COMPOSE + ["exec", "-T", "rag-service", "python", "-m", "app.index"],
                stdin=subprocess.DEVNULL, capture_output=True, check=True,
            )
            published = True
        except subprocess.CalledProcessError as error:
            if written:
                subprocess.run(
                    COMPOSE + ["exec", "-T", "rag-service", "rm", "-f", "--", container_path],
                    stdin=subprocess.DEVNULL, capture_output=True,
                )
                written = False
            if error.stderr and b"File exists" in error.stderr:
                return 409, "Ya existe un documento con ese nombre. Elige otro nombre."
            if error.stderr and b"No readable text found" in error.stderr:
                return 422, "No se encontró texto legible en uno de los documentos. Los PDF escaneados requieren OCR."
            return 503, "No se pudo indexar. Revisa que RAG esté activo y que Gemini u Ollama pueda generar embeddings."
        except OSError:
            return 500, "No se pudo guardar o procesar el documento."
        finally:
            if written and not published:
                subprocess.run(
                    COMPOSE + ["exec", "-T", "rag-service", "rm", "-f", "--", container_path],
                    stdin=subprocess.DEVNULL, capture_output=True,
                )
        return 201, f"Documento indexado para el modo {MODE}: {filename}"

    def do_GET(self):
        if self.path != "/" or not self.local_request():
            self.send_error(404)
            return
        status = output("ps", "-a", "--format", "{{.Service}}  {{.Status}}")
        models = output("exec", "-T", "ollama", "ollama", "list") if MODE == "n8n_ollama" else ""
        # Display operational events only: vendor logs may contain QR codes and secrets.
        events = output("logs", "--timestamps", "--no-color", "--tail", "120", "rails", "rails-worker", "rag-service", "n8n")
        rows = []
        for line in events.splitlines():
            service, sep, record = line.partition("|")
            if sep and record.strip():
                level = next((word for word in ("ERROR", "WARN", "Completed", "Started", "INFO") if word in record), None)
                if level:
                    summary = re.search(r"Completed (\d{3})[^\n]*? in (\d+)ms", record)
                    event = f"HTTP {summary[1]} · {summary[2]} ms" if summary else level
                    rows.append(f"{service.strip()}  {record.split()[0][:30]}  {event}")
        sections = [("Servicios", status), ("Eventos recientes", "\n".join(rows[-80:]) or "Sin eventos recientes")]
        if models:
            installed = {row.split()[0] for row in models.splitlines() if row.strip()}
            missing = [name for name in sys.argv[3:] if name not in installed and name + ":latest" not in installed]
            if missing:
                models += "\nPendientes de preparar: " + ", ".join(missing)
            sections.append(("Modelos Ollama instalados", models))
        page = ('<!doctype html><html lang="es"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width"><title>Estado del bot</title>'
                '<style>body{max-width:64rem;margin:3rem auto;padding:1rem;font:17px system-ui;background:#f4f7f6;color:#182e29}pre{padding:1rem;background:white;overflow:auto}</style>'
                '<h1>Estado del bot</h1><p>Modo de arranque · '+html.escape(MODE)+'</p>'+ UPLOAD_FORM +
                ''.join('<h2>'+title+'</h2><pre>'+html.escape(value)+'</pre>' for title,value in sections)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

server = ThreadingHTTPServer(("127.0.0.1", PORT), Panel)
atexit.register(stop_services)
for exit_signal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(exit_signal, handle_exit)

print(f"Panel en http://127.0.0.1:{PORT}", flush=True)
try:
    server.serve_forever()
finally:
    server.server_close()
