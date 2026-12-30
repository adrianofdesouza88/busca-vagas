#!/usr/bin/env python3
"""Coleta vagas, pontua pelo seu currículo e gera vagas.csv. Só usa a biblioteca padrão."""
import csv, html, json, re, sqlite3, time, unicodedata, urllib.parse, urllib.request
from datetime import date

# ---------- AJUSTE AQUI ----------
BUSCAS = ["devops", "infraestrutura", "sysadmin", "linux", "cloud"]
GREENHOUSE = []  # nome da empresa na URL boards.greenhouse.io/NOME
LEVER = []       # nome da empresa na URL jobs.lever.co/NOME

# palavra-chave: peso (baseado no seu currículo)
PESOS = {
    "linux": 4, "kubernetes": 4, "docker": 4, "ci/cd": 4,
    "jenkins": 3, "gitlab": 3, "vmware": 3, "zabbix": 3, "grafana": 3,
    "windows server": 2, "active directory": 2, "nginx": 2, "apache": 2,
    "tomcat": 2, "rancher": 2, "veeam": 2, "bacula": 2, "networker": 2,
    "wazuh": 2, "firewall": 2, "backup": 1, "dns": 1, "dhcp": 1,
}
# pedidas com frequência e que NÃO estão no currículo: só aparecem como alerta
LACUNAS = ["aws", "azure", "gcp", "terraform", "ansible", "python", "ingles"]
TITULO_OK = ["devops", "infra", "sysadmin", "sre", "linux", "cloud", "plataforma", "platform"]
TITULO_FORA = ["estagio", "estagiario", "senior", "sr", "especialista", "coordenador",
               "gerente", "lead", "banco de talentos"]
LOCAIS_OK = ["santo andre", "sao bernardo", "sao caetano", "diadema", "maua", "ribeirao pires", "rio grande da serra"]
INCLUIR_REMOTO = True  # False para esconder as vagas remotas
NOTA_MINIMA = 10
# ---------------------------------

def norm(texto):
    t = unicodedata.normalize("NFKD", html.unescape(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"<[^>]+>", " ", t)

def tem(palavra, texto):
    return re.search(rf"(?<![a-z0-9]){re.escape(palavra)}(?![a-z0-9])", texto) is not None

def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "busca-vagas-pessoal/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def gupy():
    # endpoint do portal, não documentado: pode mudar ou parar de responder
    lidas = 0
    for termo in BUSCAS:
        for offset in range(0, 1000, 50):  # até 20 páginas por termo
            q = urllib.parse.urlencode({"jobName": termo, "limit": 50, "offset": offset})
            dados = baixar(f"https://portal.gupy.io/api/job-search/jobs?{q}")["data"]
            lidas += len(dados)
            for v in dados:
                remoto = v.get("workplaceType") == "remote" or v.get("isRemoteWork")
                yield {"titulo": v["name"], "empresa": v.get("careerPageName", ""),
                       "local": "remoto" if remoto else f'{v.get("city", "")} {v.get("state", "")}',
                       "descricao": v.get("description", ""), "url": v["jobUrl"]}
            time.sleep(1.5)
            if len(dados) < 50:
                break
    print(f"[gupy] {lidas} vagas lidas antes do filtro")

def greenhouse():
    for e in GREENHOUSE:
        for v in baixar(f"https://boards-api.greenhouse.io/v1/boards/{e}/jobs?content=true")["jobs"]:
            yield {"titulo": v["title"], "empresa": e, "local": v["location"]["name"],
                   "descricao": v.get("content", ""), "url": v["absolute_url"]}

def lever():
    for e in LEVER:
        for v in baixar(f"https://api.lever.co/v0/postings/{e}?mode=json"):
            extra = " ".join(l.get("content", "") for l in v.get("lists", []))
            yield {"titulo": v["text"], "empresa": e,
                   "local": v.get("categories", {}).get("location", ""),
                   "descricao": v.get("descriptionPlain", "") + " " + extra, "url": v["hostedUrl"]}

def local_ok(local):
    local = norm(local)
    if "remot" in local:
        return INCLUIR_REMOTO
    return any(p in local for p in LOCAIS_OK)

def avaliar(v):
    titulo = norm(v["titulo"])
    texto = titulo + " " + norm(v["descricao"])
    if not any(p in titulo for p in TITULO_OK) or any(tem(p, titulo) for p in TITULO_FORA):
        return None
    if not local_ok(v["local"]):
        return None
    achou = [p for p in PESOS if tem(p, texto)]
    nota = sum(PESOS[p] for p in achou)
    if nota < NOTA_MINIMA:
        return None
    return nota, achou, [p for p in LACUNAS if tem(p, texto)]

def main():
    db = sqlite3.connect("vagas.db")
    db.execute("""CREATE TABLE IF NOT EXISTS vagas(url TEXT PRIMARY KEY, data TEXT, nota INT,
        titulo TEXT, empresa TEXT, local TEXT, combina TEXT, falta TEXT, status TEXT DEFAULT 'nova')""")
    novas = 0
    for fonte in (gupy, greenhouse, lever):
        try:
            for v in fonte():
                r = avaliar(v)
                if r:
                    cur = db.execute("INSERT OR IGNORE INTO vagas VALUES(?,?,?,?,?,?,?,?,'nova')",
                        (v["url"], str(date.today()), r[0], v["titulo"], v["empresa"], v["local"],
                         ", ".join(r[1]), ", ".join(r[2])))
                    novas += cur.rowcount
        except Exception as erro:
            print(f"[aviso] fonte {fonte.__name__} falhou: {erro}")
    db.commit()
    cur = db.execute("SELECT * FROM vagas ORDER BY data DESC, nota DESC")
    with open("vagas.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([c[0] for c in cur.description])
        col = [c[0] for c in cur.description].index("local")
        linhas = [l for l in cur if local_ok(l[col])]
        w.writerows(linhas)
    print(f"{novas} vagas novas. {len(linhas)} no arquivo vagas.csv")

if __name__ == "__main__":
    main()