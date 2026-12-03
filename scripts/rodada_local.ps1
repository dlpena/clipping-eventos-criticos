# Rodada do clipping neste computador: busca os dados do GitHub, roda a triagem e envia o resultado.
# O envio dispara a publicação da página (workflow Clipping). Pode rodar atrasada ou repetida sem duplicar nada.
# Uso: powershell -ExecutionPolicy Bypass -File scripts\rodada_local.ps1 [argumentos de clipping.main]
$ErrorActionPreference = "Continue"
# Uma rodada por vez: se a anterior ainda estiver rodando, esta sai sem fazer nada.
$trava = New-Object System.Threading.Mutex($false, "Global\ClippingEventosCriticos")
if (-not $trava.WaitOne(0)) { exit 0 }
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$env:PYTHONIOENCODING = "utf-8"
$env:GIT_TERMINAL_PROMPT = "0"
$log = Join-Path $raiz "data\rodada_local.log"
"==== $(Get-Date -Format 'dd/MM/yyyy HH:mm:ss') ====" | Out-File -FilePath $log -Append -Encoding utf8
git pull --rebase --autostash origin main *>> $log
& "$raiz\.venv\Scripts\python.exe" -m clipping.main @args *>> $log
git add data site/dados *>> $log
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -m "Rodada $(Get-Date -Format 'dd/MM/yyyy HH:mm')" *>> $log
    git push origin main *>> $log
}
