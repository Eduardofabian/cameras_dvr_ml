# Abre tudo do portão: Docker, containers, Frigate (câmera ao vivo) e o NVR (4 câmeras).
# Roda sozinho ao ligar o PC (atalho na pasta Inicializar do Windows) ou com duplo clique no .bat.
$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot

function Esperar($descricao, $teste, $segundos) {
    Write-Host "Esperando $descricao..." -NoNewline
    for ($i = 0; $i -lt $segundos; $i += 5) {
        if (& $teste) { Write-Host " ok"; return $true }
        Start-Sleep 5; Write-Host "." -NoNewline
    }
    Write-Host " desisti depois de $segundos s"; return $false
}

# 1. Rede: o NVR só aparece pelo Wi-Fi do D-Link (SILMARANETTOP)
$naRede = Esperar 'Wi-Fi SILMARANETTOP (IP 192.168.0.x)' {
    Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object IPAddress -like '192.168.0.*'
} 60
if (-not $naRede) { Write-Host '!! Conecte o Wi-Fi SILMARANETTOP, senão o Frigate não vê a câmera.' -ForegroundColor Yellow }

# 2. Docker Desktop
docker info *> $null
if ($LASTEXITCODE -ne 0) { Start-Process "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe" }
if (-not (Esperar 'Docker' { docker info *> $null; $LASTEXITCODE -eq 0 } 240)) { Read-Host 'Docker não subiu. Enter pra fechar'; exit 1 }

# 3. Containers (já sobem sozinhos com o Docker; isto garante caso tenham sido parados)
docker compose up -d

# 3b. Vídeo para a TV: conversor (contêiner) + servidor que só atende o IP da TV. Uma cópia só do servidor.
docker compose -f tv\docker-compose.yml up -d
if (-not (Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object CommandLine -like '*servidor_tv.pyw*')) {
    Start-Process pythonw.exe "`"$PSScriptRoot\tv\servidor_tv.pyw`""
}

# 4. Frigate pronto -> abre as páginas
$frigateOk = Esperar 'Frigate' { try { (Invoke-WebRequest http://localhost:5000/api/version -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { $false } } 180
Start-Process 'http://localhost:5000'          # câmera do portão + detecções
if ($naRede) { Start-Process 'http://192.168.0.100' }   # NVR: as 4 câmeras

# 5. Log do notificador ao vivo (feche a janela quando quiser; o sistema continua rodando)
Write-Host "`nLog do notificador (Ctrl+C ou fechar a janela não para nada):`n" -ForegroundColor Cyan
docker compose logs -f --tail 20 notificador
