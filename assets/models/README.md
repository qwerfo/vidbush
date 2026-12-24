# Detection models

Small open models used offline to keep panels off faces, people and the things a picture shows
(`vidbush/mg/layouts/detect.py`). Nothing is downloaded at run time.

| File | Finds | Source | Licence | sha256 |
|---|---|---|---|---|
| `face_yunet_2023mar.onnx` | faces, also turned, capped or asleep | opencv/opencv_zoo, face_detection_yunet | MIT | 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 |
| `yolox_nano.onnx` | people, ships, vehicles, animals (COCO) | Megvii-BaseDetection/YOLOX 0.1.1rc0 | Apache 2.0 | c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d |
