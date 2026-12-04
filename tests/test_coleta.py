"""Coleta: falhas de conexão com o Google Notícias não podem martelar a busca nem deixar buraco na cobertura."""

import datetime as dt
import unittest
from unittest import mock

import requests

from clipping import coleta
from clipping.config import agora

TERMOS = [{"termo": f"termo {i}", "secao": "desastres"} for i in range(10)]


class TestColeta(unittest.TestCase):
    def setUp(self):
        for alvo in ("PAUSA_S", "ESPERA_CONEXAO_S", "ESPERA_429_S"):
            p = mock.patch.object(coleta, alvo, 0)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(coleta, "termos_ativos", lambda: TERMOS)
        p.start()
        self.addCleanup(p.stop)

    def test_para_depois_de_tres_falhas_seguidas(self):
        chamadas = []

        def recusa(url, **k):
            chamadas.append(url)
            raise requests.ConnectionError("Max retries exceeded")

        with mock.patch.object(coleta.requests, "get", recusa):
            itens, resumo = coleta.coletar(2)
        self.assertEqual(len(chamadas), 6)  # 3 termos, cada um com a nova tentativa
        self.assertEqual(len(resumo["falhas"]), 10)
        self.assertFalse(resumo["completa"])
        self.assertEqual(itens, [])

    def test_falha_isolada_nao_interrompe(self):
        resposta = mock.Mock(status_code=200, content=b"<rss><channel></channel></rss>")
        resposta.raise_for_status = lambda: None
        n = {"i": 0}

        def ora_falha(url, **k):
            n["i"] += 1
            if n["i"] in (3, 4):  # o terceiro termo falha nas duas tentativas
                raise requests.ConnectionError("reset")
            return resposta

        with mock.patch.object(coleta.requests, "get", ora_falha):
            _, resumo = coleta.coletar(2)
        self.assertEqual(resumo["buscas"], 9)
        self.assertEqual(len(resumo["falhas"]), 1)
        self.assertFalse(resumo["completa"])

    def test_janela_conta_desde_a_ultima_coleta_completa(self):
        ha_duas_horas_e_meia = (agora() - dt.timedelta(hours=2.5)).isoformat()
        self.assertEqual(coleta.janela_horas(ha_duas_horas_e_meia), 4)


if __name__ == "__main__":
    unittest.main()
