
import gc
import re
import time
import psutil
import torch
import pymupdf

from pathlib import Path
from transformers import (
    AutoTokenizer,
    AutoModel,
    AutoModelForCausalLM,
    AutoModelForSequenceClassification,
)
from transformers.models.bert.configuration_bert import BertConfig
from sentence_transformers import SentenceTransformer


# ============================================================
# 1. CONFIGURATION
# ============================================================

DNA_MODEL_ID = str(Path("models/dnabert2-mps").resolve())

LLM_MODEL_ID = "Qwen/Qwen3-0.6B"
EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"
RERANK_MODEL_ID = "BAAI/bge-reranker-base"

DOCS_DIR = Path("data/research_docs")

CHUNK_SIZE = 800
CHUNK_OVERLAP = 150

DNA_CHUNK_SIZE = 400
DNA_CHUNK_OVERLAP = 50

RETRIEVAL_TOP_K = 10
RERANK_TOP_K = 5

MAX_GENERATION_TOKENS = 220

DEVICE = torch.device(
    "mps" if torch.backends.mps.is_available()
    else "cuda" if torch.cuda.is_available()
    else "cpu"
)

process = psutil.Process()

print("\n" + "=" * 70)
print("BIOMIND - END-TO-END INFERENCE PIPELINE")
print("=" * 70)

print("Device:", DEVICE)
print("PyTorch:", torch.__version__)


# ============================================================
# 2. MEMORY AND TIMING UTILITIES
# ============================================================

def synchronize():
    if DEVICE.type == "mps":
        torch.mps.synchronize()
    elif DEVICE.type == "cuda":
        torch.cuda.synchronize()


def memory_snapshot(label):
    synchronize()

    ram = process.memory_info().rss / (1024 ** 3)
    available = psutil.virtual_memory().available / (1024 ** 3)
    swap = psutil.swap_memory().used / (1024 ** 3)

    print(f"\n--- MEMORY: {label} ---")
    print(f"Process RSS:      {ram:.2f} GB")
    print(f"System available: {available:.2f} GB")
    print(f"Swap used:        {swap:.2f} GB")

    if DEVICE.type == "mps":
        allocated = (
            torch.mps.current_allocated_memory() / (1024 ** 3)
        )
        driver = (
            torch.mps.driver_allocated_memory() / (1024 ** 3)
        )

        print(f"MPS allocated:    {allocated:.2f} GB")
        print(f"MPS driver:       {driver:.2f} GB")

    return {
        "rss_gb": ram,
        "available_gb": available,
        "swap_gb": swap,
    }


def timed_stage(name, function, timings):
    print("\n" + "=" * 70)
    print("STAGE:", name)
    print("=" * 70)

    synchronize()
    start = time.perf_counter()

    result = function()

    synchronize()
    elapsed = time.perf_counter() - start

    timings[name] = elapsed

    print(f"\n{ name } completed in {elapsed:.3f} seconds")

    memory_snapshot(name)

    return result


# ============================================================
# 3. LOAD ALL FOUR MODELS
# ============================================================

def load_dnabert():
    tokenizer = AutoTokenizer.from_pretrained(
        DNA_MODEL_ID,
        trust_remote_code=True
    )

    config = BertConfig.from_pretrained(DNA_MODEL_ID)

    model = AutoModel.from_pretrained(
        DNA_MODEL_ID,
        config=config,
        trust_remote_code=True,
        dtype=torch.float32
    ).to(DEVICE)

    model.eval()

    return tokenizer, model


def load_qwen():
    tokenizer = AutoTokenizer.from_pretrained(LLM_MODEL_ID)

    model = AutoModelForCausalLM.from_pretrained(
        LLM_MODEL_ID,
        dtype=torch.float16
    ).to(DEVICE)

    model.eval()

    return tokenizer, model


def load_embedder():
    model = SentenceTransformer(
        EMBED_MODEL_ID,
        device=str(DEVICE)
    )

    model.eval()

    return model


def load_reranker():
    tokenizer = AutoTokenizer.from_pretrained(RERANK_MODEL_ID)

    model = AutoModelForSequenceClassification.from_pretrained(
        RERANK_MODEL_ID,
        dtype=torch.float16
    ).to(DEVICE)

    model.eval()

    return tokenizer, model


def load_all_models():
    global dna_tokenizer, dna_model
    global llm_tokenizer, llm_model
    global embed_model
    global rerank_tokenizer, rerank_model

    print("\nLoading all BioMind models...")

    start = time.perf_counter()

    dna_tokenizer, dna_model = load_dnabert()
    print("DNABERT-2 loaded.")

    llm_tokenizer, llm_model = load_qwen()
    print("Qwen3 loaded.")

    embed_model = load_embedder()
    print("BGE-small loaded.")

    rerank_tokenizer, rerank_model = load_reranker()
    print("BGE-reranker loaded.")

    synchronize()

    elapsed = time.perf_counter() - start

    print(f"\nAll models loaded in {elapsed:.2f} seconds.")

    memory_snapshot("ALL MODELS LOADED")


# ============================================================
# 4. MANUAL INPUT
# ============================================================

def get_user_input():
    print("\n" + "=" * 70)
    print("BIOMIND INPUT")
    print("=" * 70)

    print("\nEnter your DNA sequence.")
    print("Spaces and line breaks will be removed.")

    sequence = input("\nDNA sequence: ")

    sequence = re.sub(r"\s+", "", sequence).upper()

    if not sequence:
        raise ValueError("DNA sequence cannot be empty.")

    invalid = set(sequence) - set("ACGTN")

    if invalid:
        raise ValueError(
            f"Invalid DNA characters found: {invalid}"
        )

    print("\nEnter your research question.")

    question = input("\nResearch question: ").strip()

    if not question:
        raise ValueError("Research question cannot be empty.")

    return sequence, question


# ============================================================
# 5. DNA SEQUENCE CHUNKING
# ============================================================

def split_dna(sequence):
    if len(sequence) <= DNA_CHUNK_SIZE:
        return [sequence]

    chunks = []

    step = DNA_CHUNK_SIZE - DNA_CHUNK_OVERLAP

    for start in range(0, len(sequence), step):
        chunk = sequence[start:start + DNA_CHUNK_SIZE]

        if chunk:
            chunks.append(chunk)

        if start + DNA_CHUNK_SIZE >= len(sequence):
            break

    return chunks


# ============================================================
# 6. DNABERT-2 GENOMIC REPRESENTATION
# ============================================================

def process_dna(sequence):
    print("\nDNA length:", len(sequence), "nucleotides")

    chunks = split_dna(sequence)

    print("DNA chunks:", len(chunks))

    chunk_embeddings = []

    for index, chunk in enumerate(chunks, start=1):

        print(
            f"Processing DNA chunk {index}/{len(chunks)}..."
        )

        inputs = dna_tokenizer(
            chunk,
            return_tensors="pt",
            truncation=True,
            max_length=512
        ).to(DEVICE)

        with torch.inference_mode():
            outputs = dna_model(**inputs)

        hidden = (
            outputs[0]
            if isinstance(outputs, tuple)
            else outputs.last_hidden_state
        )

        mask = inputs["attention_mask"].unsqueeze(-1)
        mask = mask.to(hidden.dtype)

        pooled = (
            (hidden * mask).sum(dim=1)
            / mask.sum(dim=1).clamp(min=1)
        )

        chunk_embeddings.append(pooled.squeeze(0).cpu())

        del inputs, outputs, hidden, mask, pooled

    final_embedding = torch.stack(
        chunk_embeddings
    ).mean(dim=0)

    print("\nDNABERT-2 representation created.")
    print("Embedding dimension:", final_embedding.shape)

    return {
        "embedding": final_embedding,
        "sequence_length": len(sequence),
        "chunk_count": len(chunks),
    }


# ============================================================
# 7. LOAD SCIENTIFIC DOCUMENTS
# ============================================================

def read_document(path):

    suffix = path.suffix.lower()

    if suffix == ".pdf":
        pdf = pymupdf.open(path)

        text = "\n".join(
            page.get_text("text")
            for page in pdf
        )

        pdf.close()

        return text

    if suffix in [".txt", ".md"]:
        return path.read_text(
            encoding="utf-8",
            errors="ignore"
        )

    return ""


def split_text(text, chunk_size=CHUNK_SIZE,
               overlap=CHUNK_OVERLAP):

    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return []

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))

        # Prefer a sentence or word boundary.
        if end < len(text):
            boundary = text.rfind(". ", start, end)

            if boundary > start + chunk_size // 2:
                end = boundary + 1
            else:
                boundary = text.rfind(" ", start, end)

                if boundary > start + chunk_size // 2:
                    end = boundary

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        start = max(end - overlap, start + 1)

    return chunks


def build_corpus():
    if not DOCS_DIR.exists():
        raise FileNotFoundError(
            f"Document directory not found: {DOCS_DIR}"
        )

    paths = [
        path for path in DOCS_DIR.rglob("*")
        if path.is_file()
        and path.suffix.lower() in [".pdf", ".txt", ".md"]
    ]

    if not paths:
        raise ValueError(
            "No PDF, TXT or MD research documents found "
            "in data/research_docs."
        )

    corpus = []

    for path in paths:
        print("Reading:", path.name)

        text = read_document(path)
        chunks = split_text(text)

        for index, chunk in enumerate(chunks):
            corpus.append({
                "text": chunk,
                "source": path.name,
                "chunk": index,
            })

    if not corpus:
        raise ValueError(
            "No readable text extracted from research documents."
        )

    print("\nDocuments:", len(paths))
    print("Total chunks:", len(corpus))

    return corpus


# ============================================================
# 8. BGE EMBEDDING INDEX
# ============================================================

def create_document_index(corpus):
    print("\nCreating scientific document embeddings...")

    texts = [
        item["text"]
        for item in corpus
    ]

    embeddings = embed_model.encode(
        texts,
        batch_size=8,
        convert_to_tensor=True,
        normalize_embeddings=True,
        show_progress_bar=True
    )

    # Keep the document index on CPU to conserve unified memory.
    embeddings = embeddings.detach().cpu()

    print("Document index shape:", embeddings.shape)

    return embeddings


# ============================================================
# 9. RETRIEVAL USING BGE
# ============================================================

def retrieve_documents(question, corpus, document_embeddings):

    query_embedding = embed_model.encode(
        [question],
        convert_to_tensor=True,
        normalize_embeddings=True
    ).detach().cpu()

    similarities = torch.matmul(
        query_embedding,
        document_embeddings.T
    ).squeeze(0)

    top_k = min(RETRIEVAL_TOP_K, len(corpus))

    scores, indices = torch.topk(
        similarities,
        k=top_k
    )

    retrieved = []

    for score, index in zip(scores, indices):
        item = corpus[index.item()]

        retrieved.append({
            "text": item["text"],
            "source": item["source"],
            "chunk": item["chunk"],
            "retrieval_score": score.item(),
        })

    del query_embedding, similarities, scores, indices

    return retrieved


# ============================================================
# 10. BGE RERANKING
# ============================================================

def rerank_documents(question, retrieved):

    pairs = [
        [question, item["text"]]
        for item in retrieved
    ]

    inputs = rerank_tokenizer(
        pairs,
        padding=True,
        truncation=True,
        max_length=512,
        return_tensors="pt"
    ).to(DEVICE)

    with torch.inference_mode():
        outputs = rerank_model(**inputs)

    scores = outputs.logits.reshape(-1).float().cpu().tolist()

    for item, score in zip(retrieved, scores):
        item["rerank_score"] = score

    ranked = sorted(
        retrieved,
        key=lambda item: item["rerank_score"],
        reverse=True
    )

    del inputs, outputs, scores

    return ranked[:RERANK_TOP_K]


# ============================================================
# 11. QWEN RESEARCH REASONING
# ============================================================

def generate_explanation(
    sequence,
    question,
    dna_result,
    ranked_documents
):

    evidence = []

    for index, item in enumerate(ranked_documents, start=1):
        evidence.append(
            f"""
Evidence {index}
Source: {item['source']}
Relevance score: {item['rerank_score']:.4f}
Content: {item['text'][:500]}
"""
        )

    evidence_text = "\n".join(evidence)

    sequence_preview = sequence[:600]

    if len(sequence) > 600:
        sequence_preview += "... [sequence truncated]"

    prompt = f"""
You are a scientific research assistant in BioMind.

Your task is to explain the research evidence carefully.

USER DNA SEQUENCE:
{sequence_preview}

SEQUENCE METADATA:
Length: {dna_result['sequence_length']} nucleotides
DNABERT-2 embedding dimension: 768
Number of DNA chunks: {dna_result['chunk_count']}

RESEARCH QUESTION:
{question}

RETRIEVED SCIENTIFIC EVIDENCE:
{evidence_text}

INSTRUCTIONS:

1. Answer the research question using the supplied evidence.
2. Cite evidence using its source filename.
3. Separate established evidence from hypotheses.
4. Do not invent research findings or citations.
5. Do not claim that the DNA sequence causes a disease.
6. Do not assign pathogenicity or clinical significance without
   validated variant annotation and supporting evidence.
7. If the evidence is insufficient, explicitly say so.
8. Explain what further biological or computational analysis
   would be required.

Important:
The DNABERT-2 embedding is a numerical representation.
It has not been passed through a trained fusion model into
your language-model representation space. Do not pretend
you have interpreted its numerical values.

Structure your response as:

1. Research question
2. Evidence summary
3. Interpretation
4. Limitations
5. Recommended next analyses
"""

    messages = [
        {
            "role": "user",
            "content": prompt
        }
    ]

    prompt_text = llm_tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False
    )

    inputs = llm_tokenizer(
        prompt_text,
        return_tensors="pt",
        truncation=True,
        max_length=4096
    ).to(DEVICE)

    with torch.inference_mode():
        outputs = llm_model.generate(
            **inputs,
            max_new_tokens=MAX_GENERATION_TOKENS,
            do_sample=False,
            use_cache=True,
            pad_token_id=llm_tokenizer.eos_token_id
        )

    generated_tokens = outputs[0][
        inputs["input_ids"].shape[1]:
    ]

    answer = llm_tokenizer.decode(
        generated_tokens,
        skip_special_tokens=True
    )

    del inputs, outputs, generated_tokens

    return answer


# ============================================================
# 12. MAIN PIPELINE
# ============================================================

def main():

    timings = {}

    total_start = time.perf_counter()

    # Load all models once.
    load_all_models()

    # Read manual inputs.
    sequence, question = get_user_input()

    # Read and index scientific documents.
    corpus = timed_stage(
        "DOCUMENT EXTRACTION AND CHUNKING",
        build_corpus,
        timings
    )

    document_embeddings = timed_stage(
        "SCIENTIFIC DOCUMENT EMBEDDING",
        lambda: create_document_index(corpus),
        timings
    )

    # Genomic track.
    dna_result = timed_stage(
        "DNABERT-2 DNA REPRESENTATION",
        lambda: process_dna(sequence),
        timings
    )

    # Research retrieval track.
    retrieved = timed_stage(
        "BGE QUERY RETRIEVAL",
        lambda: retrieve_documents(
            question,
            corpus,
            document_embeddings
        ),
        timings
    )

    ranked = timed_stage(
        "BGE DOCUMENT RERANKING",
        lambda: rerank_documents(
            question,
            retrieved
        ),
        timings
    )

    # LLM reasoning.
    answer = timed_stage(
        "QWEN RESEARCH GENERATION",
        lambda: generate_explanation(
            sequence,
            question,
            dna_result,
            ranked
        ),
        timings
    )

    total_elapsed = time.perf_counter() - total_start

    # ========================================================
    # FINAL OUTPUT
    # ========================================================

    print("\n" + "=" * 70)
    print("BIOMIND PIPELINE OUTPUT")
    print("=" * 70)

    print("\nDNA sequence length:", len(sequence))

    print(
        "DNA embedding shape:",
        dna_result["embedding"].shape
    )

    print("\nRETRIEVED AND RERANKED EVIDENCE")

    for index, item in enumerate(ranked, start=1):

        print(f"\n{index}. {item['source']}")

        print(
            "Retrieval score:",
            round(item["retrieval_score"], 4)
        )

        print(
            "Reranker score:",
            round(item["rerank_score"], 4)
        )

        print("Text:", item["text"][:300], "...")

    print("\n" + "=" * 70)
    print("QWEN3 GENERATED RESPONSE")
    print("=" * 70)

    print(answer)

    # ========================================================
    # PERFORMANCE REPORT
    # ========================================================

    print("\n" + "=" * 70)
    print("BIOMIND PERFORMANCE REPORT")
    print("=" * 70)

    for name, elapsed in timings.items():
        print(f"{name:<40} {elapsed:.3f} seconds")

    print(f"\nTotal pipeline time: {total_elapsed:.3f} seconds")

    memory_snapshot("FINAL PIPELINE")

    print("\nPipeline completed successfully.")

    # Release temporary tensors, but retain models until exit.
    del document_embeddings
    del corpus, retrieved, ranked, dna_result

    gc.collect()

    if DEVICE.type == "mps":
        torch.mps.empty_cache()


# ============================================================
# 13. EXECUTION
# ============================================================

if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:
        print("\nPipeline interrupted by user.")

    except Exception as error:
        print("\nPIPELINE FAILED")
        print(type(error).__name__ + ":", error)
        raise
