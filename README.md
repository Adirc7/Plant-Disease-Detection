# 🌿 Leaf Disease Check

Upload a photo of a plant leaf and find out if it is **healthy or diseased**, which disease it most likely has,
how confident the model is, and what you can do about it. Built as a small software-engineering project:
a MobileNetV2 image classifier (trained in Google Colab) served by a FastAPI backend, a plain HTML/CSS/JS
web page, MongoDB Atlas **or Amazon DynamoDB** for prediction history and feedback, deployed on Vercel
(DynamoDB is reached without any stored AWS keys, using Vercel OIDC → IAM role).

> Educational tool — not professional agricultural advice.

## Features
- Drag-and-drop or pick a photo (JPG/PNG/WEBP/BMP) — or try one of 15 sample photos
- **Healthy / Diseased** verdict with confidence, most likely disease, top-3 possibilities
- Cause, description and care tips for each disease
- "Not sure" warning when the photo doesn't match any plant the model knows
- 👍/👎 feedback, recent predictions and statistics (stored in MongoDB, images are never stored)
- Works without a database too; responsive (phone → desktop); light/dark theme; API docs at `/docs`

## Current model
| | |
|---|---|
| Architecture | MobileNetV2 (ImageNet) + classifier head, fine-tuned |
| Classes | 15 — bell pepper (2), potato (3), tomato (10) |
| Format served | TensorFlow Lite, float16 weights, **4.6 MB** (converted from the 22 MB Keras model; 100 % top-1 agreement) |
| Speed | ~8 ms per image on a laptop CPU |

The site only knows **pepper, potato and tomato** leaves. Other plants get the "Not sure" warning, and the
result may be wrong. To support 14 crops (38 classes), train `training/Train_38_classes_Colab.ipynb` in Colab
and drop the two output files into `model/` — no code changes (see `docs/deployment.md` § C).

## Run locally (Windows)
```powershell
.\run.ps1
```
First run creates `.venv` and installs packages; then it opens <http://127.0.0.1:8000>.
For history/feedback, copy `.env.example` to `.env` and add your MongoDB Atlas connection string.

Run the tests:
```powershell
.venv\Scripts\python -m pytest -q
```

## Deploy
See **[docs/deployment.md](docs/deployment.md)** — Vercel (import the GitHub repo) + either MongoDB Atlas (free M0)
or Amazon DynamoDB (section E: one setup script for AWS CloudShell, keyless access).

## Project structure
```
app/                    FastAPI backend
  main.py               routes: /api/predict, /api/health, /api/classes, /api/history, /api/stats, feedback
  model_service.py      loads the TFLite model, runs predictions, Healthy/Diseased verdict
  preprocessing.py      image bytes → 224×224 RGB tensor (rotation fix, transparency → white)
  disease_info.py       names, causes, descriptions, tips for all 38 PlantVillage classes
  repository.py         MongoDB / DynamoDB / no-database / in-memory storage (Repository pattern)
  aws_auth.py           keyless AWS credentials: Vercel OIDC token -> IAM role (STS)
  schemas.py, config.py response models, settings
public/                 web page (index.html, style.css, app.js) + samples/
model/                  plant_disease.tflite, class_names.json, model_info.json  ← swappable model bundle
scripts/convert_to_tflite.py   .keras → .tflite conversion with an agreement check
scripts/aws_setup_dynamodb.sh  one-time AWS setup (DynamoDB table + Vercel OIDC role), run in CloudShell
training/               Colab notebook for the 38-class model
tests/                  pytest suite (API, model, disease info, optional Atlas test)
docs/                   requirements, architecture (diagrams), test cases, deployment guide
vercel.json, .vercelignore, .python-version, requirements*.txt, run.ps1
```

## API
| Method | Path | Description |
|---|---|---|
| POST | `/api/predict` | multipart `file` → verdict, prediction, top-3, info, id |
| GET | `/api/health` | model + database status |
| GET | `/api/classes` | class list and supported crops |
| GET | `/api/history?limit=10` | recent predictions |
| POST | `/api/predictions/{id}/feedback` | `{"correct": bool, "actual_label": str?}` |
| GET | `/api/stats` | totals, healthy vs diseased, feedback accuracy |

Interactive docs: `/docs`.

## Credits
- Dataset: PlantVillage (Hughes & Salathé, 2015). Sample photos in `public/samples/` are from
  [spMohanty/PlantVillage-Dataset](https://github.com/spMohanty/PlantVillage-Dataset).
- Model: MobileNetV2 (Sandler et al., 2018) via Keras, trained in Google Colab.
