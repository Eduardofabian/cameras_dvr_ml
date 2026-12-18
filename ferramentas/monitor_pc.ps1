# Painel do PC: CPU, RAM, GPU, programas (agrupados), containers Docker, Frigate e treino do modelo.
# Uso: duplo clique no atalho "Monitor PC" da área de trabalho, ou:  powershell -File ferramentas\monitor_pc.ps1
# -Uma = mostra uma vez e sai (para teste).   Fecha com Ctrl+C ou fechando a janela.
param([int]$Intervalo = 5, [switch]$Uma)
$ErrorActionPreference = 'SilentlyContinue'
$Host.UI.RawUI.WindowTitle = 'Monitor PC'
$raiz = Split-Path $PSScriptRoot -Parent
$nucleos = [Environment]::ProcessorCount

# nome do processo -> grupo (o resto vira "Outros")
$grupos = [ordered]@{
    'Docker / WSL' = 'vmmem*', 'com.docker*', 'Docker Desktop', 'wslservice', 'wslhost'
    'VS Code'      = 'Code'
    'Chrome'       = 'chrome'
    'Edge'         = 'msedge', 'msedgewebview2'
    'CS2 / Steam'  = 'cs2', 'steam*'
    'Discord'      = 'Discord'
    'Claude'       = 'claude'
    'Spotify'      = 'Spotify*'
    'Telegram'     = 'Telegram'
}
function Grupo($nome) { foreach ($g in $grupos.Keys) { foreach ($p in $grupos[$g]) { if ($nome -like $p) { return $g } } }; 'Outros' }

function Barra([double]$pct, [int]$larg = 30) {
    $n = [math]::Round([math]::Min([math]::Max($pct, 0), 100) / 100 * $larg)
    $cor = if ($pct -ge 90) { 'Red' } elseif ($pct -ge 70) { 'Yellow' } else { 'Green' }
    Write-Host ('█' * $n) -NoNewline -ForegroundColor $cor; Write-Host ('░' * ($larg - $n)) -NoNewline -ForegroundColor DarkGray
    Write-Host (' {0,5:N1}%' -f $pct) -NoNewline
}

$cpuAntes = @{}; $tAntes = Get-Date
do {
    # ---- coleta
    $agora = Get-Date; $dt = ($agora - $tAntes).TotalSeconds; $tAntes = $agora
    $procs = Get-Process
    $uso = @{}
    foreach ($p in $procs) {
        $g = Grupo $p.Name
        if (-not $uso[$g]) { $uso[$g] = [pscustomobject]@{ Grupo = $g; CPU = 0.0; RAM = 0.0 } }
        $uso[$g].RAM += $p.WorkingSet64 / 1GB
        $antes = $cpuAntes[$p.Id]; $cpuAntes[$p.Id] = $p.CPU
        if ($antes -ne $null -and $dt -gt 0) { $uso[$g].CPU += [math]::Max(($p.CPU - $antes) / $dt / $nucleos * 100, 0) }
    }
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
    $os = Get-CimInstance Win32_OperatingSystem
    $ramTot = $os.TotalVisibleMemorySize / 1MB; $ramUso = $ramTot - $os.FreePhysicalMemory / 1MB
    $gpu = (nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader,nounits) -split ',\s*'
    $docker = docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}' 2>$null
    $bateria = Get-CimInstance Win32_Battery

    # ---- tela
    Clear-Host
    Write-Host ("  MONITOR PC   {0:dd/MM HH:mm:ss}   (atualiza a cada {1}s, Ctrl+C sai)" -f $agora, $Intervalo) -ForegroundColor Cyan
    if ($bateria) { $fonte = if ($bateria.BatteryStatus -eq 2) { 'na tomada' } else { 'NA BATERIA' }; Write-Host "  Energia: $fonte, $($bateria.EstimatedChargeRemaining)%" -ForegroundColor $(if ($fonte -eq 'na tomada') { 'Gray' } else { 'Yellow' }) }
    Write-Host ''
    Write-Host '  CPU  ' -NoNewline; Barra $cpu; Write-Host "   $nucleos núcleos"
    Write-Host '  RAM  ' -NoNewline; Barra ($ramUso / $ramTot * 100); Write-Host ('   {0:N1} de {1:N1} GB' -f $ramUso, $ramTot)
    if ($gpu.Count -ge 5) {
        Write-Host '  GPU  ' -NoNewline; Barra ([double]$gpu[1]); Write-Host ('   {0}' -f $gpu[0])
        Write-Host '  VRAM ' -NoNewline; Barra ([double]$gpu[2] / [double]$gpu[3] * 100); Write-Host ('   {0} de {1} MB   {2} °C' -f $gpu[2], $gpu[3], $gpu[4]) -ForegroundColor $(if ([int]$gpu[4] -ge 85) { 'Red' } else { 'Gray' })
    }

    Write-Host "`n  PROGRAMAS                CPU      RAM" -ForegroundColor Cyan
    $uso.Values | Sort-Object RAM -Descending | Select-Object -First 10 | ForEach-Object {
        Write-Host ('  {0,-20} {1,6:N1}%  {2,5:N1} GB' -f $_.Grupo, $_.CPU, $_.RAM)
    }

    Write-Host "`n  CONTAINERS DOCKER        CPU      RAM" -ForegroundColor Cyan
    if (-not $docker) { Write-Host '  Docker parado!' -ForegroundColor Red }
    foreach ($l in $docker) { $c = $l -split '\|'; Write-Host ('  {0,-20} {1,7}  {2}' -f $c[0], $c[1], ($c[2] -split ' / ')[0]) }

    try {
        $f = (Invoke-RestMethod http://127.0.0.1:5000/api/stats -TimeoutSec 2).cameras.frente
        $cor = if ($f.camera_fps -lt 3) { 'Red' } else { 'Gray' }
        Write-Host ("`n  Frigate: câmera {0} fps, detecção {1} fps, detecção {2}" -f $f.camera_fps, $f.detection_fps, $(if ($f.detection_enabled) { 'LIGADA' } else { 'desligada' })) -ForegroundColor $cor
    } catch { Write-Host "`n  Frigate: fora do ar" -ForegroundColor Red }

    $csv = Join-Path $raiz 'modelo\runs\carteiro\results.csv'
    if ((docker ps --filter name=treino-carteiro -q) -and (Test-Path $csv)) {
        $u = (Import-Csv $csv)[-1]
        Write-Host ('  Treino: época {0}/80, mAP50 {1:P1}, precisão {2:P1}, recall {3:P1}' -f $u.epoch.Trim(), [double]$u.'metrics/mAP50(B)', [double]$u.'metrics/precision(B)', [double]$u.'metrics/recall(B)') -ForegroundColor Magenta
    }
    if (-not $Uma) { Start-Sleep $Intervalo }
} while (-not $Uma)
