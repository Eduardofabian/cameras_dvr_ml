#!/bin/bash
# H.265 da câmera -> H.264 em HLS, na placa de vídeo. Se o ffmpeg cair ou travar, o contêiner reinicia.
# -g 15 = um quadro-chave por segundo (a câmera manda 15 fps): é o que faz a imagem abrir rápido na TV.
# Áudio mudo: a câmera não tem som, e o player da TV foi testado pelo autor do app com faixa AAC.
python3 -m http.server 8091 -d /hls >/dev/null 2>&1 &
/usr/lib/ffmpeg/7.0/bin/ffmpeg -hide_banner -loglevel error -nostdin \
  -hwaccel cuda -hwaccel_output_format cuda \
  -rtsp_transport tcp -timeout 10000000 \
  -i "rtsp://${FRIGATE_RTSP_USER}:${FRIGATE_RTSP_PASSWORD}@${FRIGATE_DVR_IP}:554/cam/realmonitor?channel=${FRIGATE_CANAL}&subtype=0" \
  -f lavfi -i anullsrc=r=44100:cl=stereo \
  -map 0:v:0 -map 1:a:0 \
  -c:v h264_nvenc -preset p4 -profile:v main -b:v 2500k -maxrate 3500k -bufsize 3500k -r 15 -g 15 -bf 0 \
  -c:a aac -b:a 64k \
  -f hls -hls_time 1 -hls_list_size 6 \
  -hls_flags delete_segments+omit_endlist+independent_segments \
  -hls_segment_type mpegts -hls_segment_filename /hls/frente_%05d.ts /hls/frente.m3u8 &
FF=$!
trap 'kill $FF; exit 0' TERM INT

# O ffmpeg pode travar sem sair (22/12/2026: ficou mais de 30 min parado e a TV recebeu vídeo velho).
sleep 20 & wait $!
while kill -0 $FF 2>/dev/null; do
  if ! find /hls/frente.m3u8 -newermt '-15 seconds' 2>/dev/null | grep -q .; then
    echo "$(date '+%F %T') sem video novo ha 15 s: reiniciando"
    kill -9 $FF
    exit 1
  fi
  sleep 5 & wait $!
done
exit 1
