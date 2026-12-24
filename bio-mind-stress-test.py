
import gc
import time
import psutil
import torch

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

DEVICE = torch.device(
    "mps" if torch.backends.mps.is_available()
    else "cuda" if torch.cuda.is_available()
    else "cpu"
)

print("\n" + "=" * 65)
print("BIOMIND - ALL-MODEL MEMORY STRESS TEST")
print("=" * 65)

print(f"Device: {DEVICE}")
print(f"PyTorch version: {torch.__version__}")

if DEVICE.type == "mps":
    print("Apple Silicon MPS acceleration enabled.")

process = psutil.Process()


# ============================================================
# 2. MEMORY MONITORING
# ============================================================

def get_memory():
    if DEVICE.type == "mps":
        torch.mps.synchronize()

    process_ram = process.memory_info().rss / (1024 ** 3)

    system = psutil.virtual_memory()
    system_used = system.used / (1024 ** 3)
    system_available = system.available / (1024 ** 3)

    swap_used = psutil.swap_memory().used / (1024 ** 3)

    print("\n--- MEMORY STATUS ---")
    print(f"Process RAM:       {process_ram:.2f} GB")
    print(f"System RAM used:   {system_used:.2f} GB")
    print(f"System RAM free:   {system_available:.2f} GB")
    print(f"Swap used:         {swap_used:.2f} GB")

    if DEVICE.type == "mps":
        allocated = torch.mps.current_allocated_memory() / (1024 ** 3)
        driver = torch.mps.driver_allocated_memory() / (1024 ** 3)

        print(f"MPS allocated:     {allocated:.2f} GB")
        print(f"MPS driver memory: {driver:.2f} GB")

    print("-" * 40)


# ============================================================
# 3. MODEL LOADING HELPER
# ============================================================

def load_timer(name, function):
    print(f"\nLoading {name}...")

    start = time.time()

    result = function()

    elapsed = time.time() - start

    print(f"{name} loaded successfully.")
    print(f"Loading time: {elapsed:.2f} seconds")

    get_memory()

    return result


# ============================================================
# 4. DNABERT-2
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


dna_tokenizer, dna_model = load_timer(
    "DNABERT-2",
    load_dnabert
)



def run_dnabert():
    print("\nRunning DNABERT-2 inference...")

    sequence = "ATCGATCGATCGATCGATCGATCGATCG"

    inputs = dna_tokenizer(
        sequence,
        return_tensors="pt"
    ).to(DEVICE)

    with torch.inference_mode():
        outputs = dna_model(**inputs)

    # DNABERT-2 custom implementation returns a tuple.
    embeddings = (
        outputs[0]
        if isinstance(outputs, tuple)
        else outputs.last_hidden_state
    )

    print("DNA embedding shape:", embeddings.shape)

    # Mean pooling for a sequence-level representation.
    attention_mask = inputs["attention_mask"].unsqueeze(-1)

    mask = attention_mask.to(embeddings.dtype)

    sequence_embedding = (
        (embeddings * mask).sum(dim=1)
        / mask.sum(dim=1).clamp(min=1)
    )

    print(
        "DNA sequence embedding shape:",
        sequence_embedding.shape
    )

    del inputs, outputs, embeddings
    del attention_mask, mask, sequence_embedding



# ============================================================
# 5. QWEN3 - LANGUAGE MODEL
# ============================================================

def load_qwen():
    tokenizer = AutoTokenizer.from_pretrained(
        LLM_MODEL_ID
    )

    model = AutoModelForCausalLM.from_pretrained(
        LLM_MODEL_ID,
        dtype=torch.float16
    ).to(DEVICE)

    model.eval()

    return tokenizer, model


llm_tokenizer, llm_model = load_timer(
    "Qwen3-0.6B",
    load_qwen
)


def run_qwen():
    print("\nRunning Qwen3 inference...")

    messages = [
        {
            "role": "user",
            "content": "Explain how DNA sequence embeddings work."
        }
    ]

    prompt = llm_tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False
    )

    inputs = llm_tokenizer(
        prompt,
        return_tensors="pt"
    ).to(DEVICE)

    with torch.inference_mode():
        outputs = llm_model.generate(
            **inputs,
            max_new_tokens=32,
            do_sample=False,
            pad_token_id=llm_tokenizer.eos_token_id
        )

    new_tokens = outputs[0][
        inputs["input_ids"].shape[1]:
    ]

    response = llm_tokenizer.decode(
        new_tokens,
        skip_special_tokens=True
    )

    print("\nQwen3 response:")
    print(response)

    del inputs, outputs, new_tokens


# ============================================================
# 6. SENTENCE TRANSFORMER - BGE SMALL
# ============================================================

def load_sentence_transformer():
    model = SentenceTransformer(
        EMBED_MODEL_ID,
        device=str(DEVICE)
    )

    model.eval()

    return model


embed_model = load_timer(
    "BGE-small-en-v1.5",
    load_sentence_transformer
)


def run_sentence_transformer():
    print("\nRunning Sentence Transformer inference...")

    texts = [
        "DNA sequence analysis using deep learning.",
        "Genomic variants can affect protein function.",
        "Transformers learn contextual representations."
    ]

    embeddings = embed_model.encode(
        texts,
        batch_size=3,
        convert_to_tensor=True,
        normalize_embeddings=True
    )

    print("Sentence embedding shape:", embeddings.shape)

    del embeddings


# ============================================================
# 7. BGE RERANKER
# ============================================================

def load_reranker():
    tokenizer = AutoTokenizer.from_pretrained(
        RERANK_MODEL_ID
    )

    model = AutoModelForSequenceClassification.from_pretrained(
        RERANK_MODEL_ID,
        dtype=torch.float16
    ).to(DEVICE)

    model.eval()

    return tokenizer, model


rerank_tokenizer, rerank_model = load_timer(
    "BGE-reranker-base",
    load_reranker
)


def run_reranker():
    print("\nRunning BGE Reranker inference...")

    query = "How do genetic variants affect diseases?"

    documents = [
        "Genetic variants can influence disease susceptibility.",
        "The weather is sunny today.",
        "DNA mutations may alter protein function."
    ]

    pairs = [
        [query, document]
        for document in documents
    ]

    inputs = rerank_tokenizer(
        pairs,
        padding=True,
        truncation=True,
        return_tensors="pt"
    ).to(DEVICE)

    with torch.inference_mode():
        outputs = rerank_model(**inputs)

    scores = outputs.logits.view(-1)

    print("\nReranking scores:")

    for document, score in zip(documents, scores):
        print(f"{score.item():.4f} | {document}")

    del inputs, outputs, scores


# ============================================================
# 8. ALL MODELS ARE NOW LOADED
# ============================================================

print("\n" + "=" * 65)
print("ALL FOUR MODELS LOADED")
print("=" * 65)

get_memory()

print("\nStarting inference tests...")
print("All models remain loaded during these tests.")


# ============================================================
# 9. SEQUENTIAL INFERENCE TESTS
# ============================================================

tests = [
    ("DNABERT-2", run_dnabert),
    ("Qwen3", run_qwen),
    ("Sentence Transformer", run_sentence_transformer),
    ("BGE Reranker", run_reranker),
]

results = []

for name, test_function in tests:

    print("\n" + "=" * 65)
    print(f"TESTING: {name}")
    print("=" * 65)

    start = time.time()

    try:
        test_function()

        if DEVICE.type == "mps":
            torch.mps.synchronize()

        elapsed = time.time() - start

        print(f"\n{name}: SUCCESS")
        print(f"Inference time: {elapsed:.2f} seconds")

        results.append((name, "SUCCESS", elapsed))

    except Exception as error:

        print(f"\n{name}: FAILED")
        print("Error:", repr(error))

        results.append((name, "FAILED", 0))

    get_memory()

    gc.collect()

    if DEVICE.type == "mps":
        torch.mps.empty_cache()


# ============================================================
# 10. FINAL RESULTS
# ============================================================

print("\n" + "=" * 65)
print("BIOMIND STRESS TEST RESULTS")
print("=" * 65)

for name, status, elapsed in results:
    print(
        f"{name:<25} | {status:<10} | {elapsed:.2f}s"
    )

print("\nFinal memory status:")
get_memory()

print("\nStress test completed.")
