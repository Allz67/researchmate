"""Configuration and domain constants for ResearchMate."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

APP_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(APP_ROOT / ".env")


def _resolve_path(raw: str, default_rel: str) -> Path:
    val = (raw or default_rel).strip()
    p = Path(val)
    return p if p.is_absolute() else (BACKEND_DIR / p).resolve()


GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_CHAT_MODEL: str = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_FAST_MODEL: str = os.getenv("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite").strip()

ARTIFACTS_DIR: Path = _resolve_path(os.getenv("ARTIFACTS_DIR", ""), "../../bertopic_artifacts")
DATA_DIR: Path = _resolve_path(os.getenv("DATA_DIR", ""), "./data")
SQLITE_DB_PATH: Path = _resolve_path(os.getenv("SQLITE_DB_PATH", ""), "./data/researchmate.db")

# ChromaDB Vector Store configuration (PersistentClient by default; CloudClient if CHROMA_API_KEY is set)
CHROMA_PERSIST_DIR: Path = _resolve_path(os.getenv("CHROMA_PERSIST_DIR", ""), "./data/chroma_db")
CHROMA_COLLECTION_NAME: str = os.getenv("CHROMA_COLLECTION_NAME", "researchmate_papers").strip()
CHROMA_API_KEY: str = os.getenv("CHROMA_API_KEY", "").strip()
CHROMA_TENANT: str = os.getenv("CHROMA_TENANT", "").strip()
CHROMA_DATABASE: str = os.getenv("CHROMA_DATABASE", "researchmate").strip()
CHROMA_CLOUD_HOST: str = os.getenv("CHROMA_CLOUD_HOST", "").strip()

SBERT_MODEL_NAME: str = os.getenv("SBERT_MODEL_NAME", "sentence-transformers/all-mpnet-base-v2").strip()
ENABLE_LOCAL_SBERT: bool = os.getenv("ENABLE_LOCAL_SBERT", "true").lower() == "true"
LOW_MEMORY_MODE: bool = os.getenv("LOW_MEMORY_MODE", "false").lower() == "true"
HF_TOKEN: str = os.getenv("HF_TOKEN", "").strip()
OUTLIER_COSINE_THRESHOLD: float = float(os.getenv("OUTLIER_COSINE_THRESHOLD", "0.45"))

GOOGLE_SPREADSHEET_ID: str = os.getenv("GOOGLE_SPREADSHEET_ID", "1YoKLcuNnKPBvfinOli9paU4TNnvq1HRDM8LqxEKryvE").strip()
GOOGLE_SHEET_RAW_TAB: str = os.getenv("GOOGLE_SHEET_RAW_TAB", "Papers").strip()
GOOGLE_SHEET_CLEAN_TAB: str = os.getenv("GOOGLE_SHEET_CLEAN_TAB", "Preprocesing_Papers").strip()
GOOGLE_SHEET_QUARANTINE_TAB: str = os.getenv("GOOGLE_SHEET_QUARANTINE_TAB", "Preprocess_Quarantine").strip()
GOOGLE_SERVICE_ACCOUNT_JSON: Path = _resolve_path(os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", ""), "./service_account.json")
GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT: str = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT", "").strip()
OPENALEX_CONTACT_EMAIL: str = os.getenv("OPENALEX_CONTACT_EMAIL", "researchmate@example.com").strip()


def has_google_service_account() -> bool:
    return bool(GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT) or GOOGLE_SERVICE_ACCOUNT_JSON.exists()


def load_google_service_account_info() -> dict | None:
    import json as _json

    if GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT:
        return _json.loads(GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT)
    if GOOGLE_SERVICE_ACCOUNT_JSON.exists():
        return _json.loads(GOOGLE_SERVICE_ACCOUNT_JSON.read_text(encoding="utf-8"))
    return None

SYNC_SCHEDULER_ENABLED: bool = os.getenv("SYNC_SCHEDULER_ENABLED", "false").lower() == "true"
SYNC_CRON_DAY_OF_WEEK: str = os.getenv("SYNC_CRON_DAY_OF_WEEK", "sun").strip()
SYNC_CRON_HOUR: int = int(os.getenv("SYNC_CRON_HOUR", "2"))
SYNC_CRON_MINUTE: int = int(os.getenv("SYNC_CRON_MINUTE", "0"))
SYNC_BATCH_LIMIT: int = int(os.getenv("SYNC_BATCH_LIMIT", "30"))

BACKEND_HOST: str = os.getenv("BACKEND_HOST", "127.0.0.1").strip()
BACKEND_PORT: int = int(os.getenv("BACKEND_PORT", "8000"))
CORS_ORIGINS: list[str] = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()
]

EXPECTED_14_COLS: list[str] = [
    "openalex_id",
    "sbert_input_text",
    "title",
    "abstract",
    "doi",
    "oa_url",
    "authors",
    "publication_year",
    "cited_by_count",
    "work_type",
    "source_name",
    "publisher_name_verified",
    "language",
    "primary_subfield",
]

# Curated human-readable titles for all 60 BERTopic clusters (mapped 1-to-1 from c-TF-IDF MMR keywords)
TOPIC_DISPLAY_NAMES: dict[int, str] = {
    -1: "Outlier / Cross-Disciplinary Niche",
    0: "Quantum Computing & Quantum Circuits",
    1: "Virtual & Augmented Reality (VR/AR)",
    2: "Large Language Models & Knowledge Graphs",
    3: "AI Ethics, Governance & Responsible AI",
    4: "Network Intrusion & DDoS Detection (IDS)",
    5: "Software Engineering & Code Generation",
    6: "Blockchain & Supply Chain Systems",
    7: "Cloud, Edge Computing & Task Scheduling",
    8: "Remote Sensing & Hyperspectral Imaging",
    9: "Time-Series Forecasting & Deep Dynamics",
    10: "Sentiment Analysis & Text Classification",
    11: "Cybersecurity & Threat Intelligence",
    12: "Swarm Intelligence & Metaheuristic Optimization",
    13: "Smart Healthcare, IoMT & Contact Tracing",
    14: "Human Activity Recognition & Pose Estimation",
    15: "3D Rendering, NeRF & Gaussian Splatting",
    16: "Federated Learning & Homomorphic Privacy",
    17: "Learning Analytics & Adaptive Tutoring",
    18: "EEG Signals & Emotion Recognition",
    19: "Digital Pathology & Cancer Histopathology",
    20: "Class Imbalance, SMOTE & Ensemble Learning",
    21: "Image Encryption, Steganography & Watermarking",
    22: "Brain Tumor MRI Classification",
    23: "Explainable AI (XAI) & Interpretability",
    24: "Educational Data Mining & Dropout Prediction",
    25: "Breast & Cervical Cancer Imaging",
    26: "Image Denoising, Super-Resolution & GANs",
    27: "Recommender Systems & Collaborative Filtering",
    28: "Deepfake Detection & Facial Biometrics",
    29: "Medical Image & Tumor Segmentation",
    30: "UAV / Drone & Infrared Target Detection",
    31: "Interactive Digital Learning Media",
    32: "Web Information Systems, UI/UX & Usability",
    33: "Deep & Multi-Agent Reinforcement Learning",
    34: "Real-Time Object & Vehicle Detection (YOLO)",
    35: "Financial Fraud Detection",
    36: "Explainable AI in Healthcare & Diagnosis",
    37: "Graph Databases & Query Optimization",
    38: "ICU, Electronic Health Records & Mortality",
    39: "Hate Speech, Cyberbullying & Content Moderation",
    40: "Wireless Sensor Networks (WSN) & Routing",
    41: "Neuromorphic & Optical Reservoir Computing",
    42: "Open Science Metadata & Reproducibility",
    43: "Audio, Music & Speech Recognition (ASR)",
    44: "Clinical NLP & Electronic Health Records",
    45: "Privacy-Preserving Healthcare Federated AI",
    46: "SLAM, Localization & Autonomous Mapping",
    47: "Underwater & Maritime Object Detection",
    48: "Computational Thinking & STEM Coding Education",
    49: "Post-Quantum & Lattice-Based Cryptography",
    50: "Android Malware & Ransomware Detection",
    51: "AR/VR in Cultural Heritage & Tourism",
    52: "Mobile-Assisted Language Learning & MOOCs",
    53: "Lung & Colon Cancer CT Detection",
    54: "IoT Security & Lightweight Authentication",
    55: "Convex Optimization, Riemannian & GPU Kernels",
    56: "Phishing, Spam & Social Engineering Detection",
    57: "Sign Language & Hand Gesture Recognition",
    58: "Facial Expression & Micro-Emotion Recognition",
    59: "Adversarial Attacks & Model Watermarking",
}


def get_topic_display_name(topic_id: int, fallback_label: str = "") -> str:
    if topic_id in TOPIC_DISPLAY_NAMES:
        return TOPIC_DISPLAY_NAMES[topic_id]
    if fallback_label:
        parts = fallback_label.split("_", 1)
        clean = parts[1] if len(parts) > 1 else fallback_label
        return clean.replace("_", " ").title()
    return f"Topic {topic_id}"
