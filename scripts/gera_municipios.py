"""Gera config/municipios_ibge.csv com código, nome, UF e centroide de cada município.

Fonte: API de dados do IBGE (servicodados.ibge.gov.br).
  - nomes e UF: /api/v1/localidades/municipios
  - centroide do polígono municipal: /api/v3/malhas/estados/<UF>/metadados?intrarregiao=municipio
O ponto é o centroide do território do município, e não a sede. Rode de novo se o IBGE criar município.

Uso: python scripts/gera_municipios.py
"""

import csv
import datetime as dt
import sys
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "config" / "municipios_ibge.csv"
API = "https://servicodados.ibge.gov.br/api"


def main() -> int:
    munis = requests.get(f"{API}/v1/localidades/municipios", timeout=120).json()
    nomes = {}
    for m in munis:
        micro = m.get("microrregiao") or {}
        uf = ((micro.get("mesorregiao") or {}).get("UF") or {}).get("sigla")
        if not uf:  # municípios novos vêm sem microrregião; a UF está em regiao-imediata
            imediata = m.get("regiao-imediata") or {}
            uf = ((imediata.get("regiao-intermediaria") or {}).get("UF") or {}).get("sigla")
        nomes[str(m["id"])] = (m["nome"], uf)
    ufs = sorted({uf for _, uf in nomes.values() if uf})
    linhas = []
    for uf in ufs:
        meta = requests.get(f"{API}/v3/malhas/estados/{uf}/metadados", params={"intrarregiao": "municipio"},
                            timeout=120).json()
        for m in meta:
            cod = str(m["id"])
            if cod not in nomes:
                continue
            c = m["centroide"]
            linhas.append([cod, nomes[cod][0], nomes[cod][1], f'{c["latitude"]:.4f}', f'{c["longitude"]:.4f}'])
        print(uf, len(meta), file=sys.stderr)
    linhas.sort()
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8", newline="") as f:
        f.write(f"# Fonte: IBGE, API de localidades e de malhas (centroide do município). "
                f"Gerado em {dt.date.today().isoformat()} por scripts/gera_municipios.py\n")
        w = csv.writer(f)
        w.writerow(["cod_ibge", "nome", "uf", "lat", "lon"])
        w.writerows(linhas)
    print(f"{len(linhas)} municípios de {len(nomes)} nomes em {SAIDA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
