# ResearchMate — End-to-End CS Literature Intelligence & Gemini RAG Platform

Platform web modern untuk eksplorasi 30.094+ publikasi ilmiah *Computer Science* (2021–2026) berbasis **SBERT (`all-mpnet-base-v2`)**, **BERTopic (60 topik)**, **SQLite + FTS5 + Exact Cosine Vector Store**, **Gemini Interactions API RAG**, serta **Dynamic Incremental Sync Pipeline**.

## Struktur Proyek

```text
researchmate_app/
├── .env                         # Konfigurasi GEMINI_API_KEY, Google Sheets, dan scheduler
├── backend/                     # FastAPI + SQLite + SBERT Vector Store + Gemini RAG + APScheduler
│   ├── app/
│   │   ├── main.py              # REST + SSE Streaming endpoints
│   │   ├── database.py          # SQLite WAL + FTS5 schema
│   │   ├── vector_store.py      # Exact 768-d cosine retrieval + BERTopic centroid assigner
│   │   ├── analytics_service.py # Research Radar, Rising Stars, UMAP 2D, Topic Detail
│   │   ├── rag_service.py       # Gemini Interactions API RAG (Q&A, Idea Advisor, Compare)
│   │   └── sync_pipeline.py     # Incremental OpenAlex -> DOI -> Bab III Clean -> Quality Gate -> Dual-Tab Sheets
│   └── scripts/
│       └── bootstrap_db.py      # Memuat bertopic_artifacts ke SQLite + Vector Store
├── frontend/                    # Next.js 15 + Tailwind CSS + Recharts (#2d5af7, #f65c02, #fffbf4)
└── .github/workflows/
    └── sync_papers.yml          # Workflow GitHub Actions terjadwal (opsional cloud cron)
```

## Menjalankan Aplikasi Secara Lokal

### 1. Bootstrap Database (Sekali Saja)
```powershell
cd researchmate_app\backend
.\.venv\Scripts\python.exe scripts\bootstrap_db.py
```

### 2. Jalankan Backend FastAPI (`http://127.0.0.1:8000`)
```powershell
cd researchmate_app\backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 3. Jalankan Frontend Next.js (`http://localhost:3000`)
```powershell
cd researchmate_app\frontend
npm run dev
```

## Mengaktifkan Penulisan Otomatis Dual-Tab Google Sheets (`Papers` & `Preprocesing_Papers`)
1. Buat **Service Account** di Google Cloud Console (aktifkan Google Sheets API) dan unduh kunci JSON.
2. Letakkan file JSON di `researchmate_app/backend/service_account.json`.
3. Share Google Spreadsheet ResearchMate (`1YoKLcuNnKPBvfinOli9paU4TNnvq1HRDM8LqxEKryvE`) ke alamat email Service Account dengan izin **Editor**.
4. Aktifkan jadwal otomatis dari halaman **Dynamic Sync** (`/sync`) di aplikasi web atau aktifkan `.github/workflows/sync_papers.yml`.
