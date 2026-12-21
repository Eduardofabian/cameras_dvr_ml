# Modelo de carteiro

YOLOv8n com 1 classe (`carteiro`), exportado para ONNX (`carteiro.onnx`). O notificador roda o modelo com o
OpenCV (`notificador/modelo.py`), sem PyTorch. Se `carteiro.onnx` não existir, o notificador usa só o filtro de cor.

## Dados (`../datasets`, fora do git)

| Pasta | Origem (Roboflow Universe) | Licença | Uso |
|---|---|---|---|
| correios_v2 | frigate-brasil/correios-qvhft-9tptp v2 | CC0 | positivos (carteiro rotulado) |
| doorbell | first-workspace-prszc/doorbell-qcv2w v5 | CC BY 4.0 | negativos |
| parcel | vicky-duyzx/parcel-detection-sakgu v2 | MIT | negativos |
| pessoa_caixas | tablecelldetectiondiya/person-and-corrugated-boxes v4 | CC BY 4.0 | negativos |
| touch | yolo-touch-project/touch-detection1 v3 | CC BY 4.0 | negativos |
| construction-ppe | Ultralytics Construction-PPE (baixa sozinho pelo `construction-ppe.yaml`) | CC BY 4.0 | negativos difíceis: colete refletivo/capacete |
| commons_carteiros | Wikimedia Commons, categorias dos Correios (`coletar_commons.py` + `rotular_commons.py` + revisão manual; créditos em `commons_correios/creditos.csv`) | CC BY / BY-SA | positivos (só 1 sobreviveu à revisão) |
| frigate/media/clips | snapshots da PRÓPRIA câmera (carros e pessoas que não são carteiro), repetidos 5x | próprio | negativos do cenário real |
| cinza/ | 40% dos carteiros convertidos para tons de cinza | derivado | simula o infravermelho noturno |

### Versões do modelo

| Versão | Base | Dados | Carteiros (val) | Falsos positivos na câmera de casa |
|---|---|---|---|---|
| v1 | YOLOv8n, 31 épocas | Correios + 4 negativos | 60/60 | 8/35 (carros brancos à noite) |
| v2 | YOLOv8s, 14 épocas | + câmera de casa + cinza | 60/60 | 0/36 (otimista: 80% dessas fotos estavam no treino) |
| v3 (fora do ar desde 20/12; cópia em `carteiro_v3.onnx.bak`) | parte do v2, 87 épocas (melhor: 57) | + Construction-PPE + Commons | 60/60 | 0/43 (7 fotos novas) |
| v4 (pronto, fora do ar) | parte do v3, 100 épocas (melhor: 83) | + 485 fotos da câmera como negativo | 441/441 (v3: 441/441); só 13/180 montados na câmera | 0/61 em fotos fora do treino (v3: 0/61) |
| v5 (**ativo** desde 20/12) | parte do v3, 60 épocas | + 900 carteiros montados em fotos da câmera (`gerar_sinteticos.py`) | 147/147 reais; 177/180 montados na câmera (v3: 23/180) | 0/70 e 1/61 (pessoa de amarelo e azul do outro lado da rua) |

Métricas na validação (melhor época): v2 mAP50 0,982 / mAP50-95 0,649 / recall 0,959; v3 mAP50 0,996 / mAP50-95 0,726 / recall 0,993; v5 mAP50 0,987 / mAP50-95 0,765 / recall 0,987.
Para voltar ao v3: copiar `carteiro_v3.onnx.bak` sobre `carteiro.onnx` e `docker compose restart notificador`.

`python modelo/avaliar_modelo.py <modelo.onnx>` refaz essa comparação.

Negativos = imagens sem rótulo: entregadores de outras empresas, colete amarelo, mochila de app, papelão.

## Treinar de novo (GPU, ~1h na RTX 3050)

```powershell
python modelo/preparar_dataset.py ..\datasets
docker run --rm --gpus all --shm-size 8g -v "${PWD}\..\datasets:/datasets" -v "${PWD}\modelo:/modelo" -w /modelo ultralytics/ultralytics:latest yolo detect train data=/modelo/correios.yaml model=yolov8n.pt imgsz=640 epochs=80 patience=20 batch=16 workers=4 project=/modelo/runs name=carteiro exist_ok=True
docker run --rm -v "${PWD}\modelo:/modelo" -w /modelo ultralytics/ultralytics:latest yolo export model=/modelo/runs/carteiro/weights/best.pt format=onnx imgsz=640 opset=12
copy modelo\runs\carteiro\weights\best.onnx modelo\carteiro.onnx
docker compose restart notificador
```

Próximo passo: somar as capturas reais (`dados/bronze/capturas`, rotuladas Correios/outros) e treinar de novo.
