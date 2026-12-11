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
AGENT_STATUS = set()  # agentes trabalhando agora


def parse_multipart(headers, body_bytes):
    content_type = headers.get("Content-Type", "")
    raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body_bytes
    msg = BytesParser(policy=policy.default).parsebytes(raw_msg)

    fields = {}
    uploaded_file = None
    all_files = []

    if msg.is_multipart():
        for part in msg.iter_parts():
            disposition = part.get("Content-Disposition", "")
            if "form-data" not in disposition:
                continue
            name = part.get_param("name", header="Content-Disposition")
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if filename:
                uploaded_file = (os.path.basename(filename), payload); all_files.append(uploaded_file)
            elif name:
                fields[name] = payload.decode("utf-8", errors="replace")
    return fields, uploaded_file, all_files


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
        if self.path.startswith("/api/status"):
            data = json.dumps({"trabalhando": sorted(AGENT_STATUS)}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data); return
        if self.path.startswith("/api/download"):
            import helpers
            return helpers.handle_download(self, DOWNLOAD_DIR, UPLOAD_DIR)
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
        fields, uploaded_file, all_files = parse_multipart(self.headers, body)

        import re, zipfile, base64, urllib.request
        message = fields.get("message", "")
        agent = fields.get("agent", "").lstrip("@").strip()
        file_note = ""

        if uploaded_file:
            filename, content = uploaded_file
            if filename:
                dest = os.path.join(UPLOAD_DIR, filename)
                with open(dest, "wb") as f:
                    f.write(content)
                ext = os.path.splitext(filename)[1].lower()
                extra = ""
                try:
                    if ext in (".zip", ".apk") and zipfile.is_zipfile(dest):
                        with zipfile.ZipFile(dest, "r") as zf:
                            names = zf.namelist()
                            parts = [f"Arquivos ({len(names)}): " + ", ".join(names[:40])]
                            budget = 10000
                            for n in names:
                                if budget <= 0: break
                                if n.endswith("/") or not n.lower().endswith((".md",".txt",".json",".xml",".py",".js",".html",".css",".yaml",".yml",".properties")): continue
                                raw = zf.read(n)
                                txt = raw.decode("utf-8", errors="ignore").strip()
                                if txt:
                                    chunk = txt[:min(len(txt), 2500, budget)]
                                    parts.append(f"--- {n} ---\n{chunk}")
                                    budget -= len(chunk)
                            extra = "\n" + "\n".join(parts)
                    elif ext in (".txt",".md",".json",".py",".js",".html",".css",".xml",".csv",".yaml",".yml"):
                        extra = "\nConteudo:\n" + content.decode("utf-8", errors="ignore")[:10000]
                except Exception as ex:
                    extra = f"\n[Aviso leitura anexo: {ex}]"
                file_note = f"\n[Ficheiro anexado: {filename} em {dest}]{extra}"

        if agent == "readroid" and all_files:
            try:
                import readroid_web
                caminhos = []
                for fn, ct in all_files:
                    dp = os.path.join(UPLOAD_DIR, fn)
                    with open(dp, "wb") as fh:
                        fh.write(ct)
                    if zipfile.is_zipfile(dp):
                        caminhos.append(dp)
                if caminhos:
                    file_note += "\n[Analise ReaDroid]\n" + readroid_web.analisar(caminhos, os.path.join(UPLOAD_DIR, "_rd"))
            except Exception as ex:
                file_note += "\n[Aviso ReaDroid: %s]" % ex

        ag_path = os.path.join(BASE_DIR, "app-web", "agentes.json")
        try:
            with open(ag_path, "r", encoding="utf-8") as f:
                agentes = json.load(f)
        except Exception:
            agentes = {}

        import helpers
        hist_raw = fields.get("history", "[]")
        try:
            chat_hist = json.loads(hist_raw) if isinstance(hist_raw, str) else (hist_raw or [])
        except Exception:
            chat_hist = []
        q_low = (message or "").lower()
        web_ctx = ""
        if any(k in q_low for k in ("preco", "preço", "valor", "comprar", "loja", "shopee", "mercado livre", "ali", "amazon", "kobra", "impressora", "custo")):
            ws = helpers.web_search_snippet(message)
            if ws:
                web_ctx = "\n[Resultados rapidos de busca web]:\n" + ws
        def call_llm(user_txt, sys_txt=""):
            full_user = user_txt + web_ctx
            if os.environ.get("OPENROUTER_API_KEY", "").strip() and not (os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("FREELLMAPI_TOKEN")):
                return helpers.call_openrouter(full_user, sys_txt, history=chat_hist)
            token = os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("FREELLMAPI_TOKEN")
            url = "http://127.0.0.1:3001/v1/messages"
            headers = {"Content-Type": "application/json", "x-api-key": token, "Authorization": f"Bearer {token}", "anthropic-version": "2023-06-01"}
            msgs = []
            for h in (chat_hist or [])[-30:]:
                r = "assistant" if h.get("role") == "bot" else "user"
                t = str(h.get("text", "")).strip()
                if t: msgs.append({"role": r, "content": t[:2000]})
            if not msgs or msgs[-1]["role"] != "user" or msgs[-1]["content"] != full_user:
                msgs.append({"role": "user", "content": full_user})
            base_sys = "Voce e o assistente da Central 3D (empresa brasileira de impressao 3D). Responda SEMPRE em portugues do Brasil, com foco em impressoras 3D, filamentos e pecas. NUNCA invente precos falsos (como dizer que uma impressora 3D custa R$ 350 ou US$ 49). Se nao houver preco exato nos resultados de busca, diga claramente que nao encontrou o anuncio exato agora, informe a faixa real de mercado de impressoras 3D no Brasil e gere os links diretos de busca pronta na Shopee, Mercado Livre, AliExpress e Amazon. "
            msgs = []
            for h in (chat_hist or [])[-30:]:
                r = "assistant" if h.get("role") == "bot" else "user"
                t = str(h.get("text", "")).strip()
                if t: msgs.append({"role": r, "content": t[:2000]})
            if not msgs or msgs[-1]["role"] != "user" or msgs[-1]["content"] != full_user:
                msgs.append({"role": "user", "content": full_user})
            base_sys = "Voce e o assistente da Central 3D (empresa brasileira de impressao 3D). Responda SEMPRE em portugues do Brasil, com foco em impressoras 3D, filamentos e pecas. NUNCA invente precos falsos (como dizer que uma impressora 3D custa R$ 350 ou US$ 49). Se nao houver preco exato nos resultados de busca, diga claramente que nao encontrou o anuncio exato agora, informe a faixa real de mercado de impressoras 3D no Brasil e gere os links diretos de busca pronta na Shopee, Mercado Livre, AliExpress e Amazon. "
            d = {"model": "auto", "max_tokens": 1400, "system": base_sys + (sys_txt or ""), "messages": msgs}
            req = urllib.request.Request(url, data=json.dumps(d).encode("utf-8"), headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=120) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                return "".join(b.get("text", "") for b in res_data.get("content", []) if isinstance(b, dict)) or ("Resposta sem texto: " + json.dumps(res_data, ensure_ascii=False)[:400])

        def save_skill_github(nome, prompt_txt):
            nome = re.sub(r"[^a-zA-Z0-9_-]", "", nome.lstrip("@")).lower()
            if not nome: return "Nome de skill invalido."
            agentes[nome] = prompt_txt
            with open(ag_path, "w", encoding="utf-8") as f:
                json.dump(agentes, f, ensure_ascii=False, indent=2)
            gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
            if not gh_token:
                return f"Skill @{nome} salva localmente (configure GITHUB_TOKEN no Render para persistir)."
            repo = os.environ.get("GITHUB_REPO", "joberthribeiro19-cmyk/central-3d")
            gh_file = os.environ.get("GITHUB_AGENTES_PATH", "minha-empresa/app-web/agentes.json")
            branch = os.environ.get("GITHUB_BRANCH", "main")
            api_url = f"https://api.github.com/repos/{repo}/contents/{gh_file}"
            gh_headers = {"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json", "User-Agent": "central-3d-bot", "Content-Type": "application/json"}
            sha = None
            try:
                get_req = urllib.request.Request(f"{api_url}?ref={branch}", headers=gh_headers)
                with urllib.request.urlopen(get_req, timeout=20) as r:
                    sha = json.loads(r.read().decode("utf-8")).get("sha")
            except Exception:
                pass
            b64 = base64.b64encode(json.dumps(agentes, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii")
            body_gh = {"message": f"Instala skill @{nome} via chat", "content": b64, "branch": branch}
            if sha: body_gh["sha"] = sha
            put_req = urllib.request.Request(api_url, data=json.dumps(body_gh).encode("utf-8"), headers=gh_headers, method="PUT")
            with urllib.request.urlopen(put_req, timeout=25) as r:
                return f"Skill @{nome} instalada e enviada para o GitHub (deploy automatico no Render iniciado)!"

        mentioned = [m.lower() for m in re.findall(r"@([a-zA-Z0-9_-]+)", message) if m.lower() in agentes]
        is_ceo_flow = (not agent) or (agent == "ceo")
        chain = ([m for m in mentioned if m != "ceo"] or [x for x in ("trend-hunter", "cfo", "slicer-tuning", "modelador-3d", "contador", "social") if x in agentes])[:6] if is_ceo_flow else ([agent] if agent in agentes else ([mentioned[0]] if mentioned else []))

        try:
            if is_ceo_flow:
                contexto = f"{message}{file_note}".strip()
                def _consulta(ag):
                    AGENT_STATUS.add(ag)
                    try:
                        return f"[@{ag}]: " + call_llm(f"Especialista @{ag}. Mensagem atual do usuario: {contexto}. Responda em ate 6 linhas: (a) o que ja se sabe da SUA area pelo historico; (b) a UNICA pergunta mais importante que ainda falta na sua area, ou escreva COMPLETO se ja esta coberta; (c) se o usuario pediu uma tarefa criativa, 3 ideias originais e ousadas da sua area. Nunca invente precos nem respostas do usuario.", agentes.get(ag, ""))
                    except Exception as ex:
                        return f"[@{ag}]: indisponivel ({type(ex).__name__})"
                    finally:
                        AGENT_STATUS.discard(ag)
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=4) as pool:
                    notas = list(pool.map(_consulta, chain))
                AGENT_STATUS.add("ceo")
                try:
                    reply = call_llm(f"{contexto}\n\n[PARECERES INTERNOS DA EQUIPE - nao mostre ao usuario, use para decidir]\n" + "\n".join(notas) + "\n[FIM]\nSe o usuario pediu uma TAREFA (criar nomes, textos, ideias, slogans, calculos), EXECUTE-A por completo e com criatividade, usando as ideias da equipe: traga varias opcoes ousadas e variadas (ex: 12 nomes em estilos diferentes, cada um com 1 linha de por que funciona) e depois faca no maximo 1 pergunta. Senao, faca APENAS a pergunta mais importante dos agentes, curta, com a area (ex: [@contador]). Se todos estiverem COMPLETO ou o usuario pedir, entregue o PLANO FINAL em Passo 1, 2, 3... (produto, equipamento, custos e preco, MEI e contabil, midia), citando os agentes e o que ficou em aberto.", agentes.get("ceo", ""))
                finally:
                    AGENT_STATUS.discard("ceo")
                reply = (reply or "") + "\n\n_Equipe consultada: " + " ".join(n.split("]")[0][1:] + (" ✗" if "indisponivel (" in n else " ✓") for n in notas) + "_"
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
