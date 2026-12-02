"""Dynamic Incremental Data Collection (Strict 57-Column Cross-Verified), Bab III Preprocessing, Quality Gate, and Dual-Tab Sync."""

from __future__ import annotations

import difflib
import html
import json
import re
import threading
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import ftfy
import requests
from bs4 import BeautifulSoup
from google import genai
from langdetect import DetectorFactory, detect_langs

from .config import (
    EXPECTED_14_COLS,
    GEMINI_API_KEY,
    GEMINI_FAST_MODEL,
    GOOGLE_SERVICE_ACCOUNT_JSON,
    GOOGLE_SHEET_CLEAN_TAB,
    GOOGLE_SHEET_QUARANTINE_TAB,
    GOOGLE_SHEET_RAW_TAB,
    GOOGLE_SPREADSHEET_ID,
    OPENALEX_CONTACT_EMAIL,
    load_google_service_account_info,
)
from .database import get_db, get_setting, set_setting, utc_now_iso
from .vector_store import vector_store

DetectorFactory.seed = 42

# Exact 57-column schema matching ResearchMate_DataCollection.ipynb & tab `Papers`
PAPERS_57_HEADERS: list[str] = [
    "openalex_id", "title", "title_token_count", "title_length_flag", "doi",
    "doi_metadata_source", "doi_verification_status", "doi_metadata_title",
    "doi_title_similarity", "doi_publisher", "publication_year", "publication_date",
    "work_type", "raw_type", "language", "language_openalex", "language_confidence",
    "authors", "author_count", "primary_topic", "primary_domain", "primary_field",
    "primary_subfield", "topics", "cited_by_count", "is_retracted", "is_paratext",
    "source_id", "source_name", "source_type", "source_is_preprint_repository",
    "preprint_verification_status", "source_location_role", "source_issn_l",
    "source_issn", "source_publisher", "publisher_name_verified", "publisher_name_source",
    "publication_version", "source_raw_type", "is_open_access", "oa_url",
    "oa_landing_page_url", "oa_pdf_url", "oa_license", "abstract", "abstract_source",
    "abstract_verification_status", "abstract_word_count", "abstract_language",
    "abstract_language_confidence", "abstract_quality_status", "scope_relevance_flag",
    "search_scope", "updated_date", "collected_at", "run_id",
]

# Only OA-related fields may be empty/N-A when is_open_access is False
OA_OPTIONAL_COLS = {"oa_url", "oa_landing_page_url", "oa_pdf_url", "oa_license"}

# Strict thresholds matching ResearchMate_DataCollection.ipynb
ALLOWED_LANGUAGES = {"en", "id"}
ALLOWED_WORK_TYPES = {"article", "review", "conference-paper"}
ALLOWED_SOURCE_TYPES = {"journal", "conference", "book series"}
ALLOWED_VERSIONS = {"publishedVersion", "acceptedVersion"}
MIN_ABSTRACT_WORDS = 100
MAX_ABSTRACT_WORDS = 500
DOI_TITLE_SIMILARITY_THRESHOLD = 0.80
SHORT_TITLE_SIMILARITY_THRESHOLD = 0.95
ABSTRACT_SIMILARITY_THRESHOLD = 0.85
LANGUAGE_CONFIDENCE_THRESHOLD = 0.80
SCOPE_RELEVANCE_FLAG_VALUE = "COMPUTER_SCIENCE_FIELD_17_VERIFIED"
SEARCH_SCOPE_DESC = "Computer Science (OpenAlex Primary Topic Field 17)"

PREPRINT_REPO_KEYWORDS = (
    "arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "preprint", "research square",
    "techrxiv", "osf", "zenodo", "figshare", "hal ", "hal-", "repository", "engrxiv",
)

# Global lock to avoid concurrent sync runs overlapping
_sync_lock = threading.Lock()
_sync_live_state: dict[str, Any] = {
    "running": False,
    "run_id": None,
    "stage": "idle",
    "detail": "",
    "progress_pct": 0,
}

# --- Regex patterns ported directly from Bab III ResearchMate_EndToEnd_Pipeline ---
KNOWN_ACRONYMS = {
    "AI", "ML", "DL", "NLP", "LLM", "LLMS", "CNN", "RNN", "LSTM", "GRU", "GAN", "GANS",
    "BERT", "SBERT", "GPT", "RAG", "SVM", "KNN", "PCA", "UMAP", "HDBSCAN", "DBSCAN",
    "IOT", "IIOT", "IOMT", "IDS", "DDOS", "UAV", "UAVS", "VR", "AR", "XR", "MRI", "CT",
    "EEG", "ECG", "EHR", "EHRS", "ICU", "XAI", "SLAM", "LIDAR", "YOLO", "YOLOV5", "YOLOV8",
    "API", "SQL", "UML", "UI", "UX", "PHP", "HTML", "CSS", "XML", "JSON", "GPU", "GPUS",
    "CPU", "FPGA", "ASIC", "5G", "6G", "WSN", "MQTT", "HTTP", "HTTPS", "SSL", "TLS",
    "BMKG", "PT", "CV", "SMK", "SMA", "SD", "SMP", "SINTA", "COVID", "COVID-19", "NERF",
    "PSO", "ACO", "GA", "MOOC", "STEM", "DOI", "OA", "PDF", "IEEE", "ACM", "FHE", "SMOTE",
}

RE_HTML_TAG = re.compile(
    r"</?(?:p|div|span|br|sec|title|jats:[a-z0-9_-]+|italic|bold|sup|sub|xref|ext-link|sc|monospace|list|list-item|b|i|u|em|strong|a|h[1-6]|table|tr|td|th|ul|ol|li|mml:[a-z0-9_-]+)(?:\s[^>]*)?/?>",
    flags=re.IGNORECASE,
)
RE_URL = re.compile(r"(?:https?://|www\.)\S+", flags=re.IGNORECASE)
RE_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", flags=re.IGNORECASE)
RE_COPYRIGHT_TAIL = re.compile(r"(?:©|\(c\)|copyright)\s*(?:19|20)\d{2}.*$", flags=re.IGNORECASE)
RE_PUBLISHER_TAIL = re.compile(
    r"(?:all rights reserved\.?|published by (?:elsevier|springer|ieee|wiley|mdpi|taylor|sage|oxford|cambridge|acm|nature).*$|this is an open access article distributed under.*$)",
    flags=re.IGNORECASE,
)
RE_ABSTRACT_PREFIX = re.compile(
    r"^\s*(?:abstract|abstrak|summary|ringkasan|background\s*:?\s*abstract)\s*[:\-–—.]?\s+",
    flags=re.IGNORECASE,
)
RE_LATEX_CMD = re.compile(r"\\(?:text[a-z]+|emph|mathbf|mathrm|mathit|textbf|textit)\{([^}]*)\}")
RE_MULTI_PUNCT = re.compile(r"([.,;:!?])\1{2,}")
RE_SPACE_BEFORE_PUNCT = re.compile(r"\s+([.,;:!?])")
RE_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\ufeff]")
RE_MOJIBAKE_DETECT = re.compile(r"Ã[\x80-\xbf]|â€[™œ “”–—]|Â\xa0|\ufffd")
RE_WORD_TOKEN = re.compile(r"[A-Za-z0-9\u00C0-\u024F]+(?:[-'][A-Za-z0-9\u00C0-\u024F]+)*")


def _strip_copyright_safe(text: str) -> str:
    if re.search(r"\(a\).*\(b\).*\(c\)", text, flags=re.IGNORECASE | re.DOTALL):
        text = re.sub(r"(?:©|copyright)\s*(?:19|20)\d{2}.*$", "", text, flags=re.IGNORECASE)
    else:
        text = RE_COPYRIGHT_TAIL.sub("", text)
    text = RE_PUBLISHER_TAIL.sub("", text)
    return text


def clean_scientific_text(text: str, is_abstract: bool = False) -> str:
    if not text:
        return ""
    s = str(text)
    s = html.unescape(s)
    s = ftfy.fix_text(s)
    s = unicodedata.normalize("NFC", s)
    s = _strip_copyright_safe(s)
    s = RE_HTML_TAG.sub(" ", s)
    if "<" in s and ">" in s and re.search(r"<(jats:|mml:|p\b|sec\b|italic\b|sup\b|sub\b|br\b)", s, re.I):
        s = BeautifulSoup(s, "html.parser").get_text(" ")
    s = RE_URL.sub(" ", s)
    s = RE_EMAIL.sub(" ", s)
    s = RE_LATEX_CMD.sub(r"\1", s)
    if is_abstract:
        s = RE_ABSTRACT_PREFIX.sub("", s)
    s = RE_CONTROL_CHARS.sub(" ", s)
    s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")

    for _ in range(3):
        prev = s
        s = RE_MULTI_PUNCT.sub(r"\1", s)
        s = RE_SPACE_BEFORE_PUNCT.sub(r"\1", s)
        s = re.sub(r"\s{2,}", " ", s).strip()
        if s == prev:
            break

    s = re.sub(r"^[\s\-–—:;,.]+", "", s).strip()
    return s


def normalize_for_similarity(text: str) -> str:
    s = clean_scientific_text(text, is_abstract=False).casefold()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def compute_text_similarity(a: str, b: str) -> float:
    na = normalize_for_similarity(a)
    nb = normalize_for_similarity(b)
    if not na or not nb:
        return 0.0
    seq_sim = difflib.SequenceMatcher(None, na, nb).ratio()
    ta = set(na.split())
    tb = set(nb.split())
    jaccard = len(ta & tb) / max(len(ta | tb), 1)
    # Weighted blend matching scholarly title/abstract comparison tolerance
    return round(max(seq_sim, 0.55 * seq_sim + 0.45 * jaccard), 4)


def title_tokens(title: str) -> list[str]:
    return RE_WORD_TOKEN.findall(title or "")


def word_count(text: str) -> int:
    return len(RE_WORD_TOKEN.findall(text or ""))


def get_title_length_flag(title: str) -> str:
    toks = title_tokens(title)
    if len(title.strip()) <= 20 or len(toks) <= 2:
        return "SHORT_VERIFIED"
    if len(toks) > 25:
        return "LONG_REVIEWED"
    return "NORMAL_TITLE"


def detect_language_strict(text: str) -> tuple[str, float]:
    try:
        preds = detect_langs(text[:4000])
        if not preds:
            return "", 0.0
        best = preds[0]
        return str(best.lang), round(float(best.prob), 4)
    except Exception:
        return "", 0.0


def normalize_all_caps_for_mt(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 10:
        return text
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    if upper_ratio < 0.72:
        return text

    tokens = text.split()
    out = []
    for i, tok in enumerate(tokens):
        bare = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", tok)
        if bare.upper() in KNOWN_ACRONYMS:
            out.append(tok.upper())
        elif i == 0:
            out.append(tok.capitalize())
        else:
            out.append(tok.lower())
    return " ".join(out)


def translate_id_to_en(title_id: str, abstract_id: str) -> tuple[str, str]:
    norm_title = normalize_all_caps_for_mt(title_id)
    if not GEMINI_API_KEY:
        return norm_title, abstract_id

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = (
            "Translate the following Indonesian Computer Science paper TITLE and ABSTRACT into accurate, "
            "natural academic English. Preserve all technical terms, algorithms, acronyms, and numbers exactly. "
            'Return STRICT JSON ONLY: {"title_en": "...", "abstract_en": "..."}'
        )
        interaction = client.interactions.create(
            model=GEMINI_FAST_MODEL,
            system_instruction=prompt,
            input=json.dumps({"title_id": norm_title, "abstract_id": abstract_id}, ensure_ascii=False),
            generation_config={"max_output_tokens": 1200},
            store=False,
        )
        raw = (interaction.output_text or "").strip()
        m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            t_en = clean_scientific_text(parsed.get("title_en", ""), is_abstract=False)
            a_en = clean_scientific_text(parsed.get("abstract_en", ""), is_abstract=True)
            if len(t_en) >= 5 and len(a_en.split()) >= 40:
                return t_en, a_en
    except Exception:
        pass
    return norm_title, abstract_id


def audit_clean_anomalies(row: dict[str, Any]) -> list[str]:
    """Automated Quality Gate matching Bab III Subbab 3.6 anomaly detectors."""
    failed: list[str] = []
    title = str(row.get("title", "") or "").strip()
    abstract = str(row.get("abstract", "") or "").strip()
    sbert_text = str(row.get("sbert_input_text", "") or "").strip()
    current_year = datetime.now(timezone.utc).year

    if not row.get("openalex_id"):
        failed.append("missing_openalex_id")
    if len(title) < 5:
        failed.append("invalid_or_empty_title")
    wc = word_count(abstract)
    if wc < MIN_ABSTRACT_WORDS or wc > MAX_ABSTRACT_WORDS:
        failed.append(f"abstract_word_count_out_of_range_{wc}")
    if len(sbert_text) < 120:
        failed.append("sbert_input_too_short")
    yr = int(row.get("publication_year", 0) or 0)
    if yr < 2021 or yr > current_year:
        failed.append(f"year_out_of_scope_{yr}")

    for field_name, val in [("title", title), ("abstract", abstract)]:
        if RE_HTML_TAG.search(val):
            failed.append(f"A03_html_jats_residual_{field_name}")
        if RE_MOJIBAKE_DETECT.search(val):
            failed.append(f"A02_mojibake_residual_{field_name}")
        if RE_URL.search(val):
            failed.append(f"A09_url_residual_{field_name}")
        if RE_EMAIL.search(val):
            failed.append(f"A09_email_residual_{field_name}")
        if RE_CONTROL_CHARS.search(val):
            failed.append(f"A01_control_char_{field_name}")
        if "  " in val:
            failed.append(f"A08_double_whitespace_{field_name}")
        if RE_PUBLISHER_TAIL.search(val):
            failed.append(f"A13_copyright_tail_{field_name}")

    return sorted(set(failed))


def reconstruct_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inv_index.items():
        for pos in positions:
            pos_map[int(pos)] = str(word)
    if not pos_map:
        return ""
    return " ".join(pos_map[i] for i in sorted(pos_map.keys()))


def normalize_doi(raw_doi: str | None) -> str:
    if not raw_doi:
        return ""
    d = str(raw_doi).strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d, flags=re.IGNORECASE)
    return d.strip().rstrip(".,;").lower()


def _is_preprint_source(source_obj: dict[str, Any]) -> bool:
    s_type = str(source_obj.get("type") or "").strip().lower()
    s_name = str(source_obj.get("display_name") or "").strip().lower()
    if s_type in {"repository", "preprint"}:
        return True
    return any(kw in s_name for kw in PREPRINT_REPO_KEYWORDS)


def extract_verified_location(work: dict[str, Any]) -> dict[str, Any] | None:
    """Select verified publishedVersion/acceptedVersion location with ISSN and non-preprint venue."""
    candidates: list[tuple[str, dict[str, Any]]] = []
    if work.get("primary_location"):
        candidates.append(("primary_location", work["primary_location"]))
    if work.get("best_oa_location"):
        candidates.append(("best_oa_location", work["best_oa_location"]))
    for loc in (work.get("locations") or []):
        candidates.append(("locations", loc))

    for role, loc in candidates:
        if not isinstance(loc, dict):
            continue
        version = str(loc.get("version") or "").strip()
        if version not in ALLOWED_VERSIONS:
            continue
        src = loc.get("source") or {}
        if not src:
            continue
        s_type = str(src.get("type") or "").strip().lower()
        if s_type not in ALLOWED_SOURCE_TYPES:
            continue
        if _is_preprint_source(src):
            continue
        src_id = str(src.get("id") or "").strip()
        src_name = str(src.get("display_name") or "").strip()
        issn_l = str(src.get("issn_l") or "").strip()
        issns = [str(x).strip() for x in (src.get("issn") or []) if str(x).strip()]
        if not issn_l and issns:
            issn_l = issns[0]
        if not issns and issn_l:
            issns = [issn_l]
        if not (src_id and src_name and issn_l and issns):
            continue
        return {
            "role": role,
            "version": version,
            "raw_type": str(loc.get("raw_type") or work.get("type") or "article").strip(),
            "source_id": src_id,
            "source_name": src_name,
            "source_type": s_type,
            "source_is_preprint_repository": False,
            "source_issn_l": issn_l,
            "source_issn": issns,
            "source_publisher": str(src.get("host_organization_name") or "").strip(),
            "landing_page_url": str(loc.get("landing_page_url") or "").strip(),
            "pdf_url": str(loc.get("pdf_url") or "").strip(),
            "license": str(loc.get("license") or "").strip(),
        }
    return None


def fetch_doi_crosscheck_metadata(doi: str) -> dict[str, Any]:
    """Fetch authoritative DOI metadata (title + subtitle + abstract + publisher) from Crossref or DataCite."""
    headers = {"User-Agent": f"ResearchMateDataCollector/2.0 (mailto:{OPENALEX_CONTACT_EMAIL})"}
    result: dict[str, Any] = {
        "verified": False,
        "source": "",
        "title": "",
        "abstract": "",
        "publisher": "",
    }
    if not doi:
        return result

    # 1. Crossref
    try:
        resp = requests.get(f"https://api.crossref.org/works/{doi}", headers=headers, timeout=10)
        if resp.status_code == 200:
            msg = resp.json().get("message", {})
            titles = msg.get("title") or []
            subtitles = msg.get("subtitle") or []
            base_t = str(titles[0]).strip() if titles else ""
            sub_t = str(subtitles[0]).strip() if subtitles else ""
            full_t = f"{base_t}: {sub_t}" if (base_t and sub_t and sub_t.lower() not in base_t.lower()) else base_t
            raw_abs = str(msg.get("abstract") or "").strip()
            result.update(
                {
                    "verified": bool(full_t),
                    "source": "Crossref",
                    "title": clean_scientific_text(full_t, is_abstract=False),
                    "abstract": clean_scientific_text(raw_abs, is_abstract=True),
                    "publisher": clean_scientific_text(str(msg.get("publisher") or ""), is_abstract=False),
                }
            )
            return result
    except Exception:
        pass

    # 2. DataCite fallback
    try:
        resp = requests.get(f"https://api.datacite.org/dois/{doi}", headers=headers, timeout=10)
        if resp.status_code == 200:
            attrs = resp.json().get("data", {}).get("attributes", {})
            titles = attrs.get("titles") or []
            main_t, sub_t = "", ""
            for item in titles:
                t_val = str(item.get("title") or "").strip()
                if str(item.get("titleType") or "").lower() == "subtitle":
                    sub_t = t_val
                elif not main_t:
                    main_t = t_val
            full_t = f"{main_t}: {sub_t}" if (main_t and sub_t) else main_t
            raw_abs = ""
            for desc in (attrs.get("descriptions") or []):
                if str(desc.get("descriptionType") or "").lower() == "abstract" and desc.get("description"):
                    raw_abs = str(desc["description"]).strip()
                    break
            result.update(
                {
                    "verified": bool(full_t),
                    "source": "DataCite",
                    "title": clean_scientific_text(full_t, is_abstract=False),
                    "abstract": clean_scientific_text(raw_abs, is_abstract=True),
                    "publisher": clean_scientific_text(str(attrs.get("publisher") or ""), is_abstract=False),
                }
            )
            return result
    except Exception:
        pass

    return result


def validate_strict_57_record(record_57: dict[str, Any]) -> list[str]:
    """Ensure ALL non-OA columns in the 57-column Papers schema are strictly populated."""
    missing: list[str] = []
    for col in PAPERS_57_HEADERS:
        if col in OA_OPTIONAL_COLS:
            continue
        val = record_57.get(col)
        if val is None:
            missing.append(f"missing_57_{col}")
        elif isinstance(val, str) and (not val.strip() or val.strip() in {"[]", "{}"}):
            missing.append(f"empty_57_{col}")
    return missing


def _append_to_google_sheets(
    raw_57_rows: list[dict[str, Any]],
    clean_14_rows: list[dict[str, Any]],
    quarantine_rows: list[dict[str, Any]],
) -> tuple[int, int, str]:
    """Append verified 57-col records to `Papers` and 14-col records to `Preprocesing_Papers`."""
    sa_info = load_google_service_account_info()
    if not sa_info:
        return 0, 0, "Service Account JSON belum dipasang (sinkronisasi tersimpan di ChromaDB lokal)."

    try:
        import gspread
        from google.oauth2.service_account import Credentials

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds = Credentials.from_service_account_info(sa_info, scopes=scopes)
        gc = gspread.authorize(creds)
        sh = gc.open_by_key(GOOGLE_SPREADSHEET_ID)

        raw_appended = 0
        clean_appended = 0

        if raw_57_rows:
            ws_raw = sh.worksheet(GOOGLE_SHEET_RAW_TAB)
            raw_headers = ws_raw.row_values(1) or PAPERS_57_HEADERS
            matrix_raw = [
                [
                    str(r.get(h, "")) if not isinstance(r.get(h), bool) else ("TRUE" if r.get(h) else "FALSE")
                    for h in raw_headers
                ]
                for r in raw_57_rows
            ]
            ws_raw.append_rows(matrix_raw, value_input_option="RAW")
            raw_appended = len(matrix_raw)

        if clean_14_rows:
            ws_clean = sh.worksheet(GOOGLE_SHEET_CLEAN_TAB)
            clean_headers = ws_clean.row_values(1) or EXPECTED_14_COLS
            matrix_clean = [[str(r.get(col, "")) for col in clean_headers] for r in clean_14_rows]
            ws_clean.append_rows(matrix_clean, value_input_option="RAW")
            clean_appended = len(matrix_clean)

        if quarantine_rows:
            try:
                ws_q = sh.worksheet(GOOGLE_SHEET_QUARANTINE_TAB)
            except Exception:
                ws_q = sh.add_worksheet(title=GOOGLE_SHEET_QUARANTINE_TAB, rows=500, cols=7)
                ws_q.append_row(
                    ["run_id", "openalex_id", "title", "doi", "publication_year", "failed_reasons", "created_at"],
                    value_input_option="RAW",
                )
            matrix_q = [
                [
                    str(q["run_id"]),
                    str(q["openalex_id"]),
                    str(q["title"]),
                    str(q["doi"]),
                    str(q["publication_year"]),
                    str(q["failed_reasons"]),
                    str(q["created_at"]),
                ]
                for q in quarantine_rows
            ]
            ws_q.append_rows(matrix_q, value_input_option="RAW")

        return raw_appended, clean_appended, "Sinkronisasi dual-tab Google Sheets (57 kolom Papers + 14 kolom Preprocesing_Papers) berhasil."
    except Exception as exc:
        root_err = exc.__cause__ or exc
        return 0, 0, f"Gagal menulis ke Google Sheets ({type(exc).__name__}): {str(root_err)[:260]}"


def get_sync_live_state() -> dict[str, Any]:
    return dict(_sync_live_state)


def execute_incremental_sync(
    from_date: str | None = None,
    batch_limit: int = 25,
    trigger_type: str = "manual",
) -> dict[str, Any]:
    """Run strict end-to-end incremental OpenAlex + Crossref/DataCite 57-col crosscheck -> Bab III clean -> DB + Vector + Dual-Tab Sheets."""
    if not _sync_lock.acquire(blocking=False):
        return {"status": "already_running", "run_id": _sync_live_state.get("run_id")}

    now_utc = datetime.now(timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")
    current_year = now_utc.year

    run_id = f"sync_{now_utc.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    started_at = now_utc.isoformat()
    effective_from = (from_date or get_setting("last_sync_from_date", "")).strip()
    if not effective_from or effective_from > today_str:
        effective_from = (now_utc - timedelta(days=45)).strftime("%Y-%m-%d")

    _sync_live_state.update(
        {
            "running": True,
            "run_id": run_id,
            "stage": "fetching_openalex",
            "detail": f"Mengambil kandidat publikasi Computer Science ({effective_from} s.d. {today_str})...",
            "progress_pct": 10,
        }
    )

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO sync_runs(run_id, started_at, trigger_type, status, from_date)
            VALUES (?, ?, ?, 'running', ?)
            """,
            (run_id, started_at, trigger_type, effective_from),
        )
        existing_ids = {r[0] for r in conn.execute("SELECT openalex_id FROM papers").fetchall()}
        existing_dois = {r[0].lower() for r in conn.execute("SELECT doi FROM papers WHERE doi != ''").fetchall()}
        conn.commit()

    fetched_count = 0
    duplicate_skipped = 0
    raw_57_accepted: list[dict[str, Any]] = []
    clean_14_accepted: list[dict[str, Any]] = []
    quarantine_rows: list[dict[str, Any]] = []
    notes_parts: list[str] = []

    try:
        # Dynamically scale pages scanned to reliably reach batch_limit under strict 2-source crosscheck
        max_pages = max(6, (batch_limit // 5) + 2)
        for page_num in range(1, max_pages + 1):
            if len(clean_14_accepted) >= batch_limit:
                break

            params = {
                "filter": (
                    f"from_publication_date:{effective_from},"
                    f"to_publication_date:{today_str},"
                    f"publication_year:2021-{current_year},"
                    "primary_topic.field.id:17,"
                    "language:en|id,"
                    "has_abstract:true,"
                    "has_doi:true,"
                    "is_retracted:false,"
                    "is_paratext:false,"
                    "type:article|review|conference-paper"
                ),
                "sort": "publication_date:desc",
                "per-page": 50,
                "page": page_num,
                "mailto": OPENALEX_CONTACT_EMAIL,
            }
            resp = requests.get("https://api.openalex.org/works", params=params, timeout=20)
            resp.raise_for_status()
            works = resp.json().get("results") or []
            if not works:
                break
            fetched_count += len(works)

            _sync_live_state.update(
                {
                    "stage": "verifying_and_cleaning",
                    "detail": f"Halaman {page_num}: crosscheck OpenAlex vs Crossref/DataCite ({len(clean_14_accepted)}/{batch_limit} lolos)...",
                    "progress_pct": min(70, 15 + page_num * 10),
                }
            )

            for work in works:
                if len(clean_14_accepted) >= batch_limit:
                    break

                oa_id = str(work.get("id") or "").strip()
                doi = normalize_doi(work.get("doi"))
                if not oa_id or oa_id in existing_ids or (doi and doi in existing_dois):
                    duplicate_skipped += 1
                    continue

                reject_reasons: list[str] = []

                # 1. Strict date & year guard (ZERO future 2027+ papers!)
                pub_year = int(work.get("publication_year") or 0)
                pub_date = str(work.get("publication_date") or "").strip()
                if pub_year < 2021 or pub_year > current_year:
                    reject_reasons.append(f"invalid_publication_year_{pub_year}")
                if not pub_date or pub_date > today_str:
                    reject_reasons.append(f"future_or_missing_publication_date_{pub_date}")

                # 2. Scope & OpenAlex primary topic hierarchy check
                work_type = str(work.get("type") or "").strip().lower()
                if work_type not in ALLOWED_WORK_TYPES:
                    reject_reasons.append(f"unsupported_work_type_{work_type}")

                pt = work.get("primary_topic") or {}
                primary_topic_name = str(pt.get("display_name") or "").strip()
                primary_subfield_name = str((pt.get("subfield") or {}).get("display_name") or "").strip()
                primary_field_obj = pt.get("field") or {}
                primary_field_name = str(primary_field_obj.get("display_name") or "").strip()
                primary_field_id = str(primary_field_obj.get("id") or "")
                primary_domain_name = str((pt.get("domain") or {}).get("display_name") or "").strip()
                if not primary_field_id.endswith("/17"):
                    reject_reasons.append("not_computer_science_field_17")
                if not all([primary_topic_name, primary_subfield_name, primary_field_name, primary_domain_name]):
                    reject_reasons.append("incomplete_primary_topic_hierarchy")

                topics_list = [
                    str(t.get("display_name") or "").strip()
                    for t in (work.get("topics") or [])
                    if str(t.get("display_name") or "").strip()
                ]
                if not topics_list and primary_topic_name:
                    topics_list = [primary_topic_name]

                # 3. Authors check
                authors_list = [
                    str((a.get("author") or {}).get("display_name") or "").strip()
                    for a in (work.get("authorships") or [])
                    if str((a.get("author") or {}).get("display_name") or "").strip()
                ]
                if not authors_list:
                    reject_reasons.append("missing_authors")

                # 4. Verified published/accepted venue + ISSN + no preprint check
                loc_info = extract_verified_location(work)
                if loc_info is None:
                    reject_reasons.append("unverified_venue_or_preprint_or_missing_issn")

                # 5. Raw title & abstract length check
                oa_title_raw = clean_scientific_text(str(work.get("title") or ""), is_abstract=False)
                oa_abs_raw = clean_scientific_text(reconstruct_abstract(work.get("abstract_inverted_index")), is_abstract=True)
                oa_abs_wc = word_count(oa_abs_raw)
                if not oa_title_raw:
                    reject_reasons.append("missing_title")
                if oa_abs_wc < MIN_ABSTRACT_WORDS or oa_abs_wc > MAX_ABSTRACT_WORDS:
                    reject_reasons.append(f"openalex_abstract_word_count_{oa_abs_wc}")

                # Fast reject before hitting external Crossref/DataCite API
                if reject_reasons:
                    quarantine_rows.append(
                        {
                            "run_id": run_id,
                            "openalex_id": oa_id,
                            "title": oa_title_raw[:250],
                            "doi": doi,
                            "publication_year": pub_year,
                            "failed_reasons": "; ".join(sorted(set(reject_reasons))),
                            "raw_payload_json": json.dumps({"openalex_id": oa_id, "doi": doi, "year": pub_year}),
                            "created_at": utc_now_iso(),
                        }
                    )
                    continue

                # 6. Cross-Verification with Crossref / DataCite (Title + Abstract + Publisher)
                doi_meta = fetch_doi_crosscheck_metadata(doi)
                if not doi_meta["verified"]:
                    reject_reasons.append("doi_not_found_in_crossref_or_datacite")

                doi_title = doi_meta["title"]
                doi_abs = doi_meta["abstract"]
                doi_publisher = doi_meta["publisher"]

                # Recover truncated colon subtitle (A12) if OpenAlex title is short and DOI title has full subtitle
                final_raw_title = oa_title_raw
                if len(title_tokens(oa_title_raw)) <= 3 and len(title_tokens(doi_title)) > len(title_tokens(oa_title_raw)):
                    final_raw_title = doi_title

                title_sim = compute_text_similarity(final_raw_title, doi_title) if doi_title else 0.0
                title_thresh = (
                    SHORT_TITLE_SIMILARITY_THRESHOLD
                    if (len(final_raw_title) <= 20 or len(title_tokens(final_raw_title)) <= 2)
                    else DOI_TITLE_SIMILARITY_THRESHOLD
                )
                if title_sim < title_thresh:
                    reject_reasons.append(f"doi_title_similarity_below_threshold_{title_sim}")

                # Abstract 2-source crosscheck
                if not doi_abs:
                    reject_reasons.append("doi_metadata_missing_abstract_for_crosscheck")
                    abs_sim = 0.0
                else:
                    abs_sim = compute_text_similarity(oa_abs_raw, doi_abs)
                    if abs_sim < ABSTRACT_SIMILARITY_THRESHOLD:
                        reject_reasons.append(f"abstract_crosscheck_mismatch_{abs_sim}")

                # Select cleanest verified abstract
                if RE_MOJIBAKE_DETECT.search(oa_abs_raw) and doi_abs and not RE_MOJIBAKE_DETECT.search(doi_abs):
                    selected_abstract = doi_abs
                    abstract_src = doi_meta["source"]
                else:
                    selected_abstract = oa_abs_raw
                    abstract_src = "OpenAlex"

                # 7. Language verification via langdetect
                det_lang, det_conf = detect_language_strict(selected_abstract)
                if det_lang not in ALLOWED_LANGUAGES:
                    reject_reasons.append(f"unsupported_abstract_language_{det_lang}")
                elif det_conf < LANGUAGE_CONFIDENCE_THRESHOLD:
                    reject_reasons.append(f"abstract_language_low_confidence_{det_conf}")

                # 8. Publisher reconciliation
                assert loc_info is not None
                src_publisher = clean_scientific_text(loc_info["source_publisher"], is_abstract=False)
                if doi_publisher:
                    pub_verified = doi_publisher
                    pub_source = doi_meta["source"]
                elif src_publisher:
                    pub_verified = src_publisher
                    pub_source = "OpenAlex"
                else:
                    pub_verified = ""
                    pub_source = ""
                    reject_reasons.append("missing_verified_publisher")
                if not src_publisher:
                    src_publisher = pub_verified
                if not doi_publisher:
                    doi_publisher = pub_verified

                # 9. Open Access metadata (only OA fields are optional when is_open_access == False)
                oa_obj = work.get("open_access") or {}
                best_oa = work.get("best_oa_location") or {}
                is_oa = bool(oa_obj.get("is_oa", False))
                oa_url = str(
                    best_oa.get("pdf_url") or best_oa.get("landing_page_url") or oa_obj.get("oa_url") or ""
                ).strip()
                oa_landing = str(best_oa.get("landing_page_url") or loc_info["landing_page_url"] or "").strip()
                oa_pdf = str(best_oa.get("pdf_url") or loc_info["pdf_url"] or "").strip()
                oa_license = str(best_oa.get("license") or loc_info["license"] or "").strip()
                if not is_oa:
                    oa_license = oa_license or "NOT_APPLICABLE_NON_OA"
                elif not oa_license or oa_license == "NOT_APPLICABLE_NON_OA":
                    reject_reasons.append("open_access_true_without_valid_license")

                updated_date = str(work.get("updated_date") or today_str).strip()
                lang_openalex = str(work.get("language") or det_lang).strip().lower()

                # 10. Assemble EXACT 57-column record for tab `Papers`
                record_57: dict[str, Any] = {
                    "openalex_id": oa_id,
                    "title": final_raw_title,
                    "title_token_count": len(title_tokens(final_raw_title)),
                    "title_length_flag": get_title_length_flag(final_raw_title),
                    "doi": doi,
                    "doi_metadata_source": doi_meta["source"],
                    "doi_verification_status": "VERIFIED_MATCH",
                    "doi_metadata_title": doi_title,
                    "doi_title_similarity": title_sim,
                    "doi_publisher": doi_publisher,
                    "publication_year": pub_year,
                    "publication_date": pub_date,
                    "work_type": work_type,
                    "raw_type": loc_info["raw_type"],
                    "language": det_lang,
                    "language_openalex": lang_openalex,
                    "language_confidence": det_conf,
                    "authors": json.dumps(authors_list, ensure_ascii=False),
                    "author_count": len(authors_list),
                    "primary_topic": primary_topic_name,
                    "primary_domain": primary_domain_name,
                    "primary_field": primary_field_name,
                    "primary_subfield": primary_subfield_name,
                    "topics": json.dumps(topics_list, ensure_ascii=False),
                    "cited_by_count": int(work.get("cited_by_count") or 0),
                    "is_retracted": bool(work.get("is_retracted", False)),
                    "is_paratext": bool(work.get("is_paratext", False)),
                    "source_id": loc_info["source_id"],
                    "source_name": loc_info["source_name"],
                    "source_type": loc_info["source_type"],
                    "source_is_preprint_repository": False,
                    "preprint_verification_status": "PUBLISHED_OR_ACCEPTED_VERSION_CONFIRMED",
                    "source_location_role": loc_info["role"],
                    "source_issn_l": loc_info["source_issn_l"],
                    "source_issn": json.dumps(loc_info["source_issn"], ensure_ascii=False),
                    "source_publisher": src_publisher,
                    "publisher_name_verified": pub_verified,
                    "publisher_name_source": pub_source,
                    "publication_version": loc_info["version"],
                    "source_raw_type": loc_info["raw_type"],
                    "is_open_access": is_oa,
                    "oa_url": oa_url,
                    "oa_landing_page_url": oa_landing,
                    "oa_pdf_url": oa_pdf,
                    "oa_license": oa_license,
                    "abstract": selected_abstract,
                    "abstract_source": abstract_src,
                    "abstract_verification_status": "VERIFIED_CROSSCHECK_MATCH",
                    "abstract_word_count": word_count(selected_abstract),
                    "abstract_language": det_lang,
                    "abstract_language_confidence": det_conf,
                    "abstract_quality_status": "PASS",
                    "scope_relevance_flag": SCOPE_RELEVANCE_FLAG_VALUE,
                    "search_scope": SEARCH_SCOPE_DESC,
                    "updated_date": updated_date,
                    "collected_at": utc_now_iso(),
                    "run_id": run_id,
                }

                # Strictly assert ALL non-OA columns in 57-col schema are filled
                reject_reasons.extend(validate_strict_57_record(record_57))

                # 11. Bab III Preprocessing -> 14-column record for `Preprocesing_Papers` & SQLite
                clean_title = clean_scientific_text(final_raw_title, is_abstract=False)
                clean_abstract = clean_scientific_text(selected_abstract, is_abstract=True)
                if det_lang == "id":
                    title_en, abstract_en = translate_id_to_en(clean_title, clean_abstract)
                    title_en = clean_scientific_text(title_en, is_abstract=False)
                    abstract_en = clean_scientific_text(abstract_en, is_abstract=True)
                else:
                    title_en, abstract_en = clean_title, clean_abstract

                sbert_input = f"{title_en}. {abstract_en}".strip()
                clean_14_record = {
                    "openalex_id": oa_id,
                    "sbert_input_text": sbert_input,
                    "title": clean_title,
                    "abstract": clean_abstract,
                    "doi": doi,
                    "oa_url": oa_url or (f"https://doi.org/{doi}" if doi else ""),
                    "authors": "; ".join(authors_list[:15]),
                    "publication_year": pub_year,
                    "cited_by_count": int(work.get("cited_by_count") or 0),
                    "work_type": work_type,
                    "source_name": loc_info["source_name"],
                    "publisher_name_verified": pub_verified,
                    "language": det_lang,
                    "primary_subfield": primary_subfield_name,
                }

                reject_reasons.extend(audit_clean_anomalies(clean_14_record))

                if reject_reasons:
                    quarantine_rows.append(
                        {
                            "run_id": run_id,
                            "openalex_id": oa_id,
                            "title": clean_title[:250],
                            "doi": doi,
                            "publication_year": pub_year,
                            "failed_reasons": "; ".join(sorted(set(reject_reasons))),
                            "raw_payload_json": json.dumps({"openalex_id": oa_id, "doi": doi, "year": pub_year}),
                            "created_at": utc_now_iso(),
                        }
                    )
                else:
                    raw_57_accepted.append(record_57)
                    clean_14_accepted.append(clean_14_record)
                    existing_ids.add(oa_id)
                    if doi:
                        existing_dois.add(doi)

        # Encode SBERT embeddings + assign BERTopic centroids + upsert SQLite & live vectors
        if clean_14_accepted:
            _sync_live_state.update(
                {
                    "stage": "embedding_and_indexing",
                    "detail": f"Menghitung embedding & memetakan topik untuk {len(clean_14_accepted)} paper terverifikasi...",
                    "progress_pct": 78,
                }
            )
            texts = [r["sbert_input_text"] for r in clean_14_accepted]
            new_vecs = vector_store.encode_nonblocking(texts)
            new_vec_indices = vector_store.append_vectors(new_vecs)

            now_iso = utc_now_iso()
            chroma_records: list[dict[str, Any]] = []
            with get_db() as conn:
                topic_meta = {
                    int(r["topic_id"]): (r["raw_label"], r["keywords"])
                    for r in conn.execute("SELECT topic_id, raw_label, keywords FROM topics").fetchall()
                }

                for row_rec, vec, vidx in zip(clean_14_accepted, new_vecs, new_vec_indices):
                    tid, sim_score, ux, uy = vector_store.assign_topic(vec)
                    raw_lbl, kw_str = topic_meta.get(tid, ("-1_outlier", ""))
                    chroma_records.append({**row_rec, "topic_id": tid, "vector_idx": vidx})
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO papers (
                            vector_idx, openalex_id, sbert_input_text, title, abstract, doi, oa_url,
                            authors, publication_year, cited_by_count, work_type, source_name,
                            publisher_name_verified, language, primary_subfield, topic_id,
                            topic_label, topic_keywords, umap_x, umap_y, source_origin, ingested_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'dynamic_sync', ?)
                        """,
                        (
                            vidx,
                            row_rec["openalex_id"],
                            row_rec["sbert_input_text"],
                            row_rec["title"],
                            row_rec["abstract"],
                            row_rec["doi"],
                            row_rec["oa_url"],
                            row_rec["authors"],
                            row_rec["publication_year"],
                            row_rec["cited_by_count"],
                            row_rec["work_type"],
                            row_rec["source_name"],
                            row_rec["publisher_name_verified"],
                            row_rec["language"],
                            row_rec["primary_subfield"],
                            tid,
                            raw_lbl,
                            kw_str,
                            ux,
                            uy,
                            now_iso,
                        ),
                    )
                    if tid >= 0:
                        conn.execute(
                            "UPDATE topics SET doc_count = doc_count + 1, recent_count = recent_count + 1 WHERE topic_id = ?",
                            (tid,),
                        )
                        conn.execute(
                            """
                            INSERT INTO topic_trends(topic_id, year, frequency, words) VALUES (?, ?, 1, ?)
                            ON CONFLICT(topic_id, year) DO UPDATE SET frequency = frequency + 1
                            """,
                            (tid, row_rec["publication_year"], kw_str[:120]),
                        )
                conn.commit()
            vector_store.upsert_papers_to_chroma(chroma_records, new_vecs)

        # Persist quarantined papers
        if quarantine_rows:
            with get_db() as conn:
                conn.executemany(
                    """
                    INSERT INTO quarantine_papers(run_id, openalex_id, title, doi, publication_year, failed_reasons, raw_payload_json, created_at)
                    VALUES (:run_id, :openalex_id, :title, :doi, :publication_year, :failed_reasons, :raw_payload_json, :created_at)
                    """,
                    quarantine_rows,
                )
                conn.commit()

        # Dual-tab Google Sheets append (exact 57-col Papers + 14-col Preprocesing_Papers)
        _sync_live_state.update(
            {
                "stage": "syncing_google_sheets",
                "detail": "Menyinkronkan ke tab Papers (57 kolom) & Preprocesing_Papers (14 kolom)...",
                "progress_pct": 90,
            }
        )
        sheets_raw_n, sheets_clean_n, sheets_note = _append_to_google_sheets(
            raw_57_accepted, clean_14_accepted, quarantine_rows
        )
        notes_parts.append(sheets_note)

        # Auto-Emerging Topic Discovery (from outlier pool -1) + Recalculate exact topic growth rates
        from .topic_evolution import discover_emerging_topics, recalculate_all_topic_metrics

        _sync_live_state.update(
            {
                "stage": "emerging_topic_discovery",
                "detail": "Memeriksa kolam outlier (-1) untuk kelahiran topik baru & memperbarui metrik tren...",
                "progress_pct": 94,
            }
        )
        emerging_topics = discover_emerging_topics(min_cluster_size=25, min_internal_cosine=0.62)
        recalc_stats = recalculate_all_topic_metrics()
        if emerging_topics:
            names = ", ".join(f"T{t['topic_id']} ({t['display_name']})" for t in emerging_topics)
            notes_parts.append(f"Topik baru lahir otomatis: {names}")

        # Update last_sync_from_date
        set_setting("last_sync_from_date", today_str)

        finished_at = utc_now_iso()
        with get_db() as conn:
            conn.execute(
                """
                UPDATE sync_runs
                SET finished_at = ?, status = 'completed', fetched_count = ?, accepted_count = ?,
                    quarantined_count = ?, duplicate_skipped = ?, sheets_raw_appended = ?,
                    sheets_clean_appended = ?, notes = ?
                WHERE run_id = ?
                """,
                (
                    finished_at,
                    fetched_count,
                    len(clean_14_accepted),
                    len(quarantine_rows),
                    duplicate_skipped,
                    sheets_raw_n,
                    sheets_clean_n,
                    " | ".join(notes_parts),
                    run_id,
                ),
            )
            conn.commit()

        return {
            "run_id": run_id,
            "status": "completed",
            "date_window": f"{effective_from} to {today_str}",
            "fetched_count": fetched_count,
            "accepted_count": len(clean_14_accepted),
            "quarantined_count": len(quarantine_rows),
            "duplicate_skipped": duplicate_skipped,
            "sheets_raw_appended": sheets_raw_n,
            "sheets_clean_appended": sheets_clean_n,
            "emerging_topics_created": emerging_topics,
            "topics_recalculated": recalc_stats["topics_recalculated"],
            "notes": " | ".join(notes_parts),
        }

    except Exception as exc:
        err_msg = str(exc)
        with get_db() as conn:
            conn.execute(
                "UPDATE sync_runs SET finished_at = ?, status = 'failed', notes = ? WHERE run_id = ?",
                (utc_now_iso(), err_msg[:500], run_id),
            )
            conn.commit()
        return {"run_id": run_id, "status": "failed", "error": err_msg}

    finally:
        _sync_live_state.update({"running": False, "stage": "idle", "detail": "", "progress_pct": 100})
        _sync_lock.release()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="ResearchMate Strict 57-Column Incremental Sync CLI")
    parser.add_argument("--from-date", type=str, default=None, help="YYYY-MM-DD start date filter")
    parser.add_argument("--limit", type=int, default=10, help="Max new accepted papers per run")
    args = parser.parse_args()

    vector_store.load_index()
    summary = execute_incremental_sync(from_date=args.from_date, batch_limit=args.limit, trigger_type="cli_cron")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
