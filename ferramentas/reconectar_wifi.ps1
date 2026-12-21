# Tarefa agendada "Portao - Wi-Fi das cameras": roda a cada minuto.
# So age com o adaptador desconectado; se estiver em outra rede de proposito, nao mexe.
if ((Get-NetAdapter -Name 'UTFPR').Status -eq 'Disconnected') {
    netsh wlan connect name="SILMARANETTOP" interface="UTFPR"
}
