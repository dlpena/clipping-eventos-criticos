"""Localização de um evento pela tabela do IBGE. O modelo dá apenas nomes; a coordenada vem da tabela.

config/municipios_ibge.csv traz o centroide do território de cada município (não a sede). Município e UF
encontrados: ponto do município, localizacao "município". Só a UF: centroide da UF (média dos centroides dos
seus municípios), localizacao "aproximada (UF)". Sem UF válida: sem ponto.
"""

import csv
import functools

from .config import CONFIG, sem_acento

UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE",
       "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}


def _chave(nome: str) -> str:
    return sem_acento(nome).replace("'", "").replace("-", " ").replace("  ", " ")


@functools.lru_cache(maxsize=1)
def _tabelas():
    por_nome_uf, por_cod, soma_uf = {}, {}, {}
    with open(CONFIG / "municipios_ibge.csv", encoding="utf-8", newline="") as f:
        linhas = (l for l in f if not l.startswith("#"))
        for r in csv.DictReader(linhas):
            lat, lon = float(r["lat"]), float(r["lon"])
            reg = {"cod_ibge": r["cod_ibge"], "municipio": r["nome"], "uf": r["uf"], "lat": lat, "lon": lon}
            por_nome_uf[(_chave(r["nome"]), r["uf"])] = reg
            por_cod[r["cod_ibge"]] = reg
            s = soma_uf.setdefault(r["uf"], [0.0, 0.0, 0])
            s[0] += lat; s[1] += lon; s[2] += 1
    centro_uf = {uf: (round(s[0] / s[2], 4), round(s[1] / s[2], 4)) for uf, s in soma_uf.items()}
    return por_nome_uf, por_cod, centro_uf


def por_codigo(cod_ibge) -> dict | None:
    return _tabelas()[1].get(str(cod_ibge))


def localizar(municipio: str, uf: str) -> dict:
    """Devolve cod_ibge, municipio, uf, lat, lon e localizacao. Nunca inventa: sem UF válida, sem ponto."""
    por_nome_uf, _, centro_uf = _tabelas()
    uf = (uf or "").strip().upper()
    vazio = {"cod_ibge": None, "municipio": (municipio or "").strip() or None, "uf": None, "lat": None,
             "lon": None, "localizacao": "sem localização"}
    if uf not in UFS:
        return vazio
    reg = por_nome_uf.get((_chave(municipio or ""), uf))
    if reg:
        return {**reg, "localizacao": "município"}
    lat, lon = centro_uf[uf]
    return {**vazio, "uf": uf, "lat": lat, "lon": lon, "localizacao": "aproximada (UF)"}
