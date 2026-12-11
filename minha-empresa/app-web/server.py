import os
import json
import base64
import hmac
import subprocess
import threading
import urllib.request
import urllib.error
from email import policy
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# Funciona igual no Termux (sem PORT) e no Render (PORT definido pelo Render)
BASE_DIR = os.environ.get("APP_BASE_DIR") or os.path.expanduser("~/minha-empresa")
APP_DIR = os.path.join(BASE_DIR, "app-web")
UPLOAD_DIR = os.path.join(APP_DIR, "uploads")
DOWNLOAD_DIR = os.path.join(APP_DIR, "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
PASSWORD = os.environ.get("APP_PASSWORD", "")
TIMEOUT = int(os.environ.get("CLAUDE_TIMEOUT", "300"))
CLAUDE_LOCK = threading.Lock()  # um agente por vez (economiza memoria)


def parse_multipart(headers, body_bytes):
    content_type = headers.get("Content-Type", "")
    raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body_bytes
    msg = BytesParser(policy=policy.default).parsebytes(raw_msg)

    fields = {}
    uploaded_file = None

    if msg.is_multipart():
        for part in msg.iter_parts():
            disposition = part.get("Content-Disposition", "")
            if "form-data" not in disposition:
                continue
            name = part.get_param("name", header="Content-Disposition")
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if filename:
                uploaded_file = (os.path.basename(filename), payload)
            elif name:
                fields[name] = payload.decode("utf-8", errors="replace")
    return fields, uploaded_file


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=APP_DIR, **kwargs)

    def _authorized(self):
        if not PASSWORD:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            if False:
                pass
            else:
                ag_atual = chain[0] if chain else ""
                prefix = f"Acione o agente @{ag_atual}: " if ag_atual else ""
                full_prompt = f"{prefix}{message}{file_note}".strip()
                reply = call_llm(full_prompt, agentes.get(ag_atual, "") if ag_atual else "")

            def _apply_install(m):
                try:
                    obj = json.loads(m.group(1))
                    status = save_skill_github(obj.get("nome", ""), obj.get("prompt", ""))
                    return f"\n\n[Sistema: {status}]"
                except Exception as ex:
                    return f"\n\n[Erro ao instalar skill: {ex}]"

            import helpers
            reply = helpers.parse_file_tags(reply, DOWNLOAD_DIR)
            reply = re.sub(r"<INSTALAR_SKILL>\s*(\{.*?\})\s*</INSTALAR_SKILL>", _apply_install, reply, flags=re.S)
        except urllib.error.HTTPError as e:
            try:
                err_txt = e.read().decode("utf-8", errors="replace")
            except Exception:
                err_txt = str(e)
            reply = f"Erro API ({e.code}): {err_txt}"
        except Exception as e:
            reply = f"Erro: {type(e).__name__}: {e}"

        if not reply or not str(reply).strip():
            reply = "Sem resposta do modelo (retorno vazio)."
        resp_bytes = json.dumps({"reply": str(reply)}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)


if __name__ == "__main__":
    print(f"Servidor a correr em http://{HOST}:{PORT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
