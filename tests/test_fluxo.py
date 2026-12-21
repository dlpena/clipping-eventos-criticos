"""Rodada completa com a API, e a busca simuladas: confere as travas e o incremental."""

import argparse
import datetime as dt
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from clipping import ana, caso, coleta, config, filtro, main, publica, texto, triagem
from clipping.config import agora

TEXTO_CHEIA = ("A prefeitura de Além Paraíba decretou situação de emergência nesta quinta-feira depois que o rio "
               "Paraíba do Sul subiu quatro metros. Cerca de 300 pessoas estão desalojadas, segundo a Defesa Civil. "
               "As aulas foram suspensas e equipes atuam na retirada de moradores das áreas ribeirinhas. " * 2)
TEXTO_RETRO = ("Sete anos depois do rompimento da barragem em Brumadinho, famílias cobram a reparação. "
               "O ato reuniu atingidos na praça central e lembrou as vítimas da tragédia de 2019. " * 3)

IND0 = {"mortes": 0, "desaparecidos": 0, "desabrigados_ou_desalojados": 0, "decreto": "nenhum",
        "rompimento_de_barragem": False, "risco_de_rompimento": False, "evacuacao": False,
        "cota": "nao_informada", "abastecimento_interrompido": False, "alerta": "nenhum"}


def _extr(**k):
    base = {"e_evento": True, "fato_ocorrido": True, "duvida": "", "motivo_descarte": "", "secao": "agua_barragens",
            "tipo_evento": "cheia_inundacao", "municipio": "Além Paraíba", "uf": "MG",
            "corpo_hidrico": "rio Paraíba do Sul", "data_evento": "", "indicadores": dict(IND0),
            "gravidade": 3, "urgencia": "imediata", "resumo": "Rio sobe e desaloja moradores.",
            "evidencia": "Cerca de 300 pessoas estão desalojadas, segundo a Defesa Civil."}
    base.update(k)
    return base


class ClienteFalso:
    """Imita client.messages.create: responde conforme o passo (reconhecido pelo texto do system)."""

    def __init__(self, passo2: dict, passo3: dict):
        self.passo2, self.passo3, self.chamadas = passo2, passo3, []
        self.lotes, self.lote_trava, self.lote_perde = [], False, set()
        lote = types.SimpleNamespace(create=self._lote_criar, retrieve=self._lote_ver, cancel=self._lote_cancelar,
                                     results=lambda _id: self.resultados)
        self.messages = types.SimpleNamespace(create=self._create, batches=lote)
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self._create))

    # Lote falso: termina na hora. lote_trava: só termina ao ser cancelado, sem resultado.
    # lote_perde: ids (pela ordem no lote) que voltam com erro.
    def _lote_criar(self, requests):
        self.lotes.append([r["custom_id"] for r in requests])
        self.resultados = []
        for n, r in enumerate(requests):
            if self.lote_trava or n in self.lote_perde:
                res = types.SimpleNamespace(type="canceled" if self.lote_trava else "errored")
            else:
                res = types.SimpleNamespace(type="succeeded", message=self._create(**r["params"]))
            self.resultados.append(types.SimpleNamespace(custom_id=r["custom_id"], result=res))
        return types.SimpleNamespace(id="l1", processing_status="in_progress" if self.lote_trava else "ended")

    def _lote_ver(self, _id):
        return types.SimpleNamespace(id="l1", processing_status="in_progress")

    def _lote_cancelar(self, _id):
        self.cancelado = True
        return types.SimpleNamespace(id="l1", processing_status="ended")

    def _create(self, **kw):
        sistema, usuario = kw["system"][0]["text"], kw["messages"][0]["content"]
        if "primeira peneira" in sistema:
            passo, n = "passo1", usuario.count("\n") - 2
            corpo = {"itens": [{"n": i, "segue": "futebol" not in linha.lower(), "motivo": "outro assunto"}
                               for i, linha in enumerate(usuario.split("\n")[2:-1], 1)]}
        elif "ANA na mídia" in sistema:
            passo = "ana"
            titulos = [x.split("\n")[0] for x in usuario.split("Título: ")[1:]]
            corpo = {"itens": [{"n": i, "entra": "ANA" in x, "resumo": "A ANA decidiu.", "motivo": "de passagem"}
                               for i, x in enumerate(titulos, 1)]}
        elif "acompanha um único desastre" in sistema:
            passo = "caso"
            titulos = [x.split("\n")[0] for x in usuario.split("Título: ")[1:]]
            corpo = {"itens": [{"n": i, "entra": "Lajinha" in x, "resumo": "A prefeitura decretou emergência.",
                                "motivo": "outro assunto"} for i, x in enumerate(titulos, 1)]}
        elif "extrair os fatos" in sistema:
            passo = "passo2"
            chave = next(k for k in self.passo2 if k in usuario)
            corpo = self.passo2[chave]
        else:  # uma resposta fixa, ou uma lista de respostas consumida na ordem das chamadas
            passo = "passo3"
            corpo = self.passo3.pop(0) if isinstance(self.passo3, list) else self.passo3
            self.usuario_passo3 = usuario
        self.chamadas.append((passo, kw["model"]))
        uso = types.SimpleNamespace(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0,
                                    cache_creation_input_tokens=0)
        return types.SimpleNamespace(model=kw["model"], usage=uso, stop_reason="end_turn",
                                     content=[types.SimpleNamespace(type="text", text=json.dumps(corpo))])


CASO = {"nome": "Lajinha (MG)", "descricao": "derramamento em Lajinha.", "desde": agora().date().isoformat(),
        "termos": ["Lajinha"], "palavras": ["Lajinha", "Manhua[cç]u"], "sites_oficiais": ["gov.br"],
        "sai_apos_dias_sem_noticia": 7}

NAO_E_EVENTO = {"": _extr(e_evento=False, motivo_descarte="não relata evento")}  # passo 2 para qualquer notícia

SIM = {"publicar": True, "motivo": "", "mesmo_evento_que": 0, "gravidade": 4, "urgencia": "imediata",
       "titulo": "T", "resumo": "R"}


def _item(titulo, veiculo, n):
    return {"titulo": titulo, "link_google": f"https://news.google.com/rss/articles/{n}", "veiculo": veiculo,
            "site": f"https://{veiculo.lower().replace(' ', '')}.com.br", "publicado_rss": agora().isoformat(),
            "trecho": titulo, "termos": ["enchente rio"], "secao_termo": "agua_barragens",
            "visto_em": agora().isoformat(timespec="seconds")}


class Fluxo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        remendos = [
            mock.patch.object(publica, "ARQ_EVENTOS", d / "eventos.json"),
            mock.patch.object(publica, "ARQ_DESCARTES", d / "descartes.json"),
            mock.patch.object(publica, "ARQ_ESTADO", d / "estado.json"),
            mock.patch.object(publica, "ARQ_PENDENTES", d / "pendentes.json"),
            mock.patch.object(publica, "ARQ_PAINEL", d / "painel.json"),
            mock.patch.object(publica, "DADOS", d),
            mock.patch.object(filtro, "ARQ_VISTOS", d / "vistos.json"),
            mock.patch.object(triagem, "ARQ_CUSTO", d / "custo.json"),
            mock.patch.object(ana, "ARQ_ANA", d / "ana.json"),
            mock.patch.object(caso, "ARQ_CASO", d / "caso.json"),
            mock.patch.object(caso, "configuracao", lambda: dict(CASO)),
            mock.patch.object(texto, "completar", self._completar),
            mock.patch.object(texto, "baixar_texto", lambda url: TEXTO_CHEIA),
        ]
        for r in remendos:
            r.start()
            self.addCleanup(r.stop)
        self.addCleanup(self.tmp.cleanup)
        self.d = d
        self.args = argparse.Namespace(sem_claude=False, registrar=False, limite=0, forcar=True, horas=2, teste=False)

    @staticmethod
    def _completar(it):
        it["url"] = "https://exemplo.com.br/" + it["link_google"][-1]
        it["texto"] = TEXTO_RETRO if "Brumadinho" in it["titulo"] else TEXTO_CHEIA
        return it

    def _rodar(self, itens, cliente):
        with mock.patch.object(coleta, "coletar", lambda horas: (itens, {"buscas": 1, "falhas": [], "itens_unicos": len(itens)})), \
             mock.patch.object(triagem.anthropic, "Anthropic", lambda: cliente):
            self.assertEqual(main.rodar(self.args), 0)
        return json.loads((self.d / "painel.json").read_text(encoding="utf-8"))

    def test_publica_evento_real_e_barra_o_resto(self):
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1),
                 _item("Além Paraíba decreta emergência por cheia", "Jornal B", 2),
                 _item("Sete anos depois, Brumadinho cobra reparação", "Jornal C", 3),
                 _item("Futebol: time vence na rodada", "Jornal D", 4)]
        cliente = ClienteFalso(
            passo2={"Rio sobe": _extr(indicadores={**IND0, "desabrigados_ou_desalojados": 300}),
                    "decreta emergência": _extr(indicadores={**IND0, "decreto": "situacao_de_emergencia"}),
                    "Brumadinho": _extr(e_evento=False, motivo_descarte="retrospectiva de 2019")},
            passo3={"publicar": True, "motivo": "evento em curso", "gravidade": 4, "urgencia": "imediata",
                    "titulo": "Cheia do Paraíba do Sul desaloja 300 em Além Paraíba (MG)", "resumo": "Resumo."})
        painel = self._rodar(itens, cliente)

        self.assertEqual(len(painel["eventos"]), 1, "duas notícias do mesmo evento viram um item")
        ev = painel["eventos"][0]
        self.assertEqual((ev["gravidade"], ev["cod_ibge"], ev["n_veiculos"], ev["fonte_unica"]), (4, "3101508", 2, False))
        self.assertEqual(ev["localizacao"], "município")
        passos = [p for p, _ in cliente.chamadas]
        self.assertEqual(passos.count("passo3"), 1, "o Sonnet é chamado uma vez por evento, não por notícia")
        self.assertEqual({m for p, m in cliente.chamadas if p == "passo3"}, {"claude-sonnet-5-5"})
        self.assertEqual({m for p, m in cliente.chamadas if p != "passo3"}, {"claude-haiku-5-5"})
        motivos = {d["etapa"] for d in json.loads((self.d / "descartes.json").read_text(encoding="utf-8"))}
        self.assertEqual(motivos, {"passo 1 (títulos)", "passo 2 (texto)"})

    def test_segunda_rodada_nao_reavalia_o_que_ja_foi_visto(self):
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        r2 = {"Rio sobe": _extr(indicadores={**IND0, "desabrigados_ou_desalojados": 300})}
        r3 = {"publicar": True, "motivo": "", "gravidade": 4, "urgencia": "imediata", "titulo": "T", "resumo": "R"}
        self._rodar(itens, ClienteFalso(r2, r3))
        cliente2 = ClienteFalso(r2, r3)
        mesmo_titulo_outro_link = _item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 9)
        painel = self._rodar(itens + [mesmo_titulo_outro_link], cliente2)
        self.assertEqual(cliente2.chamadas, [], "nenhuma chamada ao Claude para notícia já vista")
        self.assertEqual(len(painel["eventos"]), 1)

    def test_trecho_inventado_nao_e_publicado(self):
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        cliente = ClienteFalso(
            passo2={"Rio sobe": _extr(gravidade=5, evidencia="A barragem se rompeu e deixou dezenas de mortos na cidade.")},
            passo3={"publicar": True, "motivo": "", "gravidade": 5, "urgencia": "imediata", "titulo": "T", "resumo": "R"})
        painel = self._rodar(itens, cliente)
        self.assertEqual(painel["eventos"], [])
        self.assertNotIn("passo3", [p for p, _ in cliente.chamadas], "sem trecho conferido, nem chega ao Sonnet")

    def test_sonnet_barra_e_nada_e_publicado(self):
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        cliente = ClienteFalso(
            passo2={"Rio sobe": _extr(indicadores={**IND0, "desabrigados_ou_desalojados": 300})},
            passo3={"publicar": False, "motivo": "texto fala de evento de 2024", "gravidade": 1,
                    "urgencia": "acompanhamento", "titulo": "", "resumo": ""})
        painel = self._rodar(itens, cliente)
        self.assertEqual(painel["eventos"], [])
        descartes = json.loads((self.d / "descartes.json").read_text(encoding="utf-8"))
        self.assertEqual(descartes[-1]["etapa"], "passo 3 (confirmação)")

    def test_aviso_de_chuva_sem_fato_nao_e_publicado_nem_vai_ao_sonnet(self):
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        cliente = ClienteFalso(
            passo2={"Rio sobe": _extr(fato_ocorrido=False, tipo_evento="alerta_oficial", gravidade=3,
                                      indicadores={**IND0, "alerta": "aviso_meteorologico"})},
            passo3=SIM)
        painel = self._rodar(itens, cliente)
        self.assertEqual(painel["eventos"], [])
        self.assertEqual(painel["contagem"]["em_acompanhamento"], 1)
        self.assertNotIn("passo3", [p for p, _ in cliente.chamadas])

    def test_mesmo_evento_em_municipios_vizinhos_vira_um_item(self):
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1),
                 _item("Temporal alaga Volta Grande e desaloja famílias", "Jornal B", 2)]
        desal = {**IND0, "desabrigados_ou_desalojados": 300}
        cliente = ClienteFalso(
            passo2={"Rio sobe": _extr(indicadores=desal),
                    "Volta Grande": _extr(municipio="Volta Grande", indicadores=desal)},
            passo3=[{**SIM, "mesmo_evento_que": 0}, {**SIM, "mesmo_evento_que": 1}])
        painel = self._rodar(itens, cliente)
        self.assertEqual(len(painel["eventos"]), 1)
        ev = painel["eventos"][0]
        self.assertEqual((ev["municipio"], ev["n_veiculos"], ev["outros_locais"]), ("Além Paraíba", 2, ["Volta Grande"]))
        self.assertIn("1. T | Além Paraíba", cliente.usuario_passo3, "o Sonnet recebe a lista de eventos do estado")

        # rodada seguinte: outra notícia de Volta Grande entra no evento já publicado, sem chamar o Sonnet
        cliente2 = ClienteFalso(passo2={"Volta Grande": _extr(municipio="Volta Grande", indicadores=desal)}, passo3=[])
        painel = self._rodar([_item("Volta Grande segue com famílias desalojadas", "Jornal C", 3)], cliente2)
        self.assertEqual(len(painel["eventos"]), 1)
        self.assertEqual(painel["eventos"][0]["n_veiculos"], 3)
        self.assertNotIn("passo3", [p for p, _ in cliente2.chamadas])

    def test_sonnet_nega_por_ser_repetido_e_mesmo_assim_a_fonte_e_juntada(self):
        # caso real de 03/12/2026: o Sonnet respondeu publicar=falso com o motivo "é o mesmo evento nº 1"
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1),
                 _item("Temporal alaga Volta Grande e desaloja famílias", "Jornal B", 2)]
        desal = {**IND0, "desabrigados_ou_desalojados": 300}
        cliente = ClienteFalso(
            passo2={"Rio sobe": _extr(indicadores=desal), "Volta Grande": _extr(municipio="Volta Grande", indicadores=desal)},
            passo3=[SIM, {**SIM, "publicar": False, "motivo": "é o mesmo evento nº 1", "mesmo_evento_que": 1, "gravidade": 5}])
        painel = self._rodar(itens, cliente)
        self.assertEqual(len(painel["eventos"]), 1)
        self.assertEqual((painel["eventos"][0]["n_veiculos"], painel["eventos"][0]["gravidade"]), (2, 4))

    def test_evento_rebaixado_pelo_sonnet_nao_volta_a_ele_com_a_mesma_gravidade(self):
        desal = {**IND0, "desabrigados_ou_desalojados": 300}  # a regra dá 4
        r2 = {"Além Paraíba": _extr(indicadores=desal)}
        self._rodar([_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)],
                    ClienteFalso(r2, {**SIM, "gravidade": 3}))  # o Sonnet rebaixa para 3

        cliente2 = ClienteFalso(r2, [])
        painel = self._rodar([_item("Além Paraíba segue com 300 desalojados", "Jornal B", 2)], cliente2)
        self.assertNotIn("passo3", [p for p, _ in cliente2.chamadas], "mesma gravidade já julgada: sem Sonnet")
        self.assertEqual((painel["eventos"][0]["gravidade"], painel["eventos"][0]["n_veiculos"]), (3, 2))

        cliente3 = ClienteFalso({"Além Paraíba": _extr(indicadores={**desal, "mortes": 2})}, [{**SIM, "gravidade": 5}])
        painel = self._rodar([_item("Cheia deixa dois mortos em Além Paraíba", "Jornal C", 3)], cliente3)
        self.assertEqual([p for p, _ in cliente3.chamadas].count("passo3"), 1, "gravidade nova: volta ao Sonnet")
        self.assertEqual(painel["eventos"][0]["gravidade"], 5)

    def test_rodada_derrubada_no_meio_guarda_o_que_ja_foi_pago(self):
        # caso real de 09/12/2026: rodadas encerradas pelo tempo-limite perdiam tudo, inclusive o registro do custo
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1),
                 _item("Temporal alaga Volta Grande e desaloja famílias", "Jornal B", 2)]
        desal = {**IND0, "desabrigados_ou_desalojados": 300}
        r2 = {"Rio sobe": _extr(indicadores=desal),
              "Volta Grande": _extr(municipio="Volta Grande", tipo_evento="deslizamento", indicadores=desal)}

        class Derrubada(Exception):
            pass

        cliente = ClienteFalso(r2, SIM)
        original = cliente._create

        def cai_na_segunda_leitura(**kw):
            if "extrair os fatos" in kw["system"][0]["text"] and "Volta Grande" in kw["messages"][0]["content"]:
                raise Derrubada()
            return original(**kw)

        cliente.messages.create = cai_na_segunda_leitura
        with self.assertRaises(Derrubada):
            self._rodar(itens, cliente)

        custo = json.loads((self.d / "custo.json").read_text(encoding="utf-8"))["dias"][agora().date().isoformat()]
        self.assertEqual(custo["chamadas"], 2, "o passo 1 e a primeira leitura ficam no registro de custo")
        pendentes = json.loads((self.d / "pendentes.json").read_text(encoding="utf-8"))
        self.assertEqual([p["titulo"] for p in pendentes], [itens[1]["titulo"]], "só a notícia interrompida fica")
        eventos = json.loads((self.d / "eventos.json").read_text(encoding="utf-8"))
        self.assertEqual(len(eventos), 1)
        self.assertTrue(eventos[0]["a_confirmar"], "a decisão que ficou para trás está marcada")

        # a rodada seguinte não paga de novo pela primeira notícia e termina o que faltou
        cliente2 = ClienteFalso(r2, [SIM, SIM])
        painel = self._rodar(itens, cliente2)
        lidas = [c for c in cliente2.chamadas if c[0] == "passo2"]
        self.assertEqual(len(lidas), 1, "só a notícia interrompida volta a ser lida")
        self.assertEqual([p for p, _ in cliente2.chamadas].count("passo3"), 2, "as duas decisões pendentes saem")
        self.assertEqual(len(painel["eventos"]), 2)
        eventos = json.loads((self.d / "eventos.json").read_text(encoding="utf-8"))
        self.assertFalse(any(e.get("a_confirmar") for e in eventos))

    def _tres_eventos(self):
        """Dois eventos em Minas e um no Rio, todos de gravidade 4."""
        desal = {**IND0, "desabrigados_ou_desalojados": 300}
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1),
                 _item("Temporal alaga Volta Grande e desaloja famílias", "Jornal B", 2),
                 _item("Cheia desaloja moradores em Itaperuna", "Jornal C", 3)]
        return itens, {"Rio sobe": _extr(indicadores=desal),
                       "Volta Grande": _extr(municipio="Volta Grande", indicadores=desal),
                       "Itaperuna": _extr(municipio="Itaperuna", uf="RJ", indicadores=desal)}

    def test_lote_leva_um_evento_por_estado_e_custa_a_metade(self):
        itens, r2 = self._tres_eventos()
        cliente = ClienteFalso(r2, dict(SIM))
        painel = self._rodar(itens, cliente)
        self.assertEqual([len(x) for x in cliente.lotes], [2, 1], "o segundo evento de MG espera o primeiro")
        self.assertIn("1. T | Além Paraíba", cliente.usuario_passo3, "e recebe a decisão dele na lista do estado")
        self.assertEqual(len(painel["eventos"]), 3)
        self.assertEqual(painel["rodada"]["triagem"]["fora_do_lote"], 0)
        dia = json.loads((self.d / "custo.json").read_text(encoding="utf-8"))["dias"][agora().date().isoformat()]
        self.assertAlmostEqual(dia["por_modelo"]["claude-sonnet-5-5"], 3 * (1000 * 2 + 200 * 10) / 1e6 / 2, 6)

    def test_evento_de_gravidade_5_nao_espera_o_lote(self):
        cliente = ClienteFalso({"Rio sobe": _extr(indicadores={**IND0, "mortes": 2})}, {**SIM, "gravidade": 5})
        painel = self._rodar([_item("Rio sobe e mata dois em Além Paraíba", "Jornal A", 1)], cliente)
        self.assertEqual((cliente.lotes, len(painel["eventos"])), ([], 1))

    def test_lote_que_demora_e_cancelado_e_a_decisao_sai_na_hora(self):
        itens, r2 = self._tres_eventos()
        cliente = ClienteFalso(r2, dict(SIM))
        cliente.lote_trava = True
        relogio = iter(range(0, 10**6, 200))
        with mock.patch.object(triagem.time, "sleep", lambda s: None), \
             mock.patch.object(triagem.time, "monotonic", lambda: next(relogio)):
            painel = self._rodar(itens, cliente)
        self.assertTrue(cliente.cancelado)
        self.assertEqual((len(painel["eventos"]), painel["rodada"]["triagem"]["fora_do_lote"]), (3, 3))

    def test_item_que_falha_no_lote_e_decidido_na_hora(self):
        itens, r2 = self._tres_eventos()
        cliente = ClienteFalso(r2, dict(SIM))
        cliente.lote_perde = {1}
        painel = self._rodar(itens, cliente)
        self.assertEqual(len(painel["eventos"]), 3)
        self.assertEqual(painel["rodada"]["triagem"]["fora_do_lote"], 1)

    def test_lote_recusado_pela_api_nao_derruba_a_rodada(self):
        itens, r2 = self._tres_eventos()
        cliente = ClienteFalso(r2, dict(SIM))

        def recusa(requests):
            raise triagem.anthropic.APIConnectionError(request=None)

        cliente.messages.batches.create = recusa
        painel = self._rodar(itens, cliente)
        self.assertEqual(len(painel["eventos"]), 3)
        self.assertTrue(any("lote falhou" in a for a in painel["rodada"]["avisos"]))

    def test_teto_de_custo_para_a_triagem_e_guarda_pendentes(self):
        (self.d / "custo.json").write_text(json.dumps(
            {"dias": {agora().date().isoformat(): {"usd": 99.0, "chamadas": 1, "por_modelo": {}}}}), encoding="utf-8")
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        cliente = ClienteFalso({}, {})
        painel = self._rodar(itens, cliente)
        self.assertEqual(cliente.chamadas, [])
        self.assertEqual(len(json.loads((self.d / "pendentes.json").read_text(encoding="utf-8"))), 1)
        self.assertTrue(any("teto" in a for a in painel["rodada"]["avisos"]))

    def test_rodada_de_teste_ignora_o_teto_e_soma_o_gasto_a_parte(self):
        hoje = agora().date().isoformat()
        (self.d / "custo.json").write_text(json.dumps(
            {"dias": {hoje: {"usd": 99.0, "chamadas": 1, "por_modelo": {}}}}), encoding="utf-8")
        self.args.teste = True
        itens = [_item("Rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        cliente = ClienteFalso({"Rio sobe": _extr(indicadores={**IND0, "desabrigados_ou_desalojados": 300})}, SIM)
        painel = self._rodar(itens, cliente)
        self.assertEqual(len(painel["eventos"]), 1)
        dia = json.loads((self.d / "custo.json").read_text(encoding="utf-8"))["dias"][hoje]
        self.assertEqual(dia["usd"], 99.0, "o gasto do produto não muda numa rodada de teste")
        self.assertGreater(dia["teste"]["usd"], 0)

    def _ana(self, titulo, veiculo, n, **k):
        return {**_item(titulo, veiculo, n), "termos": ['"Agência Nacional de Águas"'], **k}

    def test_ana_na_midia_fica_fora_dos_eventos_e_sem_site_do_governo(self):
        itens = [self._ana("ANA altera vazão do futebol", "Jornal A", 1),
                 self._ana("ANA altera vazão do futebol", "Jornal B", 2),
                 self._ana("Açude Tal, futebol e nível", "Jornal C", 3),
                 self._ana("ANA participa de congresso de futebol", "Governo Federal", 4, site="https://www.gov.br"),
                 self._ana("Concessionária de futebol é multada", "Jornal D", 5)]
        cliente = ClienteFalso({}, SIM)
        painel = self._rodar(itens, cliente)
        self.assertEqual(painel["eventos"], [], "notícia da ANA sem evento crítico não vira evento")
        self.assertEqual([i["titulo"] for i in painel["ana"]["itens"]], ["ANA altera vazão do futebol"])
        self.assertEqual([f["veiculo"] for f in painel["ana"]["itens"][0]["fontes"]], ["Jornal A", "Jornal B"])
        motivos = {d["titulo"]: d["motivo"] for d in json.loads((self.d / "descartes.json").read_text(encoding="utf-8"))
                   if d["etapa"] == ana.ETAPA}
        self.assertEqual(motivos["ANA participa de congresso de futebol"], "site do governo")
        self.assertIn("não citam a ANA", motivos["Concessionária de futebol é multada"])

        cliente2 = ClienteFalso({}, SIM)  # a rodada seguinte não paga de novo pela mesma notícia
        painel = self._rodar(itens, cliente2)
        self.assertEqual(cliente2.chamadas, [])
        self.assertEqual(len(painel["ana"]["itens"]), 1)

    def test_ana_na_midia_espera_o_teto_sem_perder_noticia(self):
        hoje = agora().date().isoformat()
        (self.d / "custo.json").write_text(json.dumps(
            {"dias": {hoje: {"usd": 99.0, "chamadas": 1, "por_modelo": {}}}}), encoding="utf-8")
        itens = [self._ana("ANA altera vazão do futebol", "Jornal A", 1)]
        painel = self._rodar(itens, ClienteFalso({}, SIM))
        self.assertEqual(painel["ana"]["itens"], [])
        (self.d / "custo.json").unlink()
        painel = self._rodar([], ClienteFalso({}, SIM))
        self.assertEqual(len(painel["ana"]["itens"]), 1)

    def test_noticia_da_ana_que_relata_evento_tambem_vai_para_os_eventos(self):
        itens = [self._ana("ANA alerta: rio sobe e desaloja 300 em Além Paraíba", "Jornal A", 1)]
        cliente = ClienteFalso({"rio sobe": _extr(indicadores={**IND0, "desabrigados_ou_desalojados": 300})}, dict(SIM))
        painel = self._rodar(itens, cliente)
        self.assertEqual((len(painel["eventos"]), len(painel["ana"]["itens"])), (1, 1))

    def _caso(self, titulo, veiculo, n, **k):
        return {**_item(titulo, veiculo, n), "termos": ["Lajinha"], **k}

    def test_caso_junta_imprensa_e_nota_oficial_e_barra_outro_assunto(self):
        itens = [self._caso("Prefeitura de Lajinha decreta emergência", "Jornal A", 1),
                 self._caso("Prefeitura de Lajinha decreta emergência", "Jornal B", 2),
                 self._caso("Nota da Defesa Civil sobre Lajinha e o futebol", "Defesa Civil MG", 3,
                            site="https://www.defesacivil.mg.gov.br"),
                 self._caso("Lajinha tem sol com nuvens", "Jornal C", 4, trecho="previsão"),
                 self._caso("Show na praça central", "Jornal D", 5, trecho="show")]
        texto_sem_caso = {"5"}
        def completar(it):
            self._completar(it)
            if it["link_google"][-1] in texto_sem_caso:
                it["texto"] = "Show de música na praça."
            return it
        with mock.patch.object(texto, "completar", completar):
            painel = self._rodar(itens, ClienteFalso(NAO_E_EVENTO, SIM))
        self.assertEqual(painel["eventos"], [], "notícia do caso sem evento crítico novo não vira evento")
        itens_caso = painel["caso"]["itens"]
        # O tempo de Lajinha entra porque o modelo falso aceita tudo que cita Lajinha; o show não chega ao modelo.
        self.assertEqual(len(itens_caso), 3, [i["titulo"] for i in itens_caso])
        decreto = next(i for i in itens_caso if i["titulo"].startswith("Prefeitura"))
        self.assertEqual([f["veiculo"] for f in decreto["fontes"]], ["Jornal A", "Jornal B"])
        self.assertFalse(decreto["oficial"])
        self.assertTrue(next(i for i in itens_caso if i["titulo"].startswith("Nota"))["oficial"],
                        "nota de site do governo entra, marcada como oficial")
        motivos = {d["titulo"]: d["motivo"] for d in json.loads((self.d / "descartes.json").read_text(encoding="utf-8"))
                   if d["etapa"] == caso.ETAPA}
        self.assertIn("não citam o caso", motivos["Show na praça central"])

    def test_caso_sai_da_pagina_depois_do_prazo_sem_noticia(self):
        antigo = {**CASO, "desde": (agora() - dt.timedelta(days=10)).date().isoformat()}
        with mock.patch.object(caso, "configuracao", lambda: antigo):
            painel = self._rodar([self._caso("Prefeitura de Lajinha decreta emergência", "Jornal A", 1)],
                                 ClienteFalso(NAO_E_EVENTO, SIM))
            self.assertIsNone(painel["caso"])
            self.assertNotIn("Lajinha", [t["termo"] for t in config.termos_ativos()])


if __name__ == "__main__":
    unittest.main()
