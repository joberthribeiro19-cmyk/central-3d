import os, json, re, urllib.request
from urllib.parse import urlparse, parse_qs
import mimetypes

def handle_download(handler, dl_dir, up_dir):
    q = parse_qs(urlparse(handler.path).query)
    fname = os.path.basename((q.get("file") or [""])[0])
    if not fname:
        handler._send_text(400, "Arquivo ausente")
        return True
    for folder in (dl_dir, up_dir):
        cand = os.path.realpath(os.path.join(folder, fname))
        if cand.startswith(os.path.realpath(folder) + os.sep) and os.path.isfile(cand):
            data = open(cand, "rb").read()
            ctype, _ = mimetypes.guess_type(fname)
            handler.send_response(200)
            handler.send_header("Content-Type", ctype or "application/octet-stream")
            handler.send_header("Content-Disposition", f"attachment; filename=\"{fname}\"")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)
            return True
    handler._send_text(404, "Arquivo nao encontrado")
    return True

def call_openrouter(user_txt, sys_txt=""):
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    model = os.environ.get("OPENROUTER_MODEL", "openrouter/free")
    msgs = ([{"role": "system", "content": sys_txt}] if sys_txt else []) + [{"role": "user", "content": user_txt}]
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}", "HTTP-Referer": "https://central-3d.onrender.com", "X-Title": "Central 3D"}
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps({"model": model, "max_tokens": 1400, "messages": msgs}).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]

def parse_file_tags(reply, dl_dir):
    def _mk(m):
        try:
            obj = json.loads(m.group(1))
            fname = os.path.basename(str(obj.get("nome", "saida.txt")).strip()) or "saida.txt"
            with open(os.path.join(dl_dir, fname), "w", encoding="utf-8") as fw:
                fw.write(str(obj.get("conteudo", "")))
            return f"\n\n[Baixar arquivo: /api/download?file={fname}]"
        except Exception as e:
            return f"\n\n[Erro arquivo: {e}]"
    return re.sub(r"<GERAR_ARQUIVO>\s*(\{.*?\})\s*</GERAR_ARQUIVO>", _mk, reply, flags=re.S)
