# Instala o debulhar como skill do Claude Code no Windows: programas (winget), ambiente
# Python, whisper.cpp, modelo e um teste no fim. Pode rodar de novo (atualiza).
#   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
# Variáveis opcionais: DEBULHAR_DESTINO, DEBULHAR_SEM_MODELO=1, DEBULHAR_MODELO_URL,
# DEBULHAR_VERSAO (commit gravado em .versao), DEBULHAR_SEM_TESTE=1.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$Dest = if ($env:DEBULHAR_DESTINO) { $env:DEBULHAR_DESTINO } else { Join-Path $HOME ".claude\skills\debulhar" }
$ModeloUrl = if ($env:DEBULHAR_MODELO_URL) { $env:DEBULHAR_MODELO_URL } else { "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin" }
function Passo($t) { Write-Host "`n== $t" }
function Tem($c) {
  $g = Get-Command $c -ErrorAction SilentlyContinue
  # o "python" de WindowsApps é só um atalho para a Microsoft Store
  [bool]$g -and -not ($g.Source -like "*\WindowsApps\*")
}
function Recarrega-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

Passo "1/6 Programas: Git, Python, ffmpeg"
$pacotes = @(
  @{ cmd = "git";    id = "Git.Git";            choco = "git" },
  @{ cmd = "python"; id = "Python.Python.3.12"; choco = "python312" },
  @{ cmd = "ffmpeg"; id = "Gyan.FFmpeg";        choco = "ffmpeg" }
)
foreach ($p in $pacotes) {
  if (Tem $p.cmd) { Write-Host "ok $($p.cmd)"; continue }
  if (Tem "winget") {
    winget install --id $p.id -e --silent --accept-source-agreements --accept-package-agreements
  } elseif (Tem "choco") {
    choco install $p.choco -y --no-progress
  } else {
    throw "Falta $($p.cmd) e não há winget. Instale o 'Instalador de Aplicativo' pela Microsoft Store e rode de novo."
  }
  Recarrega-Path
  if (-not (Tem $p.cmd)) { throw "Instalei $($p.id), mas o terminal ainda não acha '$($p.cmd)'. Feche e abra o PowerShell e rode de novo." }
}
$py = (Get-Command python).Source
& $py -c "import sys; sys.exit(sys.version_info < (3, 9))"
if ($LASTEXITCODE -ne 0) { throw "Preciso de Python 3.9 ou mais novo ($py)." }

Passo "2/6 Skill em $Dest"
if ((Test-Path "$Dest\SKILL.md") -and -not (Test-Path "$Dest\.debulhar-repo")) {
  $antiga = "$Dest.antes-" + (Get-Date -Format "yyyyMMddHHmmss")
  Move-Item $Dest $antiga
  Write-Host "já havia outra skill debulhar: guardada em $antiga"
}
New-Item -ItemType Directory -Force $Dest | Out-Null
Copy-Item -Path (Join-Path $Aqui "skill\*") -Destination $Dest -Recurse -Force
Copy-Item -Path (Join-Path $Aqui "skill\.debulhar-repo") -Destination $Dest -Force
$versao = $env:DEBULHAR_VERSAO
if (-not $versao) { $versao = (& git -C $Aqui rev-parse HEAD 2>$null) }
if (-not $versao) { $versao = "desconhecida" }
Set-Content -Path (Join-Path $Dest ".versao") -Value $versao -NoNewline
Write-Host "ok"

Passo "3/6 Ambiente Python (opencv, numpy, pillow, yt-dlp)"
$vpy = Join-Path $Dest ".venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { & $py -m venv (Join-Path $Dest ".venv") }
& $vpy -m pip install -q --upgrade pip
& $vpy -m pip install -q -U -r (Join-Path $Dest "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip falhou" }
Write-Host "ok"

Passo "4/6 whisper.cpp"
$wdir = Join-Path $Dest "bin\whisper"
if ((Tem "whisper-cli") -or (Test-Path "$wdir\whisper-cli.exe")) {
  Write-Host "ok, já instalado"
} else {
  $arq = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "whisper-bin-win-cpu-arm64.zip" } else { "whisper-bin-x64.zip" }
  $rels = Invoke-RestMethod "https://api.github.com/repos/ggml-org/whisper.cpp/releases?per_page=20" -Headers @{ "User-Agent" = "debulhar-instalador" }
  $asset = $rels | ForEach-Object { $_.assets } | Where-Object { $_.name -eq $arq } | Select-Object -First 1
  if (-not $asset) { throw "Não achei $arq nas versões do whisper.cpp." }
  $zip = Join-Path $env:TEMP $arq
  Invoke-WebRequest $asset.browser_download_url -OutFile $zip
  $tmp = Join-Path $env:TEMP "whisper-debulhar"
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
  Expand-Archive $zip -DestinationPath $tmp
  $exe = Get-ChildItem $tmp -Recurse -Filter "whisper-cli.exe" | Select-Object -First 1
  if (-not $exe) { throw "O pacote do whisper.cpp não trouxe whisper-cli.exe." }
  New-Item -ItemType Directory -Force $wdir | Out-Null
  Copy-Item -Path (Join-Path $exe.DirectoryName "*") -Destination $wdir -Recurse -Force
  Remove-Item $zip, $tmp -Recurse -Force
  Write-Host "ok ($($asset.browser_download_url.Split('/')[-2]))"
}

Passo "5/6 Modelo do whisper (1,6 GB, só na primeira vez)"
$m = Join-Path $Dest "modelos\ggml-large-v3-turbo.bin"
New-Item -ItemType Directory -Force (Split-Path $m) | Out-Null
if ($env:DEBULHAR_SEM_MODELO -eq "1") {
  Write-Host "pulado (DEBULHAR_SEM_MODELO=1)"
} elseif ((Test-Path $m) -and ((Get-Item $m).Length -gt 30MB) -and -not $env:DEBULHAR_MODELO_URL) {
  Write-Host "ok, já estava baixado"
} else {
  & curl.exe -L --fail --retry 3 -o "$m.parcial" $ModeloUrl
  if ($LASTEXITCODE -ne 0) { throw "download do modelo falhou" }
  Move-Item "$m.parcial" $m -Force
  Write-Host "ok"
}

Passo "6/6 Teste"
$bash = Join-Path (Split-Path (Split-Path (Get-Command git).Source)) "bin\bash.exe"
if (-not (Test-Path $bash)) { $bash = "$env:ProgramFiles\Git\bin\bash.exe" }
if (-not (Test-Path $bash)) { throw "Não achei o bash do Git ($bash)." }
if ($env:DEBULHAR_SEM_TESTE -eq "1") {
  Write-Host "pulado (DEBULHAR_SEM_TESTE=1)"
} else {
  & $vpy (Join-Path $Aqui "testes\teste_motor.py") $Dest
  if ($LASTEXITCODE -ne 0) { throw "testes unitários falharam" }
  & $bash (Join-Path $Aqui "testes/teste_ponta_a_ponta.sh") ($Dest -replace '\\', '/')
  if ($LASTEXITCODE -ne 0) { throw "teste de ponta a ponta falhou" }
}
& $bash (Join-Path $Dest "debulhar") checar
Write-Host "`nPronto. No Claude Code, peça: /debulhar <link do reel ou caminho do vídeo>"
