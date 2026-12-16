"""Grava os arquivos de estado (data/) e o arquivo único que a página vai ler (site/dados/painel.json)."""

import datetime as dt

from . import agrupa, ana, caso
from .config import DADOS, SITE, agora, gravar_json, ler_json, secoes

ARQ_EVENTOS = DADOS / "eventos.json"
ARQ_DESCARTES = DADOS / "descartes.json"
ARQ_ESTADO = DADOS / "estado.json"
ARQ_PENDENTES = DADOS / "pendentes.json"
ARQ_PAINEL = SITE / "dados" / "painel.json"
HORAS_EVENTOS = 72   # o mesmo prazo da coleta: a página mostra as últimas 72 h
DIAS_DESCARTES = 3
GRAVIDADE_MINIMA_PAGINA = 3
ORDEM_URGENCIA = {"imediata": 0, "dias": 1, "acompanhamento": 2}


def carregar_eventos() -> list[dict]:
    corte = (agora() - dt.timedelta(hours=HORAS_EVENTOS)).isoformat()
    return [e for e in ler_json(ARQ_EVENTOS, []) if e["atualizado_em"] >= corte]


def gravar_descartes(novos: list[dict]) -> None:
    corte = (agora() - dt.timedelta(days=DIAS_DESCARTES)).isoformat()
    antigos = [d for d in ler_json(ARQ_DESCARTES, []) if d.get("visto_em", "") >= corte]
    campos = ("titulo", "veiculo", "url", "link_google", "publicado_rss", "visto_em", "etapa", "motivo")
    enxutos = [{k: d.get(k) for k in campos if d.get(k) is not None} for d in novos]
    gravar_json(ARQ_DESCARTES, antigos + enxutos)


def _para_pagina(ev: dict) -> dict:
    campos = ("id", "secao", "tipo_evento", "titulo", "resumo", "gravidade", "urgencia", "municipio", "uf",
              "cod_ibge", "lat", "lon", "localizacao", "corpo_hidrico", "data_evento", "indicadores",
              "primeiro_visto_em", "atualizado_em", "outros_locais")
    saida = {k: ev.get(k) for k in campos}
    saida.update(agrupa.resumo_fontes(ev))
    saida["fontes"] = [{k: f.get(k) for k in ("titulo", "veiculo", "url", "publicado_rss", "visto_em", "evidencia")}
                       for f in sorted(ev["fontes"], key=lambda f: f["visto_em"], reverse=True)]
    return saida


def gravar_tudo(eventos: list[dict], estado: dict, custo) -> dict:
    gravar_json(ARQ_EVENTOS, eventos)
    gravar_json(ARQ_ESTADO, estado)
    hoje = agora().date().isoformat()
    gravar_json(DADOS / "arquivo" / f"{hoje}.json",
                [e for e in eventos if e["primeiro_visto_em"][:10] == hoje and e["status"] == "publicado"])

    publicados = [e for e in eventos if e["status"] == "publicado" and e["gravidade"] >= GRAVIDADE_MINIMA_PAGINA]
    publicados.sort(key=lambda e: e["atualizado_em"], reverse=True)
    publicados.sort(key=lambda e: (-e["gravidade"], ORDEM_URGENCIA.get(e["urgencia"], 9)))
    cfg = custo.cfg if custo else {}
    painel = {
        "gerado_em": agora().isoformat(timespec="seconds"),
        "fuso": "America/Sao_Paulo",
        "secoes": secoes(),
        "eventos": [_para_pagina(e) for e in publicados],
        "ana": ana.para_pagina(),
        "caso": caso.para_pagina(),
        "contagem": {
            "publicados": len(publicados),
            "em_acompanhamento": sum(1 for e in eventos if e["status"] == "monitorar"),
            "aguardando": sum(1 for e in eventos if e["status"].startswith("aguardando")),
        },
        "rodada": {k: estado.get(k) for k in ("ultima_rodada", "janela_horas", "coleta", "triagem", "avisos")},
        "custo": {
            "hoje_usd": round(custo.gasto_dia(), 4) if custo else None,
            "mes_usd": round(custo.gasto_mes(), 4) if custo else None,
            "teto_diario_usd": cfg.get("orcamento_diario_usd"),
            "teto_mensal_usd": cfg.get("orcamento_mensal_usd"),
        },
    }
    gravar_json(ARQ_PAINEL, painel)
    return painel
