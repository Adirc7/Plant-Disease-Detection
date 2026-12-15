# 🌿 Leaf Disease Check

**Live site:** https://leaf-disease-adirc7-check.vercel.app

Upload a photo of a plant leaf and find out whether it is **healthy or diseased**, which disease it most likely
has, how confident the AI model is, and what you can do about it. Anyone can use it from a phone or computer.

It is a small software-engineering project with three clearly separated parts:

| Part | Technology | Runs on |
|---|---|---|
| **Front end** — the web page | HTML, CSS, JavaScript | the visitor's browser |
| **Back end** — the API with the AI model | Python, FastAPI, TensorFlow Lite | Vercel serverless function (Sydney) |
| **Database** — history and feedback | Amazon DynamoDB | AWS (Sydney) |

> Educational tool — not professional agricultural advice.

---

## Features
- Drag-and-drop or choose a photo (JPG, PNG, WEBP, BMP) — or try one of 15 sample photos
- Big **Healthy ✅ / Diseased ⚠️** verdict with confidence
- Most likely disease, the plant, and the top-3 possibilities
- Cause, short description and care tips for the disease
- **"Not a leaf photo"** answer for images that clearly aren't a leaf (blank, noise, documents, …) — no fake confidence
- "Not sure" warning when the photo does not look like a plant the model knows
- 👍 / 👎 feedback, recent predictions and statistics (saved in the database — photos are **never** stored)
- Works on phones, light and dark theme, interactive API documentation at `/docs`

---

## How it works — the big picture

```mermaid
flowchart TB
    U(["👤 User"]) --> FE

    subgraph Browser["User's browser"]
        FE["FRONT END<br/>public/index.html · style.css · app.js<br/>upload · resize photo · show result"]
    end

    subgraph Vercel["Vercel (Sydney)"]
        CDN["Static file hosting<br/>serves the front-end files"]
        subgraph BE["BACK END — Python FastAPI (app/)"]
            API["API routes<br/>app/main.py"]
            LC["Leaf-photo check<br/>app/leaf_check.py"]
            PRE["Image preprocessing<br/>app/preprocessing.py"]
            MS["Model service<br/>app/model_service.py"]
            MOD[("AI model<br/>model/plant_disease.tflite")]
            INFO["Disease info & tips<br/>app/disease_info.py"]
            REPO["Database layer<br/>app/repository.py"]
        end
    end

    subgraph AWS["AWS (Sydney)"]
        STS["AWS STS<br/>temporary credentials"]
        DB[("DynamoDB table<br/>plant-disease-predictions")]
    end

    FE -- "loads page (HTML/CSS/JS)" --> CDN
    FE -- "POST /api/predict (photo)<br/>GET /api/history, /api/stats<br/>POST feedback" --> API
    API -- "JSON result" --> FE
    API --> LC --> PRE --> MS
    MS --> MOD
    MS --> INFO
    API --> REPO
    REPO -- "Vercel OIDC token" --> STS
    REPO -- "save / read rows" --> DB
```

**In one sentence:** the browser shows the page and sends the photo to the back end; the back end runs the AI
model, adds disease information, saves the result in DynamoDB and sends the answer back as JSON; the page displays it.

- The **front end never runs the model and never touches the database.** It only talks to the back end's API.
- The **back end owns the model and the database.** Secrets and database access stay on the server, where users
  cannot see or misuse them.
- Both are deployed together in **one Vercel project** on one web address: Vercel serves the `public/` files as a
  website and sends every `/api/...` request to the Python back end. They are still independent — the front end
  could be hosted somewhere else and point at the same API.

---

## What happens when you click "Analyze leaf"

```mermaid
sequenceDiagram
    actor User
    participant FE as Front end (app.js)
    participant API as Back end API (main.py)
    participant M as Model service + TFLite model
    participant DB as DynamoDB

    User->>FE: choose / drop a leaf photo
    FE->>FE: shrink photo to max 512 px (JPEG)
    User->>FE: click "Analyze leaf"
    FE->>API: POST /api/predict (photo)
    API->>API: check file type and size
    API->>API: quick check: is it a leaf photo at all?
    Note over FE,API: not a leaf → "Not a leaf photo" + reason (model not run, nothing saved)
    API->>M: preprocess + run model
    M-->>API: 15 probabilities → disease, top-3, Healthy/Diseased
    API->>DB: save result (no photo)
    API-->>FE: JSON: verdict, disease, confidence, tips, id
    FE-->>User: Healthy ✅ / Diseased ⚠️ + details
    User->>FE: 👍 / 👎
    FE->>API: POST /api/predictions/{id}/feedback
    API->>DB: store feedback
```

| Step | Where | What it does |
|---|---|---|
| 1 | Front end — [`public/app.js`](public/app.js) `resizeToJpeg()` | Shrinks the photo to at most 512 px. Uploads stay small and fast (a 2.6 MB photo becomes ~65 KB) and always fit Vercel's 4.5 MB limit. |
| 2 | Front end — `analyze()` | Sends the photo to the back end: `POST /api/predict` (multipart form). |
| 3 | Back end — [`app/main.py`](app/main.py) `predict()` | Rejects non-images, empty/corrupt files (HTTP 400) and files over 4 MB (HTTP 413). |
| 4 | Back end — [`app/preprocessing.py`](app/preprocessing.py) | Opens the image, fixes phone rotation, turns transparent areas white. |
| 5 | Back end — [`app/leaf_check.py`](app/leaf_check.py) | **Is it a leaf photo at all?** Rejects blank images, random noise / patterns and images with no green, yellow or brown leaf colours. Those get a **"Not a leaf photo"** answer with the reason; the model is not run and nothing is saved. |
| 6 | Back end — [`app/model_service.py`](app/model_service.py) | Resizes to **224 × 224**, runs the **TensorFlow Lite model** → one probability for each of the 15 classes. Picks the top class and top-3, and computes the **Healthy / Diseased** verdict. |
| 7 | Back end — [`app/disease_info.py`](app/disease_info.py) | Adds the plant name, disease name, cause, description and care tips. |
| 8 | Back end — [`app/repository.py`](app/repository.py) | Saves the result (not the photo) as one row in **DynamoDB**. If the database is down, the prediction still works (`"saved": false`). |
| 9 | Back end → front end | Returns the answer as JSON (example below). |
| 10 | Front end — `renderResult()` | Shows the verdict, confidence bars, tips and the 👍/👎 buttons (or the "Not a leaf photo" card); reloads history and statistics. |

Real answer from `POST /api/predict` for the *tomato early blight* sample photo (`label` fields in `top3` left out):

```json
{
  "id": "d9416fbbf23949a786a937ad164d5212",
  "saved": true,
  "verdict": { "status": "diseased", "confidence": 1.0 },
  "prediction": {
    "label": "Tomato_Early_blight",
    "display_name": "Tomato — Early blight",
    "crop": "Tomato", "disease": "Early blight",
    "is_healthy": false, "confidence": 0.9981
  },
  "top3": [
    { "display_name": "Tomato — Early blight",       "confidence": 0.9981 },
    { "display_name": "Tomato — Septoria leaf spot", "confidence": 0.0016 },
    { "display_name": "Tomato — Leaf mold",          "confidence": 0.0002 }
  ],
  "low_confidence": false,
  "info": {
    "cause": "Fungus (Alternaria species)",
    "description": "Brown spots with target-like rings on older leaves, which then turn yellow.",
    "tips": ["Remove lower infected leaves and mulch the soil.", "Stake and prune for airflow.",
             "Rotate crops; fungicide if it keeps spreading."]
  },
  "not_leaf": null,
  "inference_ms": 8.5,
  "model_version": "mobilenetv2-15cls-20261215"
}
```

For an image that is not a leaf (here: a plain grey square) the answer is:

```json
{
  "id": null, "saved": false,
  "verdict": { "status": "not_leaf", "confidence": null },
  "prediction": null, "top3": [], "info": null, "low_confidence": false,
  "not_leaf": { "code": "blank",
                "message": "This image is blank or has almost no detail (one flat colour, a smooth gradient, or very blurry)." },
  "inference_ms": 0.0,
  "model_version": "mobilenetv2-15cls-20261215"
}
```

---

## The AI model

| | |
|---|---|
| Type | Image classifier — **MobileNetV2** (pre-trained on ImageNet) + a new classifier layer, fine-tuned (transfer learning) |
| Trained on | PlantVillage leaf photos, in Google Colab |
| Classes | **15** — bell pepper (2), potato (3), tomato (10); 3 of them are "healthy" |
| Input | one RGB image, 224 × 224 pixels, values 0–255 (scaling is done inside the model) |
| Output | 15 probabilities that add up to 1 |
| File used by the website | [`model/plant_disease.tflite`](model/) — **TensorFlow Lite, 4.6 MB** |
| Speed | ~10–15 ms per image on the server |

**From training to website:** the model was trained in Colab and saved as `plant_disease_model.keras` (22 MB).
Full TensorFlow is larger than 1 GB — too big for Vercel's 500 MB limit for a function — so
[`scripts/convert_to_tflite.py`](scripts/convert_to_tflite.py) converted it to TensorFlow Lite (float16).
The conversion was checked: the Lite model gives the **same top answer as the original on all 17 test photos**
(probabilities differ by at most 0.013). The back end runs it with the small `ai-edge-litert` runtime.

**How "Healthy" or "Diseased" is decided:**
- `P(healthy)` = the sum of the probabilities of all "healthy" classes
- `P(diseased)` = 1 − `P(healthy)`
- the verdict is whichever is larger, and its value is the confidence shown on the page
- if the single most likely class is below **70 %**, the page also shows **"Not sure — this plant may not be supported"**

**"This is not a leaf" — the problem and the two defences.** A classifier has no "none of these" answer: it always
picks one of its 15 classes, and the probabilities always add up to 100 %. Tested on non-leaf images, the model said
*Tomato — Late blight 100 %* for a plain green or blue square and *Tomato — Healthy 99.7 %* for random noise.
1. **Quick leaf-photo check** ([`app/leaf_check.py`](app/leaf_check.py)), before the model. Three simple image
   measurements reject images that are blank (one flat colour / no detail), random noise or a repeating pattern, or
   have no green, yellow or brown leaf colours (documents, sky, most screenshots). It was calibrated so that every
   test leaf photo passes (85 of 85, including resized, close-up, darker and blurred versions); it stopped 43 of 54
   non-leaf test images. Colourful scenes (landscapes, objects) can still get through.
2. **A "Not a leaf" class in the model** — the proper fix. The Colab notebook
   [`training/Train_38_classes_Colab.ipynb`](training/Train_38_classes_Colab.ipynb) adds a 39th class, `Not_a_leaf`,
   trained on ~2,000 photos of objects, animals, places and flowers (Caltech-101, Imagenette) and synthetic blank /
   noise images. The app already understands this class: if it wins, the answer is "Not a leaf photo".

**Known limitation:** the model only knows **pepper, potato and tomato** leaves photographed like PlantVillage
(one leaf, plain background). Leaves of other plants (e.g. mango) still look like leaves, so they get a disease
answer — usually with the "Not sure" warning. Busy field photos can also give wrong answers. To support
**14 crops (38 classes) + "Not a leaf"**, run the Colab notebook above and copy the 3 files it produces into
`model/` — no code changes needed (the disease information for all 38 classes is already included).

---

## The database

Each prediction is saved as one row in the DynamoDB table `plant-disease-predictions` (Sydney):
time, verdict, disease, confidence, top-3, model version, image size — and later the user's 👍/👎 feedback.
**The photo itself is never stored.** The page's "Recent predictions & statistics" section reads from this table.

**How the back end gets into AWS without any password or key:**
Vercel gives the back end a short-lived signed token on each request. AWS has been told to trust tokens from
this Vercel project only, so [`app/aws_auth.py`](app/aws_auth.py) swaps the token for temporary AWS credentials
(valid 1 hour) that can only read and write this one table. The AWS side is created by
[`scripts/aws_setup_dynamodb.sh`](scripts/aws_setup_dynamodb.sh) (run once in AWS CloudShell).

The database layer uses the **Repository pattern**: MongoDB Atlas is also supported, and the app still works with
no database at all (history is then hidden). The API code does not change between them.

---

## API (back end)

| Method | Path | Used by the front end for | Returns |
|---|---|---|---|
| POST | `/api/predict` | "Analyze leaf" | verdict (`healthy` / `diseased` / `not_leaf`), disease, top-3, tips, saved id |
| GET | `/api/history?limit=10` | "Recent predictions" table | latest saved predictions |
| GET | `/api/stats` | statistics boxes | totals, healthy vs diseased, feedback accuracy |
| POST | `/api/predictions/{id}/feedback` | 👍 / 👎 buttons | `{"ok": true}` |
| GET | `/api/classes` | "Supported plants" list, feedback dropdown | the 15 classes and crops |
| GET | `/api/health` | footer (model version) | model + database status |

Try it: [`/api/health`](https://leaf-disease-adirc7-check.vercel.app/api/health) ·
interactive documentation: [`/docs`](https://leaf-disease-adirc7-check.vercel.app/docs)

---

## Project structure

```
FRONT END (runs in the browser)
public/
  index.html              page layout
  style.css               design (responsive, light/dark)
  app.js                  upload, photo resizing, API calls, showing results/history/feedback
  samples/                15 sample leaf photos (one per class)

BACK END (Python FastAPI, runs on Vercel)
app/
  main.py                 API routes, upload checks, picks the database
  preprocessing.py        photo → 224×224 RGB array
  leaf_check.py           quick "is this a leaf photo?" check before the model
  model_service.py        loads the TFLite model, predicts, Healthy/Diseased verdict
  disease_info.py         names, causes, descriptions, tips (all 38 PlantVillage classes)
  repository.py           database layer: DynamoDB / MongoDB / none / in-memory (tests)
  aws_auth.py             keyless AWS access (Vercel OIDC token → temporary credentials)
  schemas.py, config.py   response formats, settings

MODEL
model/                    plant_disease.tflite + class_names.json + model_info.json (swappable)
plant_disease_model.keras original Keras model trained in Colab
scripts/convert_to_tflite.py   Keras → TFLite conversion with an accuracy check
training/                 Colab notebook: 38 classes (14 crops) + "Not a leaf" class

OTHER
tests/                    148 automated tests (API, model, leaf check, database, disease info)
docs/                     requirements, architecture, test cases, deployment guide
scripts/aws_setup_dynamodb.sh  one-time AWS setup (table + access role)
vercel.json, requirements.txt, .python-version   deployment settings
run.ps1                   start everything locally
```

---

## Run it on your computer (Windows)

```powershell
.\run.ps1
```

The first run creates a Python environment (`.venv`) and installs the packages, then opens
<http://127.0.0.1:8000>. Locally, FastAPI serves **both** the web page and the API from one program.
Without database settings the app still works; history is just hidden (see `.env.example` to add one).

Run the automated tests:

```powershell
.venv\Scripts\python -m pytest -q
```

## Deploy

Vercel builds the site automatically on every push to `main` (front end + back end together).
Step-by-step guide for Vercel, DynamoDB (and the MongoDB alternative): **[docs/deployment.md](docs/deployment.md)**.

## Documentation

| Document | Contents |
|---|---|
| [docs/requirements.md](docs/requirements.md) | functional and non-functional requirements |
| [docs/architecture.md](docs/architecture.md) | components, sequence diagram, data model |
| [docs/test_cases.md](docs/test_cases.md) | test cases mapped to requirements and automated tests |
| [docs/deployment.md](docs/deployment.md) | Vercel, DynamoDB / MongoDB setup, troubleshooting |

## Tech stack

| Layer | Tools |
|---|---|
| Front end | HTML5, CSS3, vanilla JavaScript (no framework) |
| Back end | Python 3.13, FastAPI, Pydantic, Pillow, NumPy |
| AI model | TensorFlow / Keras (training, Colab), MobileNetV2, TensorFlow Lite via `ai-edge-litert` (serving) |
| Database | Amazon DynamoDB (boto3), optional MongoDB Atlas (pymongo) |
| Hosting | Vercel (static files + Python serverless function), GitHub (auto-deploy) |
| Testing | pytest, FastAPI TestClient, moto (simulated AWS) |

## Credits
- Dataset: PlantVillage (Hughes & Salathé, 2015). Sample photos in `public/samples/` are from
  [spMohanty/PlantVillage-Dataset](https://github.com/spMohanty/PlantVillage-Dataset).
- Model: MobileNetV2 (Sandler et al., 2018) via Keras, trained in Google Colab.
