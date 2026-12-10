import os
import json
import base64
import hmac
import subprocess
import threading
from email import policy
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# Funciona igual no Termux (sem PORT) e no Render (PORT definido pelo Render)
BASE_DIR = os.environ.get("APP_BASE_DIR") or os.path.expanduser("~/minha-empresa")
APP_DIR = os.path.join(BASE_DIR, "app-web")
UPLOAD_DIR = os.path.join(APP_DIR, "uploads")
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
            decoded = base64.b64decode(header[6:]).decode("utf-8")
        except Exception:
            return False
        _, _, pw = decoded.partition(":")
        return hmac.compare_digest(pw.encode(), PASSWORD.encode())

    def _ask_auth(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Central 3D"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_text(self, code, text):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            return self._send_text(200, "ok")
        if not self._authorized():
            return self._ask_auth()
        super().do_GET()

    def do_HEAD(self):
        if not self._authorized():
            return self._ask_auth()
        super().do_HEAD()

    def do_POST(self):
        if not self._authorized():
            return self._ask_auth()
        if self.path != "/api/chat":
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        fields, uploaded_file = parse_multipart(self.headers, body)

        message = fields.get("message", "")
        agent = fields.get("agent", "")
        file_note = ""

        if uploaded_file:
            filename, content = uploaded_file
            if filename:
                dest = os.path.join(UPLOAD_DIR, filename)
                with open(dest, "wb") as f:
                    f.write(content)
                file_note = f"\n[Ficheiro anexado guardado em: {dest} - Analise este ficheiro se aplicável]"

        system_prompt = ""


        if agent:


            try:


                with open(os.path.join(BASE_DIR, "app-web", "agentes.json"), "r", encoding="utf-8") as f:


                    system_prompt = json.load(f).get(agent, "")


            except Exception:


                pass


        prefix = f"Acione o agente @{agent}: " if agent else ""
        full_prompt = f"{prefix}{message}{file_note}".strip()
        system_prompt = ""
        if agent:
            try:
                with open(os.path.join(BASE_DIR, "app-web", "agentes.json"), "r", encoding="utf-8") as f:
                    system_prompt = json.load(f).get(agent, "")
            except Exception:
                pass

        try:
            import urllib.request
            token = os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("FREELLMAPI_TOKEN")
            url = "http://127.0.0.1:3001/v1/messages"
            headers = {"Content-Type": "application/json", "x-api-key": token, "Authorization": f"Bearer {token}", "anthropic-version": "2023-06-01"}
            d={"model":"auto","max_tokens":1024,"messages":[{"role":"user","content":full_prompt}]}
            if system_prompt: d["system"]=system_prompt
            data=json.dumps(d).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=120) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                reply = res_data["content"][0]["text"]
        except urllib.error.HTTPError as e:
            reply = f"Erro API ({e.code}): {e.read().decode('utf-8')}"
        except Exception as e:
            reply = f"Erro: {e}"

        resp_bytes = json.dumps({"reply": reply}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)


if __name__ == "__main__":
    print(f"Servidor a correr em http://{HOST}:{PORT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
