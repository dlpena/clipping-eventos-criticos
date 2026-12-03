"""Endereço original e texto completo de uma notícia.

O link do Google Notícias não leva ao site quando aberto por programa (teste de 26/10/2026); o pacote
googlenewsdecoder consulta o próprio Google Notícias para obter o endereço original. Com ele, o HTML é
baixado e o texto principal é extraído pelo trafilatura. Qualquer falha devolve texto vazio: a notícia
segue apenas com título e trecho, e as regras de publicação ficam mais duras (triagem.py).
"""

import requests
import trafilatura
from googlenewsdecoder import gnewsdecoder

from .config import USER_AGENT

LIMITE_CARACTERES = 12000


def endereco_original(link_google: str) -> str | None:
    if "news.google.com" not in link_google:
        return link_google
    try:
        r = gnewsdecoder(link_google, interval=1)
    except Exception:  # o pacote levanta exceções variadas quando o Google muda o formato
        return None
    if (r.get("success") or r.get("status")) and r.get("decoded_url"):
        return r["decoded_url"]
    return None


def baixar_texto(url: str) -> str:
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"},
                         timeout=25)
        if r.status_code != 200 or not r.text:
            return ""
        r.encoding = r.apparent_encoding if not r.encoding or r.encoding.lower() == "iso-8859-1" else r.encoding
        texto = trafilatura.extract(r.text, url=url, include_comments=False, include_tables=False,
                                    favor_precision=True) or ""
    except Exception:
        return ""
    return texto[:LIMITE_CARACTERES]


def completar(item: dict) -> dict:
    """Acrescenta 'url' (original ou None) e 'texto' (completo ou vazio) ao item."""
    if "texto" in item:
        return item
    url = endereco_original(item["link_google"])
    item["url"] = url
    item["texto"] = baixar_texto(url) if url else ""
    return item
