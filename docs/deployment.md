# Deployment Guide — MongoDB Atlas + Vercel

Steps marked 👤 must be done by you (accounts, passwords). Everything else can be run from this folder.

## A. MongoDB Atlas (free M0 cluster) 👤
1. Sign in at <https://cloud.mongodb.com> → **Create** a cluster → choose **M0 (Free)**, pick a region near your users → Create.
2. **Security → Database Access → Add New Database User**: username + a strong password, role *Read and write to any database*.
3. **Security → Network Access → Add IP Address → Allow access from anywhere (`0.0.0.0/0`)**.
   Vercel functions do not have fixed IP addresses, so this is required. The database user/password still protects the data.
4. **Database → Connect → Drivers → Python**: copy the connection string, e.g.
   `mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority`
   and replace `<password>` with the user's password.
5. Local test: copy `.env.example` to `.env` and paste the string as `MONGODB_URI=...`.
   Run `.\run.ps1` — the "Recent predictions & statistics" section appears after your first analysis.
   Optional: `.venv\Scripts\python -m pytest tests\test_mongo_integration.py` checks the connection.

The app creates the `plant_disease` database, the `predictions` collection and its index automatically.

## B. Vercel
1. 👤 Create a free account at <https://vercel.com> (sign in with GitHub is easiest).
2. 👤 In a terminal in this folder: `npx vercel login` (opens the browser to sign in).
3. Link and deploy a preview (creates the Vercel project on first run):
   ```powershell
   npx vercel
   ```
   Answer the prompts: set up and deploy → yes; scope → your account; link to existing project → no;
   project name → e.g. `leaf-disease-check`; directory → `./`. Vercel detects FastAPI (`app/main.py`).
4. 👤 Add the database settings (Vercel dashboard → your project → **Settings → Environment Variables**),
   for *Production* and *Preview*:
   - `MONGODB_URI` = your connection string
   - `MONGODB_DB` = `plant_disease`
   (or run `npx vercel env add MONGODB_URI` and paste it yourself)
5. Deploy to production:
   ```powershell
   npx vercel --prod
   ```
   Vercel prints the public URL, e.g. `https://leaf-disease-check.vercel.app` — anyone can use it.

What gets uploaded is controlled by `.vercelignore` (no `.venv`, `.env`, `kaggle.json`, `.keras`, notebooks)
and `vercel.json` (`excludeFiles` keeps tests/docs/scripts out of the function bundle).

## C. Upgrading the model (no code changes)
1. Open `training/Train_38_classes_Colab.ipynb` in Google Colab (File → Upload notebook), choose a T4 GPU and
   *Run all* (~35–50 min). It trains 38 PlantVillage classes plus a `Not_a_leaf` class and downloads `leaf_model.zip`.
2. Copy `plant_disease.tflite`, `class_names.json` and `model_info.json` from the zip into `model/` (replace the old ones).
3. Run the tests (`.venv\Scripts\python -m pytest -q` — they read the class list from `model/`, so no edits are needed),
   check locally with `.\run.ps1`, then commit and push to GitHub — Vercel redeploys automatically.

To convert a new `.keras` model yourself instead: create a temporary TensorFlow environment
(`uv venv --python 3.13 .venv-tf` → `uv pip install --python .venv-tf\Scripts\python.exe tensorflow==2.22.0 pillow ai-edge-litert==2.4.1`)
and run `.venv-tf\Scripts\python scripts\convert_to_tflite.py`.

## D. Troubleshooting
| Symptom | Fix |
|---|---|
| `/api/health` shows `"database": "error"` | Check `MONGODB_URI` (password, cluster address) and Atlas Network Access `0.0.0.0/0`. |
| History section never appears | `MONGODB_URI` not set in that environment (Production vs Preview). Redeploy after adding variables. |
| 413 "too large" | Only possible when calling the API directly with > 4 MB; the web page resizes automatically. |
| First request slow (~2–3 s) | Cold start of the serverless function; later requests are fast. |
| A real leaf photo gets "Not a leaf photo" | The quick check is cautious but not perfect: take a closer photo of the leaf in good light. To turn the check off, set the environment variable `LEAF_CHECK=0` (Vercel → Settings → Environment Variables) and redeploy. |

## E. Option: Amazon DynamoDB instead of MongoDB (keyless AWS access)
The app can store history and feedback in **Amazon DynamoDB** instead of MongoDB Atlas. Thanks to the
Repository pattern only one class differs (`DynamoRepository` in `app/repository.py`); the API, web page and tests are unchanged.

**No AWS keys are stored anywhere.** Vercel gives every function request a short-lived OIDC token
(header `x-vercel-oidc-token`; enabled in Vercel → Project → Settings → Security → *Secure Backend Access with
OIDC Federation*, issuer mode **Team**). AWS is told to trust Vercel, and `app/aws_auth.py` exchanges the token for
temporary credentials of an IAM role (STS `AssumeRoleWithWebIdentity`, valid 1 hour, refreshed automatically).

```mermaid
sequenceDiagram
    participant V as Vercel function (FastAPI)
    participant STS as AWS STS
    participant D as DynamoDB table
    V->>STS: AssumeRoleWithWebIdentity(role, Vercel OIDC token)
    STS-->>V: temporary credentials (1 h)
    V->>D: PutItem / Query / UpdateItem / Scan
```

1. 👤 Sign in to the AWS console and open **CloudShell** (`>_` icon in the top bar). The script creates everything in
   **ap-southeast-2 (Sydney)**: this account's organization policy blocks DynamoDB in other regions (e.g. us-east-1
   fails with *explicit deny in a service control policy*). `vercel.json` (`"regions": ["syd1"]`) runs the Vercel
   function in Sydney too, so the app and its database are close together.
2. Run the setup script from this repository (creates the table, the Vercel identity provider and the role; safe to re-run):
   ```bash
   curl -fsSLO https://raw.githubusercontent.com/Adirc7/Plant-Disease-Detection/main/scripts/aws_setup_dynamodb.sh
   bash aws_setup_dynamodb.sh
   ```
3. Add the three values it prints in Vercel → Settings → Environment Variables (none is secret), then redeploy:
   `DYNAMODB_TABLE`, `DYNAMODB_REGION`, `AWS_ROLE_ARN`.
4. Check `https://<your-site>/api/health` → `"database": "connected", "database_backend": "dynamodb"`.

| Resource | Name | Notes |
|---|---|---|
| DynamoDB table | `plant-disease-predictions` (ap-southeast-2) | on-demand billing; key `id`; index `by_created_at` (`gsi_pk` + `created_at`) for newest-first history |
| IAM OIDC provider | `oidc.vercel.com/<team-slug>` | audience `https://vercel.com/<team-slug>` |
| IAM role | `plant-disease-vercel` | trust: only this Vercel project, production + preview; permissions: only this table |

Cost: on-demand DynamoDB charges per request (fractions of a cent for a student project) and storage is covered by
the AWS Free Tier (25 GB). Local runs: leave `AWS_ROLE_ARN` empty and the app uses your normal AWS CLI login.
If both `MONGODB_URI` and `DYNAMODB_TABLE` are set, MongoDB is used.
