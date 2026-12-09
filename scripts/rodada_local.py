"""Rodada do clipping neste computador, sem abrir janela: busca os dados do GitHub, roda a triagem e envia.

Feito para o Agendador de Tarefas chamar com pythonw.exe (o Python sem console). Os comandos filhos (git e a
própria rodada) também rodam sem janela. O envio dispara a publicação da página no GitHub. Pode rodar atrasada
ou repetida sem duplicar nada; se a rodada anterior ainda estiver em andamento, esta sai sem fazer nada.

Uso: .venv\\Scripts\\pythonw.exe scripts\\rodada_local.py [argumentos de clipping.main]
Registro: data\\rodada_local.log
"""

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
LOG = RAIZ / "data" / "rodada_local.log"
TRAVA = RAIZ / "data" / ".rodada.trava"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PYTHON = RAIZ / ".venv" / "Scripts" / "python.exe"
# Notícias triadas por rodada; o resto da fila fica pendente para a seguinte. Em 09/12/2026 a fila acumulada
# pelo teto de custo (cerca de 300 notícias, uns 18 s cada) estourou o tempo-limite de 25 minutos em todas as
# rodadas, que caíram sem gravar nada. Rodada normal tem de 10 a 30 notícias e não chega ao limite.
LIMITE_PADRAO = "40"


def registrar(texto: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(texto.rstrip() + "\n")


def rodar(*cmd: str) -> int:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "GIT_TERMINAL_PROMPT": "0"}
    r = subprocess.run(cmd, cwd=RAIZ, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=SEM_JANELA, timeout=1500)
    saida = (r.stdout + r.stderr).strip()
    if saida:
        registrar(saida)
    return r.returncode


def trava_livre() -> bool:
    """Uma rodada por vez. Trava com mais de 40 minutos é de uma rodada que caiu: é descartada."""
    try:
        idade = dt.datetime.now().timestamp() - TRAVA.stat().st_mtime
        if idade < 40 * 60:
            return False
        TRAVA.unlink()
    except FileNotFoundError:
        pass
    try:
        TRAVA.touch(exist_ok=False)
        return True
    except FileExistsError:
        return False


def main() -> int:
    if not trava_livre():
        return 0
    try:
        registrar(f"==== {dt.datetime.now():%d/%m/%Y %H:%M:%S} ====")
        rodar("git", "pull", "--rebase", "--autostash", "origin", "main")
        args = sys.argv[1:] if "--limite" in sys.argv else [*sys.argv[1:], "--limite", LIMITE_PADRAO]
        rodar(str(PYTHON), "-m", "clipping.main", *args)
        rodar("git", "add", "data", "site/dados")
        if rodar("git", "diff", "--cached", "--quiet") != 0:
            rodar("git", "commit", "-m", f"Rodada {dt.datetime.now():%d/%m/%Y %H:%M}")
            rodar("git", "push", "origin", "main")
        return 0
    except Exception as e:  # sem janela, o erro só aparece no registro
        registrar(f"ERRO: {type(e).__name__}: {e}")
        return 1
    finally:
        TRAVA.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
