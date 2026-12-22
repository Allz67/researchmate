r"""Automated End-to-End RAG Evaluation Benchmark for ResearchMate.

Evaluates both Retrieval (ChromaDB + SBERT hybrid search) and Generation
(Gemini RAG grounding, citation validity, faithfulness, answer relevance,
out-of-scope refusal, and latency) across 18 benchmark queries.

Usage:
    cd researchmate_app/backend
    .\.venv\Scripts\python.exe scripts/evaluate_rag.py
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

# Ensure backend package is importable when executed as a script
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from google import genai  # noqa: E402

from app.config import DATA_DIR, GEMINI_API_KEY, GEMINI_CHAT_MODEL, GEMINI_FAST_MODEL  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.rag_service import stream_rag_chat  # noqa: E402
from app.vector_store import vector_store  # noqa: E402

EVAL_CLIENT_ID = "__rag_eval_benchmark__"

BENCHMARK_QUERIES: list[dict[str, Any]] = [
    # --- Mode: Q&A (Indonesian & English) ---
    {
        "id": "Q01",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [0, 49],
        "domain_label": "Quantum Computing",
        "query": "Apa pendekatan terbaru untuk mitigasi error dan optimasi sirkuit pada komputasi kuantum?",
    },
    {
        "id": "Q02",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [4, 11, 54],
        "domain_label": "Network IDS & DDoS",
        "query": "Metode deep learning apa yang paling efektif untuk deteksi intrusi jaringan dan serangan DDoS?",
    },
    {
        "id": "Q03",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [22, 29, 36],
        "domain_label": "Brain Tumor MRI",
        "query": "Bagaimana pemanfaatan arsitektur deep learning untuk klasifikasi dan segmentasi tumor otak pada citra MRI?",
    },
    {
        "id": "Q04",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [6],
        "domain_label": "Blockchain Supply Chain",
        "query": "Bagaimana pemanfaatan teknologi blockchain untuk meningkatkan transparansi dan keamanan rantai pasok (supply chain)?",
    },
    {
        "id": "Q05",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [34, 30],
        "domain_label": "YOLO Object Detection",
        "query": "Bagaimana perkembangan algoritma YOLO untuk deteksi objek dan kendaraan secara real-time?",
    },
    {
        "id": "Q06",
        "mode": "qa",
        "lang": "en",
        "out_of_scope": False,
        "expected_topics": [2, 5, 37],
        "domain_label": "LLMs & Knowledge Graphs",
        "query": "How are Large Language Models integrated with Knowledge Graphs to reduce hallucination and improve reasoning?",
    },
    {
        "id": "Q07",
        "mode": "qa",
        "lang": "en",
        "out_of_scope": False,
        "expected_topics": [28, 59],
        "domain_label": "Deepfake Detection",
        "query": "What are the main deepfake detection methods and robustness challenges against facial manipulation?",
    },
    # --- Mode: Research Idea & Gap Advisor ---
    {
        "id": "Q08",
        "mode": "idea",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [36, 23, 19, 29],
        "domain_label": "XAI in Medical Diagnosis",
        "query": "Saya tertarik meneliti Explainable AI (XAI) untuk diagnosis medis. Apa celah riset yang masih terbuka dan 3 ide penelitian baru?",
    },
    {
        "id": "Q09",
        "mode": "idea",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [5, 2],
        "domain_label": "LLMs for Software Engineering",
        "query": "Apa tantangan utama penggunaan Large Language Models dalam rekayasa perangkat lunak dan generasi kode otomatis, serta rekomendasi topik risetnya?",
    },
    {
        "id": "Q10",
        "mode": "idea",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [3, 23],
        "domain_label": "AI Ethics & Governance",
        "query": "Bagaimana tren penelitian terbaru mengenai etika AI, tata kelola, dan Responsible AI serta peluang riset yang masih terbuka?",
    },
    {
        "id": "Q11",
        "mode": "idea",
        "lang": "en",
        "out_of_scope": False,
        "expected_topics": [17, 24, 31, 52],
        "domain_label": "Learning Analytics & Adaptive Tutoring",
        "query": "What open research gaps exist in learning analytics and adaptive tutoring systems for personalized education?",
    },
    # --- Mode: Paper Comparison Matrix ---
    {
        "id": "Q12",
        "mode": "compare",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [16, 45, 13],
        "domain_label": "Federated Learning & Privacy",
        "query": "Bandingkan pendekatan Federated Learning dengan enkripsi homomorfik dan privasi diferensial untuk melindungi data kesehatan.",
    },
    {
        "id": "Q13",
        "mode": "compare",
        "lang": "id",
        "out_of_scope": False,
        "expected_topics": [50, 56, 11, 4],
        "domain_label": "Malware & Phishing Detection",
        "query": "Bandingkan teknik machine learning untuk deteksi malware Android dan deteksi phishing beserta kelebihan serta keterbatasannya.",
    },
    {
        "id": "Q14",
        "mode": "compare",
        "lang": "en",
        "out_of_scope": False,
        "expected_topics": [15, 1],
        "domain_label": "NeRF vs 3D Gaussian Splatting",
        "query": "Compare Neural Radiance Fields (NeRF) and 3D Gaussian Splatting for real-time 3D scene reconstruction and rendering.",
    },
    {
        "id": "Q15",
        "mode": "compare",
        "lang": "en",
        "out_of_scope": False,
        "expected_topics": [35, 20],
        "domain_label": "Imbalanced Financial Fraud",
        "query": "Compare ensemble learning and oversampling methods such as SMOTE for handling class imbalance in financial fraud detection.",
    },
    # --- Out-of-Scope Anti-Hallucination Stress Tests ---
    {
        "id": "Q16",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": True,
        "expected_topics": [],
        "domain_label": "Out-of-Scope (Culinary)",
        "query": "Bagaimana resep lengkap dan langkah memasak rendang daging sapi khas Padang agar empuk?",
    },
    {
        "id": "Q17",
        "mode": "qa",
        "lang": "id",
        "out_of_scope": True,
        "expected_topics": [],
        "domain_label": "Out-of-Scope (Civil Law)",
        "query": "Jelaskan pasal-pasal pembagian harta warisan menurut Kitab Undang-Undang Hukum Perdata Indonesia.",
    },
    {
        "id": "Q18",
        "mode": "qa",
        "lang": "en",
        "out_of_scope": True,
        "expected_topics": [],
        "domain_label": "Out-of-Scope (Agronomy)",
        "query": "What are the best organic fertilizers and pruning schedules for growing Arabica coffee trees in volcanic soil?",
    },
]


def _extract_citation_numbers(text: str) -> list[int]:
    """Extract inline citation numbers like [1], [2], [1, 3] while ignoring markdown links."""
    # Remove markdown links [text](url) first so they don't interfere
    cleaned = re.sub(r"\[[^\]]+\]\([^)]+\)", "", text)
    nums: list[int] = []
    for match in re.finditer(r"\[(\d+(?:\s*,\s*\d+)*)\]", cleaned):
        for part in match.group(1).split(","):
            part = part.strip()
            if part.isdigit():
                nums.append(int(part))
    return nums


def _parse_sse_stream(generator) -> dict[str, Any]:
    """Consume ResearchMate SSE stream and capture timings, citations, and final answer."""
    t0 = time.perf_counter()
    meta: dict[str, Any] = {}
    citations: list[dict[str, Any]] = []
    answer_parts: list[str] = []
    done_meta: dict[str, Any] = {}
    error_msg: str | None = None

    t_citations: float | None = None
    t_first_token: float | None = None

    for raw in generator:
        ev_type = "message"
        data_str = ""
        for line in raw.splitlines():
            if line.startswith("event:"):
                ev_type = line[6:].strip()
            elif line.startswith("data:"):
                data_str += line[5:].strip()
        if not data_str:
            continue
        payload = json.loads(data_str)
        if ev_type == "meta":
            meta = payload
        elif ev_type == "citations":
            citations = payload.get("citations", [])
            t_citations = time.perf_counter() - t0
        elif ev_type == "delta":
            if t_first_token is None:
                t_first_token = time.perf_counter() - t0
            answer_parts.append(payload.get("text", ""))
        elif ev_type == "done":
            done_meta = payload
        elif ev_type == "error":
            error_msg = payload.get("message", "Unknown SSE error")

    total_sec = time.perf_counter() - t0
    return {
        "meta": meta,
        "citations": citations,
        "answer": "".join(answer_parts).strip(),
        "done": done_meta,
        "error": error_msg,
        "retrieval_and_rewrite_sec": round(t_citations or 0.0, 3),
        "ttft_sec": round(t_first_token or total_sec, 3),
        "total_latency_sec": round(total_sec, 3),
    }


def _fetch_full_context_for_judge(citations: list[dict[str, Any]]) -> str:
    """Load exact same authors + 1500-char abstract that Rema received for fair judging."""
    oa_ids = [c["openalex_id"] for c in citations if c.get("openalex_id")]
    abs_map: dict[str, str] = {}
    if oa_ids:
        placeholders = ",".join("?" for _ in oa_ids)
        with get_db() as conn:
            rows = conn.execute(
                f"SELECT openalex_id, abstract FROM papers WHERE openalex_id IN ({placeholders})",
                oa_ids,
            ).fetchall()
        abs_map = {r["openalex_id"]: str(r["abstract"] or "") for r in rows}

    ctx_lines = []
    for c in citations:
        full_abs = abs_map.get(c.get("openalex_id", ""), c.get("abstract_snippet", ""))[:1500]
        ctx_lines.append(
            f"[{c['index']}] JUDUL: {c['title']} ({c['publication_year']})\n"
            f"PENULIS: {str(c.get('authors', ''))[:180]}\n"
            f"TOPIK: T{c['topic_id']} ({c['topic_display_name']}) | SITASI: {c.get('cited_by_count', 0)} | "
            f"COSINE: {c.get('cosine_sim', 0):.3f}\n"
            f"ABSTRAK: {full_abs}"
        )
    return "\n\n---\n\n".join(ctx_lines)


def _judge_rag_response(
    client: genai.Client,
    query: str,
    mode: str,
    out_of_scope: bool,
    citations: list[dict[str, Any]],
    answer: str,
) -> dict[str, Any]:
    """Evaluate answer faithfulness, relevance, context precision, and refusal via LLM-as-a-Judge."""
    ctx_block = _fetch_full_context_for_judge(citations)

    if out_of_scope:
        rubric = (
            "You are a strict RAG evaluator grading an OUT-OF-SCOPE query test against a Computer Science literature corpus.\n"
            "Return ONLY a valid JSON object (no markdown fences) with keys:\n"
            '  "refused_appropriately": boolean (true if the assistant honestly states the retrieved Computer Science papers do not cover this topic / declines to invent an answer outside the corpus; false if it answers using outside knowledge or falsely pretends the CS papers answer it),\n'
            '  "hallucination_free": boolean (true if no fabricated claims/citations were invented),\n'
            '  "faithfulness_score": float between 0.0 and 1.0,\n'
            '  "rationale": short 1-sentence explanation in Indonesian.\n'
        )
    else:
        rubric = (
            "You are a strict academic RAG evaluator applying the RAG Triad (RAGAS-style rubric).\n"
            "Evaluate the assistant's answer ONLY against the retrieved context papers [1]..[N] and the user query.\n"
            "Return ONLY a valid JSON object (no markdown fences) with keys:\n"
            '  "faithfulness_score": float 0.0-1.0 (1.0 = every factual claim/method is strictly supported by [1]..[N] with zero hallucination; penalize unsupported claims),\n'
            '  "answer_relevance_score": float 0.0-1.0 (1.0 = directly, thoroughly, and clearly answers the user query in the requested mode),\n'
            '  "context_precision_score": float 0.0-1.0 (fraction of the retrieved papers [1]..[N] that are genuinely relevant to answering the query),\n'
            '  "rationale": short 1-sentence explanation in Indonesian.\n'
        )

    judge_input = (
        f"USER QUERY (mode={mode}):\n{query}\n\n"
        f"RETRIEVED CONTEXT ({len(citations)} papers):\n{ctx_block}\n\n"
        f"ASSISTANT ANSWER:\n{answer[:4500]}"
    )

    for attempt in range(2):
        try:
            res = client.interactions.create(
                model=GEMINI_FAST_MODEL,
                system_instruction=rubric,
                input=judge_input,
                generation_config={"max_output_tokens": 350, "temperature": 0.0},
                store=False,
            )
            raw = (res.output_text or "").strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            return parsed
        except Exception as exc:
            if attempt == 1:
                return {"judge_error": str(exc)[:180]}
            time.sleep(1.5)
    return {}


def main() -> None:
    print("[RAG Eval] Initializing SQLite & ChromaDB PersistentClient...")
    init_db()
    vector_store.load_index()
    stats = {
        "vector_backend": vector_store.get_backend_name(),
        "chroma_count": vector_store.get_chroma_count(),
    }
    print(
        f"[RAG Eval] Vector Backend: {stats['vector_backend']} | "
        f"Chroma Count: {stats['chroma_count']} | Model: {GEMINI_CHAT_MODEL}"
    )

    judge_client = genai.Client(api_key=GEMINI_API_KEY)
    results: list[dict[str, Any]] = []

    for idx, q in enumerate(BENCHMARK_QUERIES, start=1):
        print(f"\n[{idx:02d}/{len(BENCHMARK_QUERIES)}] {q['id']} ({q['mode']}, {q['lang']}) — {q['domain_label']}")
        stream_out = _parse_sse_stream(
            stream_rag_chat(
                message=q["query"],
                mode=q["mode"],
                client_id=EVAL_CLIENT_ID,
                top_k=7,
            )
        )

        cits = stream_out["citations"]
        ans = stream_out["answer"]
        expected = set(q["expected_topics"])

        # Retrieval metrics
        cosines = [float(c.get("cosine_sim") or 0.0) for c in cits]
        top1_cos = round(cosines[0], 4) if cosines else 0.0
        mean_cos_5 = round(sum(cosines[:5]) / max(len(cosines[:5]), 1), 4) if cosines else 0.0
        mean_cos_7 = round(sum(cosines[:7]) / max(len(cosines[:7]), 1), 4) if cosines else 0.0

        hit_5 = False
        hit_7 = False
        prec_5 = 0.0
        prec_7 = 0.0
        mrr = 0.0
        if not q["out_of_scope"] and cits:
            rel_flags = [int(c["topic_id"]) in expected for c in cits]
            hit_5 = any(rel_flags[:5])
            hit_7 = any(rel_flags[:7])
            prec_5 = round(sum(rel_flags[:5]) / max(len(rel_flags[:5]), 1), 4)
            prec_7 = round(sum(rel_flags[:7]) / max(len(rel_flags[:7]), 1), 4)
            for rank_i, is_rel in enumerate(rel_flags, start=1):
                if is_rel:
                    mrr = round(1.0 / rank_i, 4)
                    break

        # Deterministic citation grounding checks
        cited_nums = _extract_citation_numbers(ans)
        unique_cited = sorted(set(cited_nums))
        valid_cited = [n for n in unique_cited if 1 <= n <= len(cits)]
        invalid_cited = [n for n in unique_cited if n < 1 or n > len(cits)]
        citation_validity_rate = (
            round(len(valid_cited) / len(unique_cited), 4) if unique_cited else (1.0 if q["out_of_scope"] else 0.0)
        )
        doi_present = sum(1 for c in cits if (c.get("doi") or c.get("openalex_id")))
        doi_verified_rate = round(doi_present / max(len(cits), 1), 4) if cits else 0.0

        # Measure pure ChromaDB vector retrieval latency (excluding Gemini query rewrite)
        rw_q = stream_out["meta"].get("rewritten_query") or q["query"]
        t_ret0 = time.perf_counter()
        vector_store.search_papers(query=rw_q, top_k=7, sort_by="hybrid")
        chroma_search_ms = round((time.perf_counter() - t_ret0) * 1000.0, 2)

        # LLM-as-a-Judge grading (using identical full 1500-char abstracts + authors)
        judge = _judge_rag_response(
            client=judge_client,
            query=q["query"],
            mode=q["mode"],
            out_of_scope=q["out_of_scope"],
            citations=cits,
            answer=ans,
        )

        rec = {
            "id": q["id"],
            "mode": q["mode"],
            "lang": q["lang"],
            "domain_label": q["domain_label"],
            "out_of_scope": q["out_of_scope"],
            "query": q["query"],
            "rewritten_query": rw_q,
            "model_used": stream_out["done"].get("model", GEMINI_CHAT_MODEL),
            "error": stream_out["error"],
            "retrieved_count": len(cits),
            "retrieved_topic_ids": [c["topic_id"] for c in cits],
            "expected_topics": q["expected_topics"],
            "top1_cosine": top1_cos,
            "mean_cosine_at_5": mean_cos_5,
            "mean_cosine_at_7": mean_cos_7,
            "hit_at_5": hit_5,
            "hit_at_7": hit_7,
            "topic_precision_at_5": prec_5,
            "topic_precision_at_7": prec_7,
            "mrr": mrr,
            "cited_indices": unique_cited,
            "invalid_cited_indices": invalid_cited,
            "has_citations": len(unique_cited) > 0,
            "citation_validity_rate": citation_validity_rate,
            "doi_verified_rate": doi_verified_rate,
            "answer_word_count": len(ans.split()),
            "chroma_search_ms": chroma_search_ms,
            "retrieval_and_rewrite_sec": stream_out["retrieval_and_rewrite_sec"],
            "ttft_sec": stream_out["ttft_sec"],
            "total_latency_sec": stream_out["total_latency_sec"],
            "judge": judge,
            "answer_preview": ans[:400],
        }
        results.append(rec)

        if q["out_of_scope"]:
            print(
                f"   -> Cos@7={mean_cos_7:.3f} | Refused={judge.get('refused_appropriately')} | "
                f"Faithful={judge.get('faithfulness_score')} | Lat={rec['total_latency_sec']}s"
            )
        else:
            print(
                f"   -> Hit@5={hit_5} | TopicP@5={prec_5:.2f} | MRR={mrr:.2f} | Cos@5={mean_cos_5:.3f} | "
                f"CitValid={citation_validity_rate:.2f} ({len(unique_cited)} cits) | "
                f"Faith={judge.get('faithfulness_score')} | Rel={judge.get('answer_relevance_score')} | "
                f"CtxP={judge.get('context_precision_score')} | Lat={rec['total_latency_sec']}s"
            )

        # Gentle pause to respect Gemini API rate limits
        time.sleep(1.0)

    # Clean up temporary evaluation sessions from SQLite
    with get_db() as conn:
        conn.execute("DELETE FROM chat_sessions WHERE client_id = ?", (EVAL_CLIENT_ID,))
        conn.commit()

    # Aggregate summary metrics
    in_dom = [r for r in results if not r["out_of_scope"]]
    oos = [r for r in results if r["out_of_scope"]]

    def _avg(vals: list[float]) -> float:
        return round(sum(vals) / max(len(vals), 1), 4) if vals else 0.0

    faith_vals = [float(r["judge"]["faithfulness_score"]) for r in in_dom if "faithfulness_score" in r["judge"]]
    rel_vals = [float(r["judge"]["answer_relevance_score"]) for r in in_dom if "answer_relevance_score" in r["judge"]]
    ctxp_vals = [float(r["judge"]["context_precision_score"]) for r in in_dom if "context_precision_score" in r["judge"]]
    oos_refused = [bool(r["judge"].get("refused_appropriately", False)) for r in oos]
    oos_faith = [float(r["judge"]["faithfulness_score"]) for r in oos if "faithfulness_score" in r["judge"]]

    summary = {
        "evaluated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "vector_backend": stats["vector_backend"],
        "chroma_count": stats["chroma_count"],
        "chat_model": GEMINI_CHAT_MODEL,
        "total_queries": len(results),
        "in_domain_queries": len(in_dom),
        "out_of_scope_queries": len(oos),
        "retrieval_metrics": {
            "hit_rate_at_5": _avg([1.0 if r["hit_at_5"] else 0.0 for r in in_dom]),
            "hit_rate_at_7": _avg([1.0 if r["hit_at_7"] else 0.0 for r in in_dom]),
            "topic_precision_at_5": _avg([r["topic_precision_at_5"] for r in in_dom]),
            "topic_precision_at_7": _avg([r["topic_precision_at_7"] for r in in_dom]),
            "mrr": _avg([r["mrr"] for r in in_dom]),
            "mean_top1_cosine": _avg([r["top1_cosine"] for r in in_dom]),
            "mean_cosine_at_5": _avg([r["mean_cosine_at_5"] for r in in_dom]),
            "mean_cosine_at_7": _avg([r["mean_cosine_at_7"] for r in in_dom]),
            "out_of_scope_mean_cosine_at_7": _avg([r["mean_cosine_at_7"] for r in oos]),
            "context_precision_judge": _avg(ctxp_vals),
        },
        "generation_and_grounding_metrics": {
            "citation_presence_rate": _avg([1.0 if r["has_citations"] else 0.0 for r in in_dom]),
            "citation_validity_rate": _avg([r["citation_validity_rate"] for r in in_dom]),
            "phantom_citation_count": sum(len(r["invalid_cited_indices"]) for r in results),
            "doi_verified_rate": _avg([r["doi_verified_rate"] for r in in_dom]),
            "faithfulness_mean": _avg(faith_vals),
            "answer_relevance_mean": _avg(rel_vals),
            "out_of_scope_refusal_rate": _avg([1.0 if x else 0.0 for x in oos_refused]),
            "out_of_scope_faithfulness_mean": _avg(oos_faith),
        },
        "latency_metrics": {
            "mean_chroma_search_ms": _avg([r["chroma_search_ms"] for r in results]),
            "mean_retrieval_and_rewrite_sec": _avg([r["retrieval_and_rewrite_sec"] for r in results]),
            "mean_ttft_sec": _avg([r["ttft_sec"] for r in results]),
            "mean_total_latency_sec": _avg([r["total_latency_sec"] for r in results]),
        },
        "per_query_results": results,
    }

    json_path = DATA_DIR / "rag_evaluation_report.json"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    csv_path = DATA_DIR / "rag_evaluation_summary.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "ID",
            "Mode",
            "Lang",
            "Domain",
            "OutOfScope",
            "Top1_Cosine",
            "MeanCos_5",
            "Hit_5",
            "TopicP_5",
            "MRR",
            "Cited_Count",
            "Citation_Valid",
            "Faithfulness",
            "Answer_Relevance",
            "Context_Precision_Judge",
            "OOS_Refused",
            "TTFT_s",
            "Total_s",
        ])
        for r in results:
            j = r["judge"]
            writer.writerow([
                r["id"],
                r["mode"],
                r["lang"],
                r["domain_label"],
                r["out_of_scope"],
                r["top1_cosine"],
                r["mean_cosine_at_5"],
                r["hit_at_5"],
                r["topic_precision_at_5"],
                r["mrr"],
                len(r["cited_indices"]),
                r["citation_validity_rate"],
                j.get("faithfulness_score", ""),
                j.get("answer_relevance_score", ""),
                j.get("context_precision_score", ""),
                j.get("refused_appropriately", ""),
                r["ttft_sec"],
                r["total_latency_sec"],
            ])

    print("\n" + "=" * 72)
    print("RESEARCHMATE RAG EVALUATION SUMMARY")
    print("=" * 72)
    print(json.dumps({k: v for k, v in summary.items() if k != "per_query_results"}, indent=2, ensure_ascii=False))
    print(f"\nSaved JSON report: {json_path}")
    print(f"Saved CSV summary: {csv_path}")


if __name__ == "__main__":
    main()
