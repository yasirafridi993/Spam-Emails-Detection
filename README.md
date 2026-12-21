# Spam Emails Detection

## Overview

This project uses machine learning to classify emails as spam or non-spam. It processes raw email text, converts text into numerical features, and trains a Logistic Regression model.

## Dataset

The dataset contains email text and a binary spam label:

| Column | Description |
|---|---|
| `text` | Email content |
| `spam` | Label where `1` means spam and `0` means not spam |

## Data Cleaning

The following preprocessing steps are applied:

- Remove rows containing missing values
- Convert text to lowercase
- Remove numbers and special characters
- Remove extra spaces
- Remove duplicate emails
- Reset the dataframe index

## Model Development

1. Split the dataset into 80% training data and 20% testing data
2. Convert email text into a bag-of-words representation using `CountVectorizer`
3. Train a Logistic Regression classifier
4. Generate predictions for the test dataset

## Model Performance

The model achieved an accuracy of approximately **99.18%** on the test dataset.

## Technologies Used

- Python
- Pandas
- Scikit-learn
- Matplotlib
- Seaborn
- Jupyter Notebook

## Project Files

| File | Description |
|---|---|
| `emails.csv` | Email dataset |
| `spam_emails_detetction.ipynb` | Data cleaning and model training notebook |
| `model/spam_email_model.pickle` | Saved trained spam detection pipeline |
| `model/columns.json` | Input column information |
| `README.md` | Project documentation |

## Installation

```bash
pip install pandas scikit-learn matplotlib seaborn
```

## Usage

1. Open `spam_emails_detetction.ipynb` in Jupyter Notebook.
2. Run all cells in order.
3. Review the model accuracy displayed in the final output.

---

## Web app (FastAPI + vanilla JS)

Machine-learning spam detector with a FastAPI backend and a plain HTML/CSS/vanilla-JS web app
(no React, no npm, no build step). It classifies a single email, batches of emails, and can scan
a connected Gmail inbox.

The original notebook (`spam_emails_detetction.ipynb`), dataset (`emails.csv`) and model
(`model/spam_email_model.pickle`) are unchanged. The web app lives in `backend/`.

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            FastAPI app, CORS, routers, static mounts, JSON errors
│   │   ├── config.py          pydantic-settings (.env)
│   │   ├── model.py           load_model(), predict(), retrain fallback
│   │   ├── schemas.py         Pydantic models
│   │   ├── db.py              SQLite: Scan, Email, Prediction (+ Gmail token/state tables)
│   │   ├── gmail_service.py   Google API wrapper (server-side only)
│   │   ├── routers/           predict.py, gmail.py, stats.py, settings.py
│   │   └── static/            index.html, css/style.css, js/*.js (served at /)
│   ├── data/emails.csv        copy of the dataset (retraining / fallback)
│   ├── models/model.pkl       copy of model/spam_email_model.pickle
│   ├── tests/                 pytest
│   ├── train.py               retrain from CSV, prints metrics, saves pickle
│   ├── streamlit_app.py       optional demo
│   ├── requirements.txt
│   └── .env.example
├── model/, emails.csv, notebook   (your original files)
└── README.md
```

## Run it

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # Windows: copy .env.example .env
uvicorn app.main:app --reload
```

Open <http://localhost:8000/>. The API docs are at <http://localhost:8000/docs>.

The classifier works without any Google setup. Gmail is only needed for **Scan Inbox**.

### About the model

At startup the app loads `backend/models/model.pkl`. If the file is missing, corrupt, or was saved by a
different scikit-learn version, it logs the reason and **retrains automatically** from
`backend/data/emails.csv` (TF-IDF with 1–2-grams + logistic regression), then saves the new pickle.
Your original model was trained with `CountVectorizer`; after a retrain the app uses TF-IDF instead.
Text is cleaned the same way as in your notebook (lowercase, letters only) before prediction.

Retrain manually with `python train.py` (prints accuracy, precision, recall, F1 and the confusion
matrix) or with the **Retrain model** button in Settings.

> `pickle` is only used on the local `MODEL_PATH`. Never point it at a file you did not create.

## Connect Gmail (Google Cloud setup)

1. Go to <https://console.cloud.google.com/> and click the project picker → **New Project**. Name it
   (for example `spamguard`) and create it.
2. Open **APIs & Services → Library**, search for **Gmail API** and click **Enable**.
3. Open **APIs & Services → OAuth consent screen**.
   - User type **External**, fill in the app name and your email, then save.
   - Under **Scopes**, add `https://www.googleapis.com/auth/gmail.readonly`
     (also `https://www.googleapis.com/auth/gmail.modify` if you want the SPAM-label button).
   - Keep **Publishing status: Testing**.
   - Under **Test users**, click **Add users** and add the Gmail address you will connect.
4. Open **APIs & Services → Credentials → Create credentials → OAuth client ID**.
   - Application type: **Web application**.
   - **Authorized redirect URIs** → **Add URI** → `http://localhost:8000/gmail/callback`
   - Create, then copy the **Client ID** and **Client secret**.
5. Fill in `backend/.env`:
   ```
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   GOOGLE_REDIRECT_URI=http://localhost:8000/gmail/callback
   SECRET_KEY=<python -c "import secrets; print(secrets.token_urlsafe(48))">
   ```
6. Restart `uvicorn app.main:app --reload`, open **Scan Inbox** and click **Connect Gmail**.
   While the app is in Testing mode Google shows an "unverified app" screen: choose **Advanced → Continue**.

**Optional labeling:** set `ENABLE_GMAIL_LABELING=true`, restart, and reconnect Gmail so Google grants
`gmail.modify`. The **Apply Gmail SPAM label** button then appears and moves flagged messages to Spam.

Security notes: OAuth uses `access_type=offline`, `prompt=consent`, a random `state` (CSRF) and PKCE.
Tokens are stored in SQLite encrypted with a key derived from `SECRET_KEY`, keyed by an HttpOnly session
cookie, and are never sent to the browser. If `SECRET_KEY` is unset, the app generates and stores it in
`backend/.gmail-secret-key`; this file is git-ignored. If you change `SECRET_KEY`, reconnect Gmail.
Secrets live only in `.env` or the local key file.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/predict` | `{text}` → label, confidence, spam_probability, model, latency_ms |
| POST | `/predict/batch` | `{texts: []}` → array of results |
| GET | `/gmail/status`, `/gmail/auth-url`, `/gmail/callback` | connection + OAuth |
| GET | `/gmail/messages?max_results=50&q=in:inbox` | message metadata |
| POST | `/gmail/scan` | `{message_ids: []}` → verdicts + aggregate stats |
| POST | `/gmail/label-spam`, `/gmail/disconnect` | optional labeling, revoke token |
| GET | `/stats`, `/history`, POST `/history/{id}/rerun` | dashboard and history |
| GET | `/settings/info`, POST `/settings/retrain` | model info, masked env status, retrain |

Errors are JSON: `{"error": "message"}`.

## Tests

```bash
cd backend && python -m pytest
```

Covers `/predict`, batch, stats/history, and the fallback paths (corrupt, missing and
version-mismatched pickles). Tests use a temporary database and model.

## Frontend notes

- Hash routes: `#/dashboard`, `#/test`, `#/scan-inbox`, `#/history`, `#/settings`. Each view module exports
  `render(container)` and returns a cleanup function.
- The only external dependency is Chart.js from jsDelivr (dashboard charts).
- To serve the UI from another origin, set the API base URL in Settings (stored in `localStorage`) and add that
  origin to `ALLOWED_ORIGINS`.
