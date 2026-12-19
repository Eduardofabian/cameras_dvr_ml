# Vigia a temperatura da GPU enquanto o treino roda (container "treino*").
#  - GPU >= ${Parar} graus por 2 min seguidos  -> para o treino (docker stop; last.pt fica salvo, dá pra retomar com resume=True)
#  - GPU >= ${Desligar} graus por 2 min mesmo SEM treino -> desliga o PC (aviso de 60 s; cancelar: shutdown /a)
# Sai sozinho quando o treino acaba. Log em ferramentas\saida\vigia_temperatura.log
# Uso: powershell -WindowStyle Hidden -File ferramentas\vigia_temperatura.ps1   (-Teste = só lê uma vez e sai)
param([int]$Parar = 93, [int]$Desligar = 97, [switch]$Teste)
$log = Join-Path $PSScriptRoot 'saida\vigia_temperatura.log'
function Log($m) { "{0:dd/MM HH:mm:ss}  $m" -f (Get-Date) | Tee-Object -FilePath $log -Append }

$quente = 0; $critico = 0
Log "vigia ligado (para treino >= ${Parar} graus, desliga PC >= ${Desligar} graus)"
while ($true) {
    $t = [double](nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits)
    $treino = docker ps --filter name=treino -q
    if ($Teste) { Log "GPU ${t} graus, treino: $([bool]$treino)"; break }

    $quente = if ($t -ge $Parar) { $quente + 1 } else { 0 }
    $critico = if ($t -ge $Desligar -and -not $treino) { $critico + 1 } else { 0 }

    if ($treino -and $quente -ge 4) {   # 4 leituras x 30 s = 2 min
        Log "GPU ${t} graus por 2 min: parando o treino"
        docker stop $treino | Out-Null
        $quente = 0
    }
    if ($critico -ge 4) {
        Log "GPU ${t} graus por 2 min sem treino: DESLIGANDO o PC"
        shutdown /s /t 60 /c "GPU em ${t} graus: desligando para proteger o notebook (cancelar: shutdown /a)"
        break
    }
    if (-not $treino -and $t -lt 70) { Log "treino acabou e GPU em ${t} graus: vigia encerrado"; break }
    if ((Get-Date).Minute % 10 -eq 0 -and (Get-Date).Second -lt 30) { Log "GPU ${t} graus" }
    Start-Sleep 30
}
