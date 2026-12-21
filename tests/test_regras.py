"""Testes das travas de código: trecho literal, escalada de gravidade, localização e filtro."""

import types
import unittest
from unittest import mock

from clipping import geo, triagem
from clipping.config import ler_yaml, sem_acento
from clipping.triagem import evidencia_confere, gravidade_por_regra

TEXTO = ("A Defesa Civil de Além Paraíba informou nesta quinta-feira que o rio Paraíba do Sul atingiu "
         "4,20 metros, acima da cota de alerta. Cerca de 300 pessoas estão desalojadas, segundo a prefeitura.")


def _ind(**k):
    base = {"mortes": 0, "desaparecidos": 0, "desabrigados_ou_desalojados": 0, "decreto": "nenhum",
            "rompimento_de_barragem": False, "risco_de_rompimento": False, "evacuacao": False,
            "cota": "nao_informada", "abastecimento_interrompido": False, "alerta": "nenhum"}
    return {"gravidade": k.pop("gravidade", 2), "fato_ocorrido": k.pop("fato_ocorrido", True),
            "indicadores": {**base, **k}}


class Evidencia(unittest.TestCase):
    def test_trecho_literal_confere(self):
        self.assertTrue(evidencia_confere("Cerca de 300 pessoas estão desalojadas, segundo a prefeitura.", TEXTO))

    def test_diferenca_de_aspas_e_espacos_confere(self):
        self.assertTrue(evidencia_confere("o rio Paraíba do Sul atingiu  4,20 metros,  acima da cota de alerta", TEXTO))

    def test_trecho_inventado_e_barrado(self):
        self.assertFalse(evidencia_confere("A barragem se rompeu e deixou dezenas de mortos na cidade.", TEXTO))

    def test_parafrase_e_barrada(self):
        self.assertFalse(evidencia_confere("Trezentos moradores ficaram sem casa depois da enchente do rio.", TEXTO))

    def test_trecho_curto_demais_e_barrado(self):
        self.assertFalse(evidencia_confere("cota de alerta", TEXTO))

    def test_sem_texto_e_barrado(self):
        self.assertFalse(evidencia_confere("Cerca de 300 pessoas estão desalojadas", ""))


class Regra(unittest.TestCase):
    def test_morte_vale_5(self):
        self.assertEqual(gravidade_por_regra(_ind(mortes=1)), 5)

    def test_rompimento_e_calamidade_valem_5(self):
        self.assertEqual(gravidade_por_regra(_ind(rompimento_de_barragem=True)), 5)
        self.assertEqual(gravidade_por_regra(_ind(decreto="calamidade_publica")), 5)

    def test_emergencia_e_desalojados_valem_4(self):
        self.assertEqual(gravidade_por_regra(_ind(decreto="situacao_de_emergencia")), 4)
        self.assertEqual(gravidade_por_regra(_ind(desabrigados_ou_desalojados=300)), 4)

    def test_alerta_vale_3(self):
        self.assertEqual(gravidade_por_regra(_ind(cota="alerta")), 3)

    def test_com_fato_ocorrido_a_regra_nao_abaixa(self):
        self.assertEqual(gravidade_por_regra(_ind(gravidade=4)), 4)

    def test_aviso_de_chuva_sem_fato_fica_em_acompanhamento(self):
        aviso = _ind(gravidade=3, fato_ocorrido=False, alerta="aviso_meteorologico")
        self.assertEqual(gravidade_por_regra(aviso), 2)

    def test_alerta_de_risco_localizado_vale_3_mesmo_sem_fato(self):
        self.assertEqual(gravidade_por_regra(_ind(fato_ocorrido=False, alerta="risco_localizado")), 3)

    def test_decreto_sem_fato_descrito_continua_grave(self):
        self.assertEqual(gravidade_por_regra(_ind(fato_ocorrido=False, decreto="situacao_de_emergencia")), 4)


class Localizacao(unittest.TestCase):
    def test_homonimos_caem_na_uf_certa(self):
        rs, pi = geo.localizar("Bom Jesus", "RS"), geo.localizar("Bom Jesus", "PI")
        self.assertEqual((rs["cod_ibge"], pi["cod_ibge"]), ("4302303", "2201903"))
        self.assertLess(rs["lat"], -27)
        self.assertGreater(pi["lat"], -10)

    def test_acento_apostrofo_e_caixa(self):
        self.assertEqual(geo.localizar("alta floresta d'oeste", "ro")["cod_ibge"], "1100015")
        self.assertEqual(geo.localizar("ALEM PARAIBA", "MG")["municipio"], "Além Paraíba")

    def test_municipio_desconhecido_fica_no_centro_da_uf(self):
        r = geo.localizar("Vale do Taquari", "RS")
        self.assertEqual(r["localizacao"], "aproximada (UF)")
        self.assertIsNone(r["cod_ibge"])
        self.assertTrue(-34 < r["lat"] < -27 and -58 < r["lon"] < -49)

    def test_sem_uf_nao_inventa_ponto(self):
        r = geo.localizar("Bom Jesus", "")
        self.assertIsNone(r["lat"])
        self.assertEqual(r["localizacao"], "sem localização")

    def test_todo_municipio_fica_dentro_do_brasil(self):
        _, por_cod, _ = geo._tabelas()
        self.assertEqual(len(por_cod), 5570)
        for m in por_cod.values():
            self.assertTrue(-34.5 < m["lat"] < 5.5 and -74.5 < m["lon"] < -28.5, m)


class Texto(unittest.TestCase):
    def test_sem_acento(self):
        self.assertEqual(sem_acento("  Inundação   em SÃO Paulo "), "inundacao em sao paulo")


class Cache(unittest.TestCase):
    """Instrução fixa guardada por 1 hora: o pedido leva a duração e a conta usa o preço de cada escrita."""

    def test_preco_da_escrita_de_1_hora_e_de_5_minutos(self):
        with mock.patch.object(triagem, "ler_json", lambda *a: {"dias": {}}):
            c = triagem.Custo(ler_yaml("modelos.yml"))
        uso = types.SimpleNamespace(input_tokens=0, output_tokens=0, cache_read_input_tokens=1_000_000,
                                    cache_creation_input_tokens=3_000_000,
                                    cache_creation=types.SimpleNamespace(ephemeral_1h_input_tokens=1_000_000,
                                                                         ephemeral_5m_input_tokens=2_000_000))
        c.somar("claude-sonnet-5-5", uso)
        self.assertAlmostEqual(c.rodada["usd"], 0.10 + 2 * 2.50 + 4.00)

    def test_pedido_leva_a_duracao_do_cache(self):
        pedidos = []

        def criar(**kw):
            pedidos.append(kw)
            uso = types.SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                                        cache_creation_input_tokens=0)
            return types.SimpleNamespace(model=kw["model"], usage=uso, stop_reason="end_turn",
                                         content=[types.SimpleNamespace(type="text", text="{}")])

        cliente = types.SimpleNamespace(messages=types.SimpleNamespace(create=criar))
        triagem.Triagem(cliente, teste=True)._chamar("passo2_texto", "papel", "texto", {}, 100)
        self.assertEqual(pedidos[0]["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"})


if __name__ == "__main__":
    unittest.main()
