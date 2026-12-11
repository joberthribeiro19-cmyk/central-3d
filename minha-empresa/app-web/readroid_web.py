import json
from pathlib import Path
from readroid_core import analyzer

def _resumo(path, pasta):
    r = {}
    for nome, fn in (("sha256", lambda: analyzer.sha256_file(path)),
                     ("estrutura", lambda: analyzer.inspect_apk(path)),
                     ("manifesto", lambda: analyzer.analyze_manifest(path, pasta)),
                     ("strings", lambda: analyzer.scan_strings(path))):
        try:
            r[nome] = fn()
        except Exception as e:
            r[nome] = "erro: " + str(e)
    return json.dumps(r, ensure_ascii=False, default=str)[:6000]

def analisar(arquivos, pasta):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    saida = []
    for i, p in enumerate(arquivos, 1):
        saida.append("=== APK %d: %s ===\n%s" % (i, Path(p).name, _resumo(Path(p), pasta)))
    return "\n".join(saida)
