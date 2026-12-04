"""Avisos das rodadas que ainda não foram mostrados ao Diego (eles não aparecem na página, por decisão dele).

Lê data/rodada_local.log, lista as rodadas desde a última consulta e imprime só o que é problema:
avisos da rodada (busca recusada, teto de custo, falha da API), erros do executor e rodada que não aconteceu
no horário (7h às 23h30, de meia em meia hora). Sem nada a relatar, imprime "sem avisos".

Uso: .venv\\Scripts\\python.exe scripts\\avisos.py
Guarda o ponto da última leitura em data/.avisos_lidos (fora do git).
"""

import datetime as dt
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
LOG = RAIZ / "data" / "rodada_local.log"
LIDOS = RAIZ / "data" / ".avisos_lidos"
CABECALHO = re.compile(r"^==== (\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}) ====$")


def rodadas() -> list[tuple[dt.datetime, list[str]]]:
    blocos: list[tuple[dt.datetime, list[str]]] = []
    for linha in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        m = CABECALHO.match(linha)
        if m:
            blocos.append((dt.datetime.strptime(m.group(1), "%d/%m/%Y %H:%M:%S"), []))
        elif blocos:
            blocos[-1][1].append(linha)
    return blocos


def problemas(linhas: list[str]) -> list[str]:
    achados = [l.strip()[len("aviso:"):].strip() for l in linhas if l.strip().startswith("aviso:")]
    achados += [l.strip() for l in linhas if re.match(r"\s*(ERRO|Traceback|fatal:|error:)", l)]
    if not any(l.startswith("página:") or l.startswith("fora do horário") for l in linhas):
        achados.append("a rodada não chegou ao fim (sem a linha 'página:' no registro)")
    return achados


def rodadas_faltando(desde: dt.datetime, ate: dt.datetime, feitas: list[dt.datetime]) -> list[str]:
    """Horários de 7h às 23h30 sem rodada iniciada em até 15 minutos."""
    faltas, t = [], desde.replace(minute=0 if desde.minute < 30 else 30, second=0, microsecond=0)
    while t <= ate - dt.timedelta(minutes=15):
        if t > desde and 7 <= t.hour <= 23 and not any(t <= f < t + dt.timedelta(minutes=15) for f in feitas):
            faltas.append(t.strftime("%d/%m %H:%M"))
        t += dt.timedelta(minutes=30)
    return faltas


def main() -> int:
    agora = dt.datetime.now()
    todas = rodadas()
    try:
        ultimo = dt.datetime.fromisoformat(LIDOS.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError):
        ultimo = agora - dt.timedelta(hours=1)
    novas = [(t, l) for t, l in todas if t > ultimo]
    # A rodada em andamento (sem 'página:' e com menos de 15 min) fica para a próxima consulta.
    concluidas = [(t, l) for t, l in novas if any(x.startswith(("página:", "fora do horário")) for x in l)
                  or agora - t > dt.timedelta(minutes=15)]
    saida = []
    for t, l in concluidas:
        for p in problemas(l):
            saida.append(f"{t:%d/%m %H:%M} | {p}")
    for h in rodadas_faltando(ultimo, agora, [t for t, _ in todas]):
        saida.append(f"{h} | rodada não iniciada (computador desligado, em suspensão ou tarefa parada)")
    print("\n".join(saida) if saida else "sem avisos")
    if concluidas:
        LIDOS.write_text(concluidas[-1][0].isoformat(), encoding="utf-8")
    elif not novas:
        LIDOS.write_text(max(ultimo, agora - dt.timedelta(minutes=15)).isoformat(timespec="seconds"), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
