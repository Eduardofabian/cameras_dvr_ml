# Abre o widget "Monitor PC": sobe o servidor local (se ainda não estiver rodando) e abre o painel
# como janela de app do Edge, no canto superior direito da tela.
$porta = 8765
$aqui = $PSScriptRoot

if (-not (Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process pythonw -ArgumentList "`"$aqui\servidor.py`"" -WorkingDirectory $aqui -WindowStyle Hidden
    for ($i = 0; $i -lt 20 -and -not (Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 300 }
}

Add-Type -AssemblyName System.Windows.Forms
$tela = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$largura = 360; $altura = [math]::Min(820, $tela.Height - 20)
$x = $tela.Right - $largura - 10; $y = $tela.Top + 10
Start-Process msedge -ArgumentList "--app=http://127.0.0.1:$porta", "--window-size=$largura,$altura", "--window-position=$x,$y"
