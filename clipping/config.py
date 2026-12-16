"""Caminhos, fuso e leitura dos arquivos de configuração."""

import datetime as dt
import json
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config"
DADOS = RAIZ / "data"
SITE = RAIZ / "site"
FUSO = ZoneInfo("America/Sao_Paulo")
USER_AGENT = "clipping-eventos-criticos/0.1 (+https://github.com)"


def agora() -> dt.datetime:
    return dt.datetime.now(FUSO)


def ler_yaml(nome: str):
    with open(CONFIG / nome, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def ler_json(caminho: Path, padrao):
    if not caminho.exists():
        return padrao
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def gravar_json(caminho: Path, dados) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    tmp.replace(caminho)


def sem_acento(texto: str) -> str:
    """Minúsculas, sem acento e com espaços simples: para comparar nomes e títulos."""
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.lower().split())


def termos_ativos() -> list[dict]:
    """Termos fixos e personalizados ativos e não expirados, cada um com 'termo' e 'secao'."""
    cfg = ler_yaml("termos.yml")
    hoje = agora().date()
    saida = []
    for origem in ("termos", "personalizados"):
        for t in cfg.get(origem) or []:
            if not t or not t.get("termo") or t.get("ativo") is False:
                continue
            expira = t.get("expira_em")
            if expira and dt.date.fromisoformat(str(expira)) < hoje:
                continue
            saida.append({"termo": str(t["termo"]), "secao": t.get("secao", "agua_barragens"),
                          "personalizado": origem == "personalizados"})
    for termo in (cfg.get("ana_na_midia") or {}).get("termos") or []:  # por último: os eventos vêm primeiro
        saida.append({"termo": str(termo), "secao": "ana_na_midia", "personalizado": False})
    from . import caso  # aqui dentro: caso importa este módulo
    if caso.ativo():
        for termo in caso.configuracao()["termos"]:
            saida.append({"termo": str(termo), "secao": "caso", "personalizado": False})
    return saida


def secoes() -> dict:
    return ler_yaml("termos.yml").get("secoes", {})
