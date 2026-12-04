"""Coleta de notícias pela busca em RSS do Google Notícias.

Cada termo de config/termos.yml vira uma busca. A janela da busca cobre apenas o tempo desde a última
rodada concluída, com 1 h de folga (mínimo de 2 h, máximo de 24 h): assim a rodada das 7h pega a noite e as
rodadas de meia em meia hora trazem só o que é novo. Testes de 03/12/2026: o operador when:2h funciona; a
busca de 24 h traz no máximo os ~100 itens mais relevantes e perde parte do que saiu na última hora; mais de
~35 buscas seguidas com 1 s de intervalo receberam HTTP 429.

Testes de 26/10/2026 (projeto Chat bot): o link aponta para news.google.com e precisa ser decodificado
(texto.py); muitos itens chegam com hora 07:00 porque o veículo não informou a hora, por isso a página
ordena pelo instante em que o sistema viu a notícia, e não pela data do RSS.
"""

import email.utils
import html
import math
import re
import time
import urllib.parse

import feedparser
import requests

from .config import USER_AGENT, agora, termos_ativos

URL_BUSCA = "https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
PAUSA_S = 2.5
ESPERA_429_S = 60
ESPERA_CONEXAO_S = 30
# Em 04/12/2026, às 10h, o Google recusou a conexão em 29 de 35 buscas seguidas (logo depois de um 429 às 9h30).
# Depois de tantas falhas seguidas, insistir só prolonga o bloqueio: a coleta para e a rodada seguinte
# cobre o mesmo período (janela_horas conta desde a última coleta completa).
FALHAS_SEGUIDAS_MAX = 3


def janela_horas(ultima_rodada_iso: str | None) -> int:
    """Recebe o instante da última coleta completa (todas as buscas responderam)."""
    if not ultima_rodada_iso:
        return 24
    import datetime as dt
    decorrido = (agora() - dt.datetime.fromisoformat(ultima_rodada_iso)).total_seconds() / 3600
    return max(2, min(24, math.ceil(decorrido) + 1))


def _texto_html(trecho: str) -> str:
    sem_tags = re.sub(r"<[^>]+>", " ", trecho or "")
    return " ".join(html.unescape(sem_tags).split())


def _titulo_limpo(titulo: str, veiculo: str) -> str:
    """O Google Notícias acrescenta ' - Veículo' ao fim do título."""
    if veiculo and titulo.endswith(" - " + veiculo):
        return titulo[: -len(veiculo) - 3].strip()
    return titulo.strip()


def buscar(termo: str, horas: int = 24) -> list[dict]:
    url = URL_BUSCA.format(q=urllib.parse.quote(f"{termo} when:{horas}h"))
    for tentativa in (1, 2):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        except (requests.ConnectionError, requests.Timeout):
            if tentativa == 2:
                raise
            time.sleep(ESPERA_CONEXAO_S)
            continue
        if r.status_code == 429 and tentativa == 1:
            time.sleep(ESPERA_429_S)
            continue
        r.raise_for_status()
        break
    feed = feedparser.parse(r.content)
    itens = []
    for e in feed.entries:
        veiculo = (e.get("source") or {}).get("title", "")
        site = (e.get("source") or {}).get("href", "")
        publicado = None
        if e.get("published"):
            try:
                publicado = email.utils.parsedate_to_datetime(e.published).isoformat()
            except (TypeError, ValueError):
                publicado = None
        itens.append({
            "titulo": _titulo_limpo(e.get("title", ""), veiculo),
            "link_google": e.get("link", ""),
            "veiculo": veiculo,
            "site": site,
            "publicado_rss": publicado,
            "trecho": _texto_html(e.get("summary", "")),
        })
    return itens


def coletar(horas: int = 24, limite_termos: int | None = None) -> tuple[list[dict], dict]:
    """Roda todas as buscas. Devolve (itens, resumo). Cada item leva o termo e a seção que o trouxeram;
    o mesmo link vindo de dois termos fica uma vez só, com os dois termos anotados."""
    vistos_em = agora().isoformat(timespec="seconds")
    por_link: dict[str, dict] = {}
    resumo = {"janela_horas": horas, "buscas": 0, "falhas": [], "itens_brutos": 0}
    termos = termos_ativos()[: limite_termos or None]
    seguidas = 0
    for i, t in enumerate(termos):
        if seguidas >= FALHAS_SEGUIDAS_MAX:
            resumo["falhas"] += [{"termo": r["termo"], "erro": "não buscado: o Google recusou as buscas anteriores"}
                                 for r in termos[i:]]
            break
        if i:
            time.sleep(PAUSA_S)
        try:
            itens = buscar(t["termo"], horas)
        except requests.RequestException as e:
            resumo["falhas"].append({"termo": t["termo"], "erro": str(e)[:300]})
            seguidas += 1
            continue
        seguidas = 0
        resumo["buscas"] += 1
        resumo["itens_brutos"] += len(itens)
        for it in itens:
            atual = por_link.get(it["link_google"])
            if atual:
                if t["termo"] not in atual["termos"]:
                    atual["termos"].append(t["termo"])
                continue
            por_link[it["link_google"]] = {**it, "termos": [t["termo"]], "secao_termo": t["secao"],
                                           "visto_em": vistos_em}
    resumo["itens_unicos"] = len(por_link)
    resumo["completa"] = not resumo["falhas"]
    return list(por_link.values()), resumo
