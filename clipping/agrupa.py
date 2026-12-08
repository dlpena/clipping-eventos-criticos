"""Junta notícias do mesmo evento. Trinta veículos cobrindo a mesma cheia viram um item com trinta fontes.

Chave do evento: família do tipo + município (código IBGE), ou + UF quando não há município. Notícia sem
local fica sozinha. Um evento aceita fontes novas enquanto a última atualização tiver menos de 72 h; depois
disso, o mesmo local e tipo abrem um evento novo.
"""

import datetime as dt
import hashlib

from .config import agora, sem_acento

HORAS_ABERTO = 72
FAMILIA = {
    "cheia_inundacao": "cheia", "enxurrada_alagamento": "cheia", "deslizamento": "deslizamento",
    "seca_estiagem": "seca", "barragem": "barragem", "usina_hidreletrica": "barragem",
    "falta_de_agua": "agua", "contaminacao_de_agua": "agua", "energia": "energia",
    "decreto_emergencia_calamidade": "decreto", "alerta_oficial": "alerta", "outro": "outro",
}


def chave_evento(extr: dict, local: dict, id_noticia: str) -> str:
    familia = FAMILIA.get(extr["tipo_evento"], "outro")
    if local.get("cod_ibge"):
        return f"{familia}|{local['cod_ibge']}"
    if local.get("uf"):
        nome = sem_acento(extr.get("municipio") or extr.get("corpo_hidrico") or "")
        return f"{familia}|{local['uf']}|{nome}"
    return f"{familia}|sem-local|{id_noticia}"


def id_noticia(link: str) -> str:
    return hashlib.sha1(link.encode("utf-8")).hexdigest()[:12]


def _site(f: dict) -> str:
    return (f.get("site") or f.get("veiculo") or "").lower().removeprefix("https://").removeprefix("www.")


def incorporar(eventos: list[dict], it: dict, extr: dict, local: dict) -> tuple[dict, bool]:
    """Acrescenta a notícia a um evento aberto com a mesma chave, ou cria o evento. Devolve
    (evento, precisa_confirmar): verdadeiro para evento novo ou cuja gravidade pela regra passou da que o
    confirmador já julgou."""
    agora_iso = agora().isoformat(timespec="seconds")
    nid = id_noticia(it["link_google"])
    chave = chave_evento(extr, local, nid)
    corte = (agora() - dt.timedelta(hours=HORAS_ABERTO)).isoformat()
    fonte = {"id": nid, "titulo": it["titulo"], "veiculo": it["veiculo"], "site": it.get("site"),
             "url": it.get("url") or it["link_google"], "publicado_rss": it.get("publicado_rss"),
             "visto_em": it["visto_em"], "evidencia": extr["evidencia"] if extr["evidencia_confere"] else None,
             "tem_texto": extr["tem_texto"]}
    ev = next((e for e in eventos if chave in [e["chave"], *e.get("chaves_extras", [])]
               and e["atualizado_em"] >= corte and not e["status"].startswith("fundido")), None)
    if ev is None:
        ev = {
            "id": hashlib.sha1(f"{chave}|{agora_iso}".encode()).hexdigest()[:12], "chave": chave,
            "secao": extr["secao"], "tipo_evento": extr["tipo_evento"],
            "municipio": local.get("municipio") or extr.get("municipio") or None, "uf": local.get("uf"),
            "cod_ibge": local.get("cod_ibge"), "lat": local.get("lat"), "lon": local.get("lon"),
            "localizacao": local["localizacao"], "corpo_hidrico": extr.get("corpo_hidrico") or None,
            "data_evento": extr.get("data_evento") or None, "indicadores": extr["indicadores"],
            "gravidade": extr["gravidade_regra"], "urgencia": extr["urgencia"], "resumo": extr["resumo"],
            "titulo": it["titulo"], "primeiro_visto_em": it["visto_em"], "atualizado_em": agora_iso,
            "fontes": [fonte], "status": "aguardando confirmação", "confirmacao": None,
        }
        eventos.append(ev)
        return ev, True
    if any(f["id"] == nid for f in ev["fontes"]):
        return ev, False
    ev["fontes"].append(fonte)
    ev["atualizado_em"] = agora_iso
    # Gravidade que o confirmador já julgou. Quando ele rebaixa o evento (de 4 para 3, por exemplo), as notícias
    # seguintes chegam com a gravidade antiga e reabririam a confirmação a cada rodada. Só volta a ele a
    # notícia que trouxer gravidade acima da que ele já avaliou. Decisão de 08/12/2026, por custo.
    ja_julgada = max(ev["gravidade"], (ev.get("confirmacao") or {}).get("gravidade_primeiro_leitor") or 0)
    subiu = extr["gravidade_regra"] > ja_julgada
    if subiu:
        ev["gravidade"] = extr["gravidade_regra"]
        ev["indicadores"] = extr["indicadores"]
        ev["resumo"] = extr["resumo"]
        if extr["urgencia"] == "imediata":
            ev["urgencia"] = "imediata"
    return ev, subiu


def fundir(alvo: dict, ev: dict, gravidade: int, urgencia: str) -> None:
    """O evento 'ev' é o mesmo acontecimento de 'alvo': as fontes passam para o alvo, e a chave de 'ev' vira
    apelido do alvo, para que as próximas notícias daquele lugar entrem direto nele."""
    ja = {f["id"] for f in alvo["fontes"]}
    alvo["fontes"] += [f for f in ev["fontes"] if f["id"] not in ja]
    extras = alvo.setdefault("chaves_extras", [])
    for c in [ev["chave"], *ev.get("chaves_extras", [])]:
        if c != alvo["chave"] and c not in extras:
            extras.append(c)
    locais = alvo.setdefault("outros_locais", [])
    if ev.get("municipio") and ev["municipio"] != alvo.get("municipio") and ev["municipio"] not in locais:
        locais.append(ev["municipio"])
    alvo["atualizado_em"] = agora().isoformat(timespec="seconds")
    alvo["gravidade"] = max(alvo["gravidade"], gravidade)
    if urgencia == "imediata" and gravidade:
        alvo["urgencia"] = "imediata"
    ev["status"] = f"fundido em {alvo['id']}"


def resumo_fontes(ev: dict) -> dict:
    sites = {_site(f) for f in ev["fontes"]}
    return {"n_fontes": len(ev["fontes"]), "n_veiculos": len(sites), "fonte_unica": len(sites) == 1,
            "com_evidencia": sum(1 for f in ev["fontes"] if f.get("evidencia")),
            "com_texto": sum(1 for f in ev["fontes"] if f.get("tem_texto"))}
