# Architecture — Leaf Disease Check

## 1. Components
```mermaid
flowchart LR
    U[User's browser] -- "HTML / CSS / JS, sample photos" --> CDN[Vercel CDN<br/>public/]
    U -- "POST /api/predict (resized JPEG)<br/>GET /api/history, /api/stats<br/>POST /api/predictions/{id}/feedback" --> F

    subgraph F[Vercel Python Function — FastAPI app/main.py]
        API[API layer<br/>routes, validation, errors] --> LC[Leaf-photo check<br/>app/leaf_check.py]
        API --> MS[ModelService<br/>app/model_service.py]
        API --> REPO[Repository<br/>app/repository.py]
        MS --> PRE[Preprocessing<br/>app/preprocessing.py]
        MS --> INFO[Disease info<br/>app/disease_info.py]
        MS --> TFL[(model/plant_disease.tflite<br/>+ class_names.json)]
    end

    REPO -- "pymongo (MONGODB_URI)" --> DB[(MongoDB Atlas<br/>collection: predictions)]
```

| Layer | File | Responsibility |
|---|---|---|
| Presentation | `public/index.html`, `style.css`, `app.js` | Upload, client-side resize (≤512 px), result display, feedback, history |
| API | `app/main.py`, `app/schemas.py` | HTTP routes, input validation, error mapping, OpenAPI docs |
| Domain | `app/leaf_check.py`, `app/model_service.py`, `app/disease_info.py`, `app/preprocessing.py` | "Is this a leaf photo?" check, image → tensor, TFLite inference, Healthy / Diseased / Not-a-leaf verdict, disease information |
| Data | `app/repository.py`, `app/aws_auth.py` | `MongoRepository` (Atlas), `DynamoRepository` (AWS, keyless OIDC credentials), `NullRepository` (no DB), `InMemoryRepository` (tests) |
| Config | `app/config.py` | Paths, limits, environment variables |

Design choices:
- **TensorFlow Lite + LiteRT** instead of full TensorFlow: the full library (>1 GB) does not fit Vercel's
  500 MB function limit; the converted model is 4.6 MB and agrees 100% with the original Keras model on test images.
- **Repository pattern + dependency injection** (`Depends(get_repository)`): the database can be swapped
  or disabled, and tests run without a real database.
- **Model as a swappable bundle**: class names come from `model/class_names.json` and disease info is matched by
  normalised label, so a retrained model (e.g. 38 classes) works without code changes.

## 2. Sequence: one prediction
```mermaid
sequenceDiagram
    actor User
    participant Page as Web page (app.js)
    participant API as FastAPI /api/predict
    participant MS as ModelService
    participant DB as MongoDB Atlas

    User->>Page: choose / drop photo
    Page->>Page: resize to max 512 px JPEG (canvas)
    User->>Page: click "Analyze leaf"
    Page->>API: POST multipart file
    API->>API: check type & size (400 / 413), decode, fix rotation, flatten transparency
    API->>API: quick leaf-photo check (app/leaf_check.py)
    Note over Page,API: not a leaf photo → verdict "not_leaf" + reason, model not run, nothing saved
    API->>MS: predict_image(image)
    MS->>MS: resize 224x224
    MS->>MS: TFLite inference → 15 probabilities
    MS-->>API: top class, top-3, P(healthy)
    API->>DB: insert prediction metadata (no image)
    DB-->>API: id (or error → saved=false)
    API-->>Page: verdict, prediction, top-3, info, id
    Page-->>User: Healthy / Diseased + details
    User->>Page: 👍 / 👎
    Page->>API: POST /api/predictions/{id}/feedback
    API->>DB: update feedback
```

## 3. Healthy / Diseased / Not-a-leaf decision
1. **Quick leaf-photo check** (`app/leaf_check.py`, before the model, on a 128×128 copy). The image is rejected as
   "not a leaf photo" if it is *blank* (colour spread < 6 or almost no detail), *noise or a pattern*
   (neighbour-pixel difference > 0.85 × overall spread) or has *no leaf colours* (< 5 % green/yellow/brown pixels).
   Thresholds were calibrated so that all 85 test leaf photos (15 samples + 2 user photos, each also resized,
   cropped, darkened and blurred) pass. Can be turned off with the environment variable `LEAF_CHECK=0`.
2. **Model verdict.** `P(healthy)` = sum of the probabilities of every class whose label contains "healthy";
   `P(not a leaf)` = probability of a `Not_a_leaf` class (0 for the current 15-class model);
   `P(diseased)` = the rest. The verdict is the largest of the three (for the current model: healthy if
   `P(healthy)` ≥ 0.5).
3. Separately, if the top single class has confidence < 0.70 the page shows a
   "Not sure — plant may not be supported" warning.

"Not a leaf" answers are not saved to the database.

## 4. Data model (MongoDB collection `predictions`)
| Field | Type | Example |
|---|---|---|
| `_id` | ObjectId | `6760…` |
| `created_at` | date (UTC) | `2026-12-15T10:21:04Z` |
| `verdict` | string | `"diseased"` |
| `verdict_confidence` | double | `0.9985` |
| `p_diseased` | double | `0.9985` |
| `label` | string | `"Tomato_Early_blight"` |
| `display_name` | string | `"Tomato — Early blight"` |
| `crop` | string | `"Tomato"` |
| `confidence` | double | `0.998` |
| `top3` | array of `{label, confidence}` | |
| `low_confidence` | bool | `false` |
| `inference_ms` | double | `8.3` |
| `model_version` | string | `"mobilenetv2-15cls-20261215"` |
| `image` | `{width, height, bytes, type}` | metadata only — the image is **not** stored |
| `feedback` | null or `{correct, actual_label, at}` | `{correct: true, actual_label: null, at: …}` |

Index: `created_at` descending (recent-history query).

## 4b. Data model (DynamoDB alternative, table `plant-disease-predictions`)
Same fields as above, stored as one item per prediction. Numbers are stored as DynamoDB numbers, dates as ISO-8601 UTC strings.

| Key | Attribute(s) | Used for |
|---|---|---|
| Partition key | `id` (random hex) | save, feedback update |
| Index `by_created_at` | `gsi_pk` = "PRED" + sort key `created_at` | recent history, newest first |
| — | Scan of `verdict`, `display_name`, `feedback` | statistics (fine at student scale; use counters at large scale) |

Database selection (`get_repository`): `MONGODB_URI` set → MongoDB; else `DYNAMODB_TABLE` set → DynamoDB; else none.

## 5. Deployment view
| Environment | Frontend | Backend | Database |
|---|---|---|---|
| Local (`run.ps1`) | FastAPI `StaticFiles` serves `public/` | `uvicorn app.main:app` on 127.0.0.1:8000 | Atlas via `.env`, or none |
| Vercel | CDN serves `public/` | Python function from `app/main.py` (Python 3.13, `requirements.txt`) | Atlas via project environment variables |
