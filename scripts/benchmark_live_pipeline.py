"""Production-style multi-query benchmark for ALL 4 BioMind AI models on 8 GB RAM.

Loads DNABERT-2, Qwen3-0.6B, BGE-small-en-v1.5, and BGE-reranker-base ONCE in one
process (just like the Python queue-pull worker), connects to live Supabase Postgres
with the 176 already-saved PDF chunks, and executes 5 varied LangGraph research runs
back-to-back while tracking latency, RAM, swap, MPS memory, and output quality.

Usage:
    HF_HUB_OFFLINE=1 .venv/bin/python scripts/benchmark_live_pipeline.py
"""

from __future__ import annotations

import gc
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psycopg
import torch

from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.env import load_dotenv
from biomind.models.config import get_model_registry, is_low_ram_mode
from biomind.models.dna import DnaBert2Encoder
from biomind.models.llm import QwenTextGenerator
from biomind.rag.embeddings import BgeTextEmbedder
from biomind.rag.reranking import BgeReranker
from biomind.rag.retrieval import BioMindHybridRetriever, PostgresRAGStore

PROCESS = psutil.Process()


def sync_device(device_type: str) -> None:
    if device_type == "mps" and torch.backends.mps.is_available():
        torch.mps.synchronize()
    elif device_type == "cuda" and torch.cuda.is_available():
        torch.cuda.synchronize()


def snapshot_memory(label: str, device_type: str) -> dict[str, Any]:
    sync_device(device_type)
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    data: dict[str, Any] = {
        "label": label,
        "rss_gb": round(PROCESS.memory_info().rss / (1024**3), 3),
        "sys_avail_gb": round(vm.available / (1024**3), 3),
        "swap_used_gb": round(sw.used / (1024**3), 3),
        "mps_alloc_gb": None,
        "mps_driver_gb": None,
    }
    if device_type == "mps" and torch.backends.mps.is_available():
        data["mps_alloc_gb"] = round(torch.mps.current_allocated_memory() / (1024**3), 3)
        data["mps_driver_gb"] = round(torch.mps.driver_allocated_memory() / (1024**3), 3)
    return data


def print_mem(m: dict[str, Any]) -> None:
    extra = ""
    if m["mps_alloc_gb"] is not None:
        extra = f" | MPS alloc={m['mps_alloc_gb']:.2f} GB, driver={m['mps_driver_gb']:.2f} GB"
    print(
        f"  MEM [{m['label']}]: RSS={m['rss_gb']:.2f} GB | "
        f"Free RAM={m['sys_avail_gb']:.2f} GB | Swap={m['swap_used_gb']:.2f} GB{extra}"
    )


def clear_cache(device_type: str) -> None:
    gc.collect()
    if device_type == "mps" and torch.backends.mps.is_available():
        torch.mps.empty_cache()
    elif device_type == "cuda" and torch.cuda.is_available():
        torch.cuda.empty_cache()


def build_test_runs() -> list[tuple[str, dict[str, Any]]]:
    short_dna = (
        "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCAGACCTATGGAAACTACTTCCTG"
        "AAAACAACGTTCTGTCCCCCTTGCCGTCCCAAGCAATGGATGATTTGATGCTGTCCCCGGACGATATTGAACAATGGTTCAC"
        "TGAAGACCCAGGTCCAGATGAAG"
    )
    long_dna = (short_dna * 5)[:900]
    medium_dna = (short_dna * 3)[:600]

    return [
        (
            "RUN-1-SHORT-SEQ",
            {
                "input_type": "sequence",
                "sequence": short_dna,
                "sequence_format": "raw",
                "research_question": "What is next-generation sequencing used for in disease diagnosis?",
            },
        ),
        (
            "RUN-2-VARIANT-RSID",
            {
                "input_type": "variant",
                "variant": {
                    "representation": "rsid",
                    "rsid": "rs121912651",
                    "genome_assembly": "GRCh38",
                },
                "research_question": "How are genetic variants and mutations studied with DNA sequencing?",
            },
        ),
        (
            "RUN-3-LONG-SEQ-900NT",
            {
                "input_type": "sequence",
                "sequence": long_dna,
                "sequence_format": "raw",
                "research_question": "How does DNA sequencing determine the order of nucleotides?",
            },
        ),
        (
            "RUN-4-COMBINED-600NT",
            {
                "input_type": "combined",
                "sequence": {
                    "sequence": medium_dna,
                    "sequence_format": "raw",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                },
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "position": 7674220,
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "What are the main principles of genetics and inheritance?",
            },
        ),
        (
            "RUN-5-REPEAT-SHORT-SEQ",
            {
                "input_type": "sequence",
                "sequence": short_dna,
                "sequence_format": "raw",
                "research_question": "What is next-generation sequencing used for in disease diagnosis?",
            },
        ),
    ]


def main() -> None:
    load_dotenv()
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("DATABASE_URL missing in .env.")

    registry = get_model_registry()
    device = registry.device
    low_ram = is_low_ram_mode()
    print("=" * 72)
    print(f"BIOMIND PRODUCTION-STYLE 4-MODEL MULTI-QUERY BENCHMARK ({'LOW_RAM' if low_ram else 'RESIDENT'})")
    print("=" * 72)
    print(f"Device: {device} | PyTorch: {torch.__version__} | Total RAM: {psutil.virtual_memory().total / (1024**3):.2f} GB")

    mem_timeline: list[dict[str, Any]] = []
    m0 = snapshot_memory("BASELINE", device)
    mem_timeline.append(m0)
    print_mem(m0)

    # Instantiate wrappers (same as apps/worker/app/main.py)
    dna_encoder = DnaBert2Encoder(max_tokens=128, overlap_tokens=20, unload_after_use=low_ram)
    embedder = BgeTextEmbedder(unload_after_use=low_ram)
    reranker = BgeReranker(unload_after_use=low_ram)
    llm = QwenTextGenerator(unload_after_use=low_ram)

    if low_ram:
        load_s = 0.0
        print("\nLOW_RAM mode enabled: models load one at a time and unload after each step.")
    else:
        # Preload all 4 models into memory once (so every run reflects steady-state worker usage)
        print("\nLoading all 4 models once (resident worker mode)...")
        t_load = time.perf_counter()
        dna_encoder._load()
        print("  1/4 DNABERT-2 loaded (FP32)")
        embedder._load()
        print("  2/4 BGE-small-en-v1.5 loaded (384-dim)")
        reranker._load()
        print("  3/4 BGE-reranker-base loaded (FP16)")
        llm._load()
        print("  4/4 Qwen3-0.6B loaded (FP16)")
        load_s = round(time.perf_counter() - t_load, 2)
        print(f"All 4 models loaded in {load_s:.2f} s")

        m_loaded = snapshot_memory("ALL_4_LOADED", device)
        mem_timeline.append(m_loaded)
        print_mem(m_loaded)

    run_summaries: list[dict[str, Any]] = []
    conn = None
    for attempt in range(3):
        try:
            conn = psycopg.connect(database_url, connect_timeout=20)
            break
        except psycopg.OperationalError as err:
            if attempt == 2:
                raise
            print(f"  DB connect attempt {attempt + 1} failed ({err}); retrying...")
            time.sleep(2)
    assert conn is not None

    with conn:
        rag_store = PostgresRAGStore(conn)
        retriever = BioMindHybridRetriever(
            store=rag_store,
            embedder=embedder,
            reranker=reranker,
            dense_top_k=10,
            sparse_top_k=10,
            final_top_k=5,
        )
        deps = WorkflowDependencies(
            dna_encoder=dna_encoder,
            blast_adapter=None,  # Keep external NCBI/Ensembl calls out of local model benchmark
            variant_adapter=None,
            retriever=retriever,
            reranker=reranker,
            llm=llm,
            top_k_evidence=5,
            max_report_tokens=180,
        )
        graph = build_biomind_graph(deps)

        for run_id, payload in build_test_runs():
            print("\n" + "-" * 72)
            print(f"STARTING {run_id} ({payload['input_type']})")
            sync_device(device)
            t0 = time.perf_counter()

            result = graph.invoke(make_initial_state(run_id, payload))

            sync_device(device)
            elapsed_s = round(time.perf_counter() - t0, 2)
            report = result["final_report"]
            seq_analysis = result.get("sequence_analysis") or {}
            emb_summary = seq_analysis.get("embedding_summary") or {}
            citations = report.get("citations") or []
            top_rerank = citations[0].get("rerank_score") if citations else None

            mem = snapshot_memory(run_id, device)
            mem_timeline.append(mem)

            summary = {
                "run_id": run_id,
                "input_type": payload["input_type"],
                "elapsed_s": elapsed_s,
                "dna_windows": emb_summary.get("window_count", 0),
                "dna_dim": emb_summary.get("embedding_dim"),
                "citation_count": len(citations),
                "top_citation": (
                    f"{citations[0].get('source_key')} p.{citations[0].get('page_start')}"
                    if citations
                    else None
                ),
                "top_rerank_score": round(float(top_rerank), 4) if top_rerank is not None else None,
                "is_partial": bool(report.get("is_partial")),
                "verification_passed": bool(report.get("verification_passed")),
                "warning_count": len(report.get("uncertainty_and_limitations") or []),
                "report_chars": len(report.get("interpretation") or ""),
                "preview": (report.get("interpretation") or "")[:180].replace("\n", " "),
                "memory": mem,
            }
            run_summaries.append(summary)

            print(
                f"  DONE in {elapsed_s:.2f}s | DNA windows={summary['dna_windows']} | "
                f"Citations={summary['citation_count']} (top={summary['top_citation']}, "
                f"rerank={summary['top_rerank_score']}) | partial={summary['is_partial']} | "
                f"chars={summary['report_chars']}"
            )
            print(f"  Qwen preview: {summary['preview']}...")
            print_mem(mem)

            clear_cache(device)

    out_name = "live_benchmark_low_ram.json" if low_ram else "live_benchmark_summary.json"
    out_path = Path("data/artifacts") / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report_blob = {
        "mode": "low_ram" if low_ram else "resident",
        "device": device,
        "torch_version": torch.__version__,
        "model_load_seconds": load_s,
        "memory_timeline": mem_timeline,
        "runs": run_summaries,
    }
    out_path.write_text(json.dumps(report_blob, indent=2), encoding="utf-8")

    print("\n" + "=" * 72)
    print("BENCHMARK SUMMARY")
    print("=" * 72)
    for r in run_summaries:
        print(
            f"{r['run_id']:<24} | {r['elapsed_s']:>6.2f}s | win={r['dna_windows']} | "
            f"cit={r['citation_count']} | rerank={str(r['top_rerank_score']):<7} | "
            f"partial={str(r['is_partial']):<5} | swap={r['memory']['swap_used_gb']:.2f} GB"
        )
    print(f"\nSaved full JSON report to {out_path}")


if __name__ == "__main__":
    main()
