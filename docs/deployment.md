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
   *Run all* (~30–45 min). It downloads `leaf_model_38.zip`.
2. Copy `plant_disease.tflite`, `class_names.json` and `model_info.json` from the zip into `model/` (replace the old ones).
3. Run the tests (`.venv\Scripts\python -m pytest -q` — they read the class list from `model/`, so no edits are needed),
   check locally with `.\run.ps1`, then `npx vercel --prod`.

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
