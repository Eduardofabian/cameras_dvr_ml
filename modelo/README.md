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
