"""Rodada do clipping: coleta incremental, filtro, triagem, agrupamento e publicação.

Uso:
  python -m clipping.main                 rodada completa
  python -m clipping.main --sem-claude    coleta e filtro; mostra o volume e não gasta nada
  python -m clipping.main --limite 10     tria no máximo 10 notícias; o resto fica pendente para a próxima
  python -m clipping.main --horas 24      força a janela da busca (padrão: desde a última rodada, com folga)
  python -m clipping.main --teste         rodada de teste: o gasto não conta para os tetos do produto

A rodada é incremental e pode rodar atrasada ou repetida: notícia já vista (mesmo link, ou mesmo título) não
volta ao Claude; o que não deu para triar (teto de custo, erro da API, --limite) fica em data/pendentes.json.
"""

import argparse
import sys
import time

from dotenv import load_dotenv

from . import agrupa, ana, caso, coleta, filtro, geo, publica, texto, triagem
from .config import RAIZ, agora, gravar_json, ler_json, ler_yaml

GRAVIDADE_MINIMA_PAGINA = publica.GRAVIDADE_MINIMA_PAGINA
ESPERA_MINIMA_LOTE_S = 60       # com menos tempo que isso não vale abrir um lote (em 21/12/2026 levavam 70 a 90 s)
LIMITE_ANTES_DO_FIM_S = 18 * 60  # a rodada local é derrubada aos 25 min: o lote não espera além dos 18


def _noticias_do_evento(ev: dict, textos: dict) -> list[dict]:
    """Notícias do evento para o passo 3, as com texto primeiro. Rebaixa o texto de rodadas anteriores."""
    saida = []
    for f in sorted(ev["fontes"], key=lambda f: (not f.get("tem_texto"), f["visto_em"])):
        if f["id"] not in textos and f.get("tem_texto") and "news.google.com" not in f["url"]:
            textos[f["id"]] = texto.baixar_texto(f["url"])
        saida.append({"titulo": f["titulo"], "veiculo": f["veiculo"], "publicado_rss": f.get("publicado_rss"),
                      "texto": textos.get(f["id"], ""), "trecho": f.get("evidencia") or ""})
    return saida


def _precisa_do_passo3(ev: dict, tri) -> bool:
    """Aplica as travas de código. Falso quando elas já definem o status do evento."""
    r = agrupa.resumo_fontes(ev)
    if ev["gravidade"] < GRAVIDADE_MINIMA_PAGINA:
        ev["status"] = "monitorar"
        return False
    if r["com_evidencia"] == 0:
        ev["status"] = "barrado: trecho citado não foi encontrado no texto"
        return False
    if r["com_texto"] == 0 and r["fonte_unica"]:
        ev["status"] = "aguardando segunda fonte"  # só título e trecho, de um veículo só
        return False
    if ev["gravidade"] < tri.cfg["passo3_confirmacao"].get("gravidade_minima", 3):
        ev["status"] = "publicado"  # abaixo do corte da confirmação: vale a leitura do passo 2
        return False
    return True


def _abertos(ev: dict, eventos: list[dict]) -> list[dict]:
    """Eventos já publicados no mesmo estado, para o passo 3 dizer se é o mesmo acontecimento."""
    return [e for e in eventos if e is not ev and e["status"] == "publicado"
            and e.get("uf") and e["uf"] == ev.get("uf")][:15]


def _decidir(ev: dict, tri, textos: dict, descartes: list[dict], eventos: list[dict]) -> None:
    """Travas de código e, passando por elas, a decisão do passo 3 pelo envio direto."""
    if not _precisa_do_passo3(ev, tri):
        return
    abertos = _abertos(ev, eventos)
    try:
        d = tri.passo3(ev, _noticias_do_evento(ev, textos), abertos)
    except triagem.OrcamentoEsgotado as e:  # o evento espera a próxima rodada
        ev["status"] = "aguardando confirmação"
        tri.orcamento_esgotado = str(e)
        return
    if d is None:
        ev["status"] = "aguardando confirmação"
        return
    _aplicar_decisao(ev, d, abertos, descartes)


def _decidir_em_lote(fila: list[dict], tri, textos: dict, descartes: list[dict], eventos: list[dict],
                     prazo: float, pronto) -> list[dict]:
    """Decide a fila em lotes, pela metade do preço, até o instante 'prazo'. Devolve o que sobrou para o envio
    direto. Cada lote leva um evento por estado: o seguinte do mesmo estado espera a decisão do anterior, para
    o passo 3 poder reconhecer que é o mesmo acontecimento. 'pronto' é chamado a cada evento resolvido."""
    sobra, fila = [], list(fila)
    while fila and prazo - time.monotonic() >= ESPERA_MINIMA_LOTE_S:
        vez, depois, estados = [], [], set()
        for ev in fila:
            if ev.get("uf") and ev["uf"] in estados:
                depois.append(ev)
                continue
            if not _precisa_do_passo3(ev, tri):
                pronto(ev)
                continue
            estados.add(ev.get("uf"))
            vez.append((ev, _noticias_do_evento(ev, textos), _abertos(ev, eventos)))
        fila = depois
        if not vez:
            continue
        try:
            decisoes = tri.passo3_lote(vez, prazo - time.monotonic())
        except triagem.OrcamentoEsgotado:  # o envio direto registra o teto e deixa os eventos na espera
            return sobra + [ev for ev, _, _ in vez] + fila
        for ev, _, abertos in vez:
            if ev["id"] in decisoes:
                _aplicar_decisao(ev, decisoes[ev["id"]], abertos, descartes)
                pronto(ev)
            else:
                sobra.append(ev)
        if not decisoes:  # lote com problema: não insiste nesta rodada
            break
    return sobra + fila


def _aplicar_decisao(ev: dict, d: dict, abertos: list[dict], descartes: list[dict]) -> None:
    ev["confirmacao"] = {"em": agora().isoformat(timespec="seconds"), "publicar": d["publicar"],
                         "motivo": d["motivo"], "gravidade_primeiro_leitor": ev["gravidade"]}
    if d.get("mesmo_evento_que"):  # mesmo acontecimento de um evento já publicado: as fontes se somam a ele
        agrupa.fundir(abertos[d["mesmo_evento_que"] - 1], ev, d["gravidade"] if d["publicar"] else 0, d["urgencia"])
        return
    if not d["publicar"]:
        ev["status"] = "barrado na confirmação"
        descartes.append({"titulo": ev["titulo"], "veiculo": ev["fontes"][0]["veiculo"],
                          "url": ev["fontes"][0]["url"], "visto_em": ev["primeiro_visto_em"],
                          "etapa": "passo 3 (confirmação)", "motivo": d["motivo"]})
        return
    ev.update(gravidade=d["gravidade"], urgencia=d["urgencia"], titulo=d["titulo"], resumo=d["resumo"])
    ev["status"] = "publicado" if d["gravidade"] >= GRAVIDADE_MINIMA_PAGINA else "monitorar"


def rodar(args) -> int:
    load_dotenv(RAIZ / ".env")
    cfg = ler_yaml("modelos.yml")
    hora = agora().hour
    if not args.forcar and not (cfg.get("horario_inicio", 0) <= hora < cfg.get("horario_fim", 24)):
        print(f"fora do horário das rodadas ({cfg.get('horario_inicio')}h às {cfg.get('horario_fim')}h); use --forcar")
        return 0
    estado_ant = ler_json(publica.ARQ_ESTADO, {})
    inicio = agora()
    ultima_completa = estado_ant.get("ultima_coleta_completa", estado_ant.get("ultima_rodada"))
    horas = args.horas or coleta.janela_horas(ultima_completa)
    avisos: list[str] = []

    # Coleta incremental e filtro sem custo
    itens, res_coleta = coleta.coletar(horas)
    novos, descartes, vistos = filtro.filtrar(itens)
    pendentes_ant = ler_json(publica.ARQ_PENDENTES, [])
    fila = pendentes_ant + novos
    avisos += [f"busca '{f['termo']}': {f['erro'][:80]}" for f in res_coleta["falhas"]]
    print(f"janela {horas} h | buscas {res_coleta['buscas']} | únicos {res_coleta['itens_unicos']} | "
          f"novos {len(novos)} | pendentes de antes {len(pendentes_ant)} | descartes do filtro {len(descartes)}")

    eventos = publica.carregar_eventos()
    tri, res_tri, pendentes = None, {"executada": False}, fila
    n_descartes_gravados = 0

    def salvar_parcial(restantes: list[dict]) -> None:
        """Grava o que a rodada já fez, para que uma rodada derrubada no meio (tempo-limite, queda de energia)
        não perca o que já foi pago. Em 09/12/2026 sete rodadas caíram aos 25 minutos e perderam tudo, porque
        só gravavam no fim. Ordem: custo, pendentes, vistos, eventos e descartes. A página só muda no fim."""
        nonlocal n_descartes_gravados
        tri.custo.gravar()
        gravar_json(publica.ARQ_PENDENTES, [{k: v for k, v in p.items() if k not in ("texto", "url")}
                                            for p in restantes])
        filtro.registrar_vistos(vistos, itens)
        gravar_json(publica.ARQ_EVENTOS, eventos)
        publica.gravar_descartes(descartes[n_descartes_gravados:])
        n_descartes_gravados = len(descartes)

    if not args.sem_claude:
        try:
            tri = triagem.Triagem(teste=args.teste)
        except Exception as e:
            print(f"ERRO: cliente da API não abriu ({e}). Defina ANTHROPIC_API_KEY no arquivo .env.", file=sys.stderr)
            return 2
        agora_fila, pendentes = fila[: args.limite or None], fila[args.limite:] if args.limite else []
        textos: dict[str, str] = {}
        # 'a_confirmar' marca, no próprio evento, a decisão que ficou para trás numa rodada derrubada
        a_confirmar: dict[str, dict] = {e["id"]: e for e in eventos
                                        if e["status"].startswith("aguardando conf") or e.get("a_confirmar")}

        desc_ana, n_ana = ana.processar(itens, tri)  # grava o próprio estado; não muda a fila dos eventos
        descartes += desc_ana
        desc_caso, n_caso = caso.processar(itens, tri)  # idem, para o caso em acompanhamento
        descartes += desc_caso
        tri.custo.gravar()

        seguem, desc1, pend1 = tri.passo1(agora_fila)
        descartes += desc1
        pendentes = pend1 + pendentes
        n_extraidas = n_evento = 0
        for i, it in enumerate(seguem):
            salvar_parcial(seguem[i:] + pendentes)
            if tri.orcamento_esgotado:
                pendentes = seguem[i:] + pendentes
                break
            texto.completar(it)
            try:
                extr = tri.passo2(it)
            except triagem.OrcamentoEsgotado as e:
                tri.orcamento_esgotado = str(e)
                pendentes = seguem[i:] + pendentes
                break
            if extr is None:
                pendentes.append({k: v for k, v in it.items() if k not in ("texto", "url")})
                continue
            n_extraidas += 1
            if not extr["e_evento"]:
                descartes.append({**it, "etapa": "passo 2 (texto)", "motivo": extr["motivo_descarte"] or "não é evento"})
                continue
            n_evento += 1
            local = geo.localizar(extr["municipio"], extr["uf"])
            ev, precisa = agrupa.incorporar(eventos, it, extr, local)
            textos[agrupa.id_noticia(it["link_google"])] = it.get("texto", "")
            if precisa or ev["status"].startswith(("aguardando", "monitorar", "barrado: trecho")):
                a_confirmar[ev["id"]] = ev
                ev["a_confirmar"] = True

        salvar_parcial(pendentes)

        def pronto(ev: dict) -> None:
            ev.pop("a_confirmar", None)
            salvar_parcial(pendentes)

        # Os mais graves são decididos na hora; os demais vão em lote e, se ele demorar, também na hora.
        cfg_lote = cfg["passo3_confirmacao"].get("lote") or {}
        corte = cfg_lote.get("gravidade_maxima", 4) if cfg_lote.get("ativo") else 0
        fila_direta = [e for e in a_confirmar.values() if e["gravidade"] > corte]
        fila_lote = [e for e in a_confirmar.values() if e["gravidade"] <= corte]
        for ev in fila_direta:
            _decidir(ev, tri, textos, descartes, eventos)
            pronto(ev)
        sobra = fila_lote
        inicio_lote = time.monotonic()
        if corte:
            limite = min(cfg_lote.get("espera_max_min", 10) * 60,
                         LIMITE_ANTES_DO_FIM_S - (agora() - inicio).total_seconds())
            sobra = _decidir_em_lote(fila_lote, tri, textos, descartes, eventos, inicio_lote + limite, pronto)
        espera_lote = round(time.monotonic() - inicio_lote)
        for ev in sobra:
            _decidir(ev, tri, textos, descartes, eventos)
            pronto(ev)

        tri.custo.gravar()
        if tri.orcamento_esgotado:
            avisos.append(f"triagem interrompida: {tri.orcamento_esgotado}")
        avisos += tri.falhas
        res_tri = {"executada": True, "na_fila": len(agora_fila), "passaram_passo1": len(seguem),
                   "lidas_passo2": n_extraidas, "eventos_extraidos": n_evento,
                   "eventos_decididos": len(a_confirmar),
                   "fora_do_lote": len(fila_direta) + len(sobra), "espera_lote_s": espera_lote, "pendentes": len(pendentes), "ana_na_midia": n_ana,
                   "caso": n_caso,
                   "custo_rodada_usd": tri.custo.rodada["usd"], "chamadas": tri.custo.rodada["chamadas"],
                   "custo_por_modelo_usd": tri.custo.rodada["por_modelo"]}

    if args.sem_claude and not args.registrar:
        print("modo --sem-claude: nada foi gravado (use --registrar para marcar as notícias como vistas)")
        return 0

    estado = {"ultima_rodada": inicio.isoformat(timespec="seconds"), "janela_horas": horas,
              "ultima_coleta_completa": inicio.isoformat(timespec="seconds") if res_coleta.get("completa", True)
              else ultima_completa,
              "duracao_s": round((agora() - inicio).total_seconds()),
              "coleta": {k: v for k, v in res_coleta.items() if k != "falhas"} | {
                  "novos": len(novos), "descartes_filtro": sum(1 for d in descartes if d["etapa"] == "filtro")},
              "triagem": res_tri, "avisos": avisos}
    publica.gravar_descartes(descartes[n_descartes_gravados:])
    gravar_json(publica.ARQ_PENDENTES, [{k: v for k, v in p.items() if k not in ("texto", "url")} for p in pendentes]
                if not args.sem_claude else pendentes_ant)
    if not args.sem_claude or args.registrar:
        filtro.registrar_vistos(vistos, itens)
    painel = publica.gravar_tudo(eventos, estado, tri.custo if tri else None)
    print(f"triagem: {res_tri}")
    print(f"página: {painel['contagem']} | avisos: {len(avisos)}")
    for a in avisos:
        print("  aviso:", a)
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sem-claude", action="store_true", help="não chama a API; só mede o volume")
    p.add_argument("--registrar", action="store_true", help="com --sem-claude: marca as notícias como vistas")
    p.add_argument("--limite", type=int, default=0, help="máximo de notícias a triar nesta rodada")
    p.add_argument("--teste", action="store_true",
                   help="rodada de teste: o gasto é somado à parte e não conta para os tetos diário e mensal")
    p.add_argument("--forcar", action="store_true", help="roda mesmo fora do horário configurado")
    p.add_argument("--horas", type=int, default=0, help="janela da busca, em horas")
    return rodar(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
