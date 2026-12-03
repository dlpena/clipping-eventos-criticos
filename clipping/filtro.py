"""Filtro sem custo: notícia já vista, título repetido, notícia antiga e exclusões pelo título."""

import datetime as dt

from rapidfuzz import fuzz

from .config import DADOS, agora, gravar_json, ler_json, ler_yaml, sem_acento

ARQ_VISTOS = DADOS / "vistos.json"
DIAS_MEMORIA = 7
HORAS_JANELA = 72
SIMILARIDADE_TITULO = 90


def _carregar_vistos() -> dict:
    """{'links': {link: iso}, 'titulos': {titulo_normalizado: iso}}, sem o que passou de 7 dias."""
    v = ler_json(ARQ_VISTOS, {"links": {}, "titulos": {}})
    corte = (agora() - dt.timedelta(days=DIAS_MEMORIA)).isoformat()
    return {k: {x: t for x, t in v.get(k, {}).items() if t >= corte} for k in ("links", "titulos")}


def filtrar(itens: list[dict]) -> tuple[list[dict], list[dict], dict]:
    """Devolve (aprovados, descartes, vistos_atualizado). 'vistos' só é gravado por registrar_vistos(),
    depois que a rodada termina, para que uma rodada interrompida não perca notícias."""
    excl = ler_yaml("exclusoes.yml")
    termos_excl = [sem_acento(t) for t in excl.get("titulo_contem") or []]
    sites_bloq = [s.lower() for s in excl.get("sites_bloqueados") or []]
    vistos = _carregar_vistos()
    corte_rss = agora() - dt.timedelta(hours=HORAS_JANELA)
    titulos_rodada: list[str] = []
    aprovados, descartes = [], []
    for it in itens:
        tit = sem_acento(it["titulo"])
        motivo = None
        if it["link_google"] in vistos["links"]:
            motivo = None  # já processado em rodada anterior: some sem registro
            continue
        if it.get("publicado_rss") and dt.datetime.fromisoformat(it["publicado_rss"]) < corte_rss:
            motivo = f"publicada há mais de {HORAS_JANELA} h"
        elif any(s and s in (it.get("site") or "").lower() for s in sites_bloq):
            motivo = "site bloqueado"
        else:
            achado = next((t for t in termos_excl if t and f" {t} " in f" {tit} "), None)
            if achado:
                motivo = f"exclusão no título: {achado}"
        if not motivo:
            if tit in vistos["titulos"]:
                motivo = "título já visto"
            elif any(fuzz.token_sort_ratio(tit, t) >= SIMILARIDADE_TITULO for t in titulos_rodada):
                motivo = "título quase igual a outro da rodada"
        if motivo:
            descartes.append({**it, "etapa": "filtro", "motivo": motivo})
        else:
            aprovados.append(it)
            titulos_rodada.append(tit)
    return aprovados, descartes, vistos


def registrar_vistos(vistos: dict, itens: list[dict]) -> None:
    instante = agora().isoformat(timespec="seconds")
    for it in itens:
        vistos["links"][it["link_google"]] = instante
        vistos["titulos"].setdefault(sem_acento(it["titulo"]), instante)
    gravar_json(ARQ_VISTOS, vistos)
