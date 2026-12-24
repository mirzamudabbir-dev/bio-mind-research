# BioMind --- Antigravity Implementation & Build Guide

**Document type:** Engineering handoff / implementation specification\
**Project:** BioMind --- Genomic Research & Variant Intelligence
Platform\
**Status:** Architecture and local prototype validated at an early
integration level\
**Companion document:**
`BioMind_Implementation_and_Validation_Addendum.docx`\
**Baseline project document:** `BioMind_Major_Project.pdf` (retain as
the original project blueprint; this guide adds implementation decisions
and test evidence)

------------------------------------------------------------------------

## 0. Instructions to Antigravity

You are implementing BioMind, a research-support platform for genomic
sequence analysis, genetic variant intelligence, scientific literature
retrieval, and evidence-backed report generation.

Treat this file as the current engineering specification. Before editing
code:

1.  Inspect the existing repository and identify the working prototype
    files.
2.  Preserve working model-loading and inference code unless a test
    proves it must change.
3.  Build incrementally. Do not generate the entire application in one
    unreviewable change.
4.  Do not silently change model IDs, embedding dimensions, database
    technology, API contracts, or input semantics.
5.  Add tests with every module and run them before proceeding.
6.  Keep external API credentials in environment variables. Never commit
    secrets.
7.  Do not invent genomic annotations or scientific evidence. Every
    external annotation and literature claim must preserve source,
    version, identifier, and retrieval timestamp where available.
8.  The product is a research-support system, **not a clinical
    diagnostic tool**.

### Hard architectural constraints

-   Backend: **FastAPI / Python**.
-   Agent orchestration: **LangGraph**.
-   RAG implementation: **LangChain components**, with explicit
    retrieval logic where needed.
-   Database: **PostgreSQL + pgvector**.
-   Sparse retrieval: **PostgreSQL Full-Text Search**.
-   Hybrid ranking: **Python Reciprocal Rank Fusion (RRF)**.
-   Embeddings: **Sentence Transformers**, initial local model
    `BAAI/bge-small-en-v1.5`.
-   Local cross-encoder baseline: `BAAI/bge-reranker-base` (tested on
    the M1 prototype).
-   Genomic sequence model: `zhihan1996/DNABERT-2-117M`.
-   Language model: `Qwen/Qwen3-0.6B`.
-   Async jobs: **Cloudflare Workers + Cloudflare Queues + a Python
    queue-pull worker that invokes FastAPI application services**.
-   Object storage: **Cloudflare R2** for uploaded source files and
    generated artifacts.
-   **Do not use Redis.**
-   **Do not use Celery.**
-   Do not introduce another broker, cache, or task framework without
    explicit approval.
-   LangGraph execution state/checkpoints should use PostgreSQL-backed
    persistence; do not use Redis for graph state.
-   Cloudflare Workers are edge/control-plane components. They must not
    host PyTorch, Transformers, DNABERT-2, Qwen, or other
    memory-intensive model inference.

------------------------------------------------------------------------

## 1. Product definition

BioMind is a multi-model, agentic genomic research intelligence
platform. It accepts:

1.  Raw DNA sequence input (plain nucleotide string or FASTA).
2.  Genetic variant input (rsID, HGVS notation, or genomic coordinates
    with reference and alternate alleles).
3.  A research question.

It gathers authoritative genomic annotations, runs appropriate
computational analysis, retrieves scientific literature, verifies
evidence, and produces a traceable research report.

### Required output

A report should separate:

-   **Database-annotated facts**: variant/gene/transcript identifiers,
    genome assembly, consequence, population frequency, clinical
    submissions and source metadata.
-   **Computed results**: sequence embeddings, alignment results, model
    predictions and model versions.
-   **Literature-supported findings**: retrieved passages, publication
    identifiers, source links, supporting or conflicting evidence.
-   **Interpretation**: carefully qualified synthesis of the above.
-   **Uncertainty and limitations**: missing inputs, reference
    ambiguity, conflicting records, unsupported claims and further
    analyses required.

Do not represent a model embedding or similarity score as a
pathogenicity score. Do not let Qwen independently assign a clinical
classification.

------------------------------------------------------------------------

## 2. What has actually been implemented and tested

The following are observed results from the user's MacBook Air M1 with 8
GB unified memory. They are test evidence, not production guarantees.

### 2.1 Environment

-   Hardware: Apple MacBook Air M1, 8 GB unified memory.
-   OS execution path: macOS.
-   Python: 3.12.x in `.venv`.
-   Dependency runner: `uv`.
-   PyTorch: 2.16.0.
-   Transformers: 4.57.6.
-   MPS available: `True`.
-   Device selected: `mps`.
-   Project directory used: `~/Desktop/bio-mind`.

### 2.2 Four model configuration

  --------------------------------------------------------------------------------------
  Responsibility   Model                           Prototype precision Output
  ---------------- ----------------------------- --------------------- -----------------
  DNA              `zhihan1996/DNABERT-2-117M`                    FP32 768-dimensional
  representation                                                       hidden
                                                                       representation

  Language         `Qwen/Qwen3-0.6B`                              FP16 Generated text
  generation                                                           

  Text embeddings  `BAAI/bge-small-en-v1.5`               FP32/default 384-dimensional
                                                   SentenceTransformer embedding

  Cross-encoder    `BAAI/bge-reranker-base`                       FP16 Relevance logits
  reranking                                                            
  --------------------------------------------------------------------------------------

All four models were loaded in one Python process and remained resident
while inference tests ran sequentially.

### 2.3 DNABERT-2 Apple Silicon workaround

The DNABERT-2 repository's custom code attempts to import Triton. Triton
is not available in the current Apple Silicon environment. Do not try to
install Triton for this setup.

A local snapshot was prepared at `models/dnabert2-mps/`. Its
`flash_attn_triton.py` was patched to expose:

``` python
# MPS-compatible Triton fallback
flash_attn_qkvpacked_func = None
```

This disables the optional Triton acceleration and allows the model to
use the PyTorch attention fallback. A warning about falling back to
PyTorch attention is expected.

The model was loaded from the local path with `trust_remote_code=True`
and `BertConfig`. Its custom forward method returns a tuple in this
environment. Use `outputs[0]` for the last hidden state when the output
is a tuple; otherwise use `outputs.last_hidden_state`.

The pooler warning (`pooler.dense.*` newly initialized) appeared during
loading. The prototype uses last hidden states and masked mean pooling,
not the pooler. Do not use the pooler as a pretrained output unless it
is separately trained/validated.

**Security/maintenance note:** the local snapshot contains remote model
code. Keep it version-pinned, inspect changes before updating, and do
not blindly execute changed remote code.

### 2.4 Standalone model stress test

Observed results:

  Model               Result
  ------------------- -----------------------------------------
  DNABERT-2           Inference passed after tuple-output fix
  Qwen3 0.6B          Generation passed
  BGE-small-en-v1.5   Embedding passed
  BGE-reranker-base   Reranking passed

The four models loaded together. A representative final snapshot showed
approximately:

-   MPS allocated: 2.21 GB.
-   MPS driver memory: 2.60 GB.
-   System available memory: 1.12 GB.
-   Swap used: 2.44 GB.

These values are snapshots, not additive memory categories. MPS driver
allocation overlaps with the system's unified-memory accounting. The
non-zero swap usage indicates memory pressure.

### 2.5 End-to-end pipeline prototype

Current prototype file: `biomind_pipeline_test.py`.

Observed input: - Raw DNA sequence: 180 nucleotides. - Research
question: broad question about biological functions and disease
relevance. - Local document corpus: 3 PDF files. - Extracted chunks:
168. - Retrieval: BGE query embedding + top 10 vector similarity
results. - Reranking: BGE reranker selects top 5. - Generation: Qwen3
with maximum 220 new tokens.

Observed stage times:

  Stage                               Time
  ------------------------------ ---------
  Document extraction/chunking     0.253 s
  Embedding 168 chunks             3.264 s
  DNABERT-2 DNA representation     0.703 s
  BGE query retrieval              0.257 s
  BGE reranking                    0.394 s
  Qwen generation                  8.250 s

The sum of measured stages is approximately 13.121 seconds. The script
printed a total of 48.639 seconds because its total timer also included
model loading and time spent waiting for manual input. Do not report
48.639 seconds as pure request latency.

For the already-built local corpus, the measured post-index stages (DNA
representation + query retrieval + reranking + generation) summed to
approximately 9.604 seconds for this short test. This is one
observation, not a performance SLA.

Observed final memory snapshot: - MPS allocated: approximately 2.21
GB. - MPS driver memory: approximately 2.60 GB. - System available
memory: approximately 1.15 GB. - Swap used: approximately 2.97 GB.

### 2.6 What passed

-   All four models load together on the M1.
-   DNABERT-2 creates token-level and pooled sequence embeddings.
-   Qwen generates a response.
-   BGE-small creates 384-dimensional text embeddings.
-   BGE reranker produces scores and ranking.
-   Local PDF extraction and chunking execute.
-   Retrieval → reranking → generation executes end to end.

### 2.7 What did not pass scientifically / what remains unimplemented

The first integrated run retrieved five passages from the same
general-genomics PDF. The passages were generic and did not identify the
supplied 180-nt sequence or substantiate a disease association.

The Qwen response then made broad statements that were not
sequence-specific. This is a **scientific relevance and grounding
failure**, even though the software execution succeeded.

The prototype's DNABERT-2 embedding is calculated and retained
separately. It is not fed into a trained fusion model or a calibrated
prediction head. The LLM must not claim to interpret the embedding's
numerical values.

The prototype embeds all documents every time it runs. It does not yet
use PostgreSQL/pgvector for persistent indexing. It uses in-memory
vectors for the test.

The current prototype supports only raw sequence input. The variant
workflow is a planned requirement, not implemented.

The current prototype uses a manual prompt and a single generation call.
It is not yet a LangGraph agent workflow.

------------------------------------------------------------------------

## 3. Target input contracts

BioMind must support both raw sequence and variant input. These are
distinct workflows and must be represented as typed, validated inputs.

### 3.1 Raw sequence request

Minimum request fields:

``` json
{
  "input_type": "sequence",
  "sequence": "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG...",
  "sequence_format": "raw",
  "organism": "Homo sapiens",
  "genome_assembly": null,
  "research_question": "What is known about this sequence region?"
}
```

Support `raw` and `fasta` input. Strip FASTA headers and whitespace
safely. Accept A/C/G/T and optionally N. Reject invalid symbols with a
clear validation error. Preserve the original submitted sequence and a
normalized sequence checksum.

Do not assume that an arbitrary sequence is human, coding, a gene, or
disease-associated. If organism/reference assembly is unknown, sequence
identification must be a separate annotation step.

### 3.2 Variant request

Support a discriminated variant request with one of these
representations:

-   rsID.
-   HGVS expression.
-   Genomic coordinates plus reference/alternate alleles.

For coordinate input, require: - organism/taxon; - genome assembly
(explicit; do not silently assume GRCh37 or GRCh38); -
chromosome/contig; - 1-based position; - reference allele; - alternate
allele.

Example:

``` json
{
  "input_type": "variant",
  "variant": {
    "representation": "genomic",
    "organism": "Homo sapiens",
    "genome_assembly": "GRCh38",
    "chromosome": "17",
    "position": 7674220,
    "reference_allele": "C",
    "alternate_allele": "T"
  },
  "research_question": "What evidence exists for this variant?"
}
```

This is an illustrative schema example, not a claim that the example
coordinate/alleles represent a validated variant.

### 3.3 Combined request

Allow sequence + variant in one request. Validate whether the variant
can be mapped to the supplied sequence only when reference context,
strand, coordinate system and assembly are known. Do not infer
coordinate correspondence from a raw string alone.

``` json
{
  "input_type": "combined",
  "sequence": {
    "sequence": "ATGC...",
    "sequence_format": "raw",
    "organism": "Homo sapiens",
    "genome_assembly": "GRCh38"
  },
  "variant": {
    "representation": "genomic",
    "chromosome": "17",
    "position": 7674220,
    "reference_allele": "C",
    "alternate_allele": "T",
    "genome_assembly": "GRCh38"
  },
  "research_question": "Investigate the sequence and variant evidence."
}
```

------------------------------------------------------------------------

## 4. Target architecture --- no Redis, no Celery

### 4.1 Responsibility split

**Cloudflare Workers** - Edge/API gateway. - Authentication integration,
request validation at the edge, rate limiting and routing. - Create a
research job record through FastAPI or a narrowly scoped internal
endpoint. - Publish a small job message to Cloudflare Queues. - Return a
job ID to the client. - Do not run Python ML models or heavy
bioinformatics.

**Cloudflare Queues** - Durable asynchronous job transport. - Buffer
research and ingestion jobs. - Retry failed deliveries. - Configure a
dead-letter queue (DLQ). - Queue messages contain IDs and object
references, not full FASTA/VCF/PDF payloads. - Assume at-least-once
delivery. Consumers must be idempotent using `job_id`/idempotency keys.

**Python queue-pull worker** - A separate Python process/service, not
Celery. - Pull messages from Cloudflare Queues using the documented
pull-consumer HTTP API. - Validate the job message. - Claim the job in
PostgreSQL using a transaction/lease or atomic status transition. -
Invoke the same application service used by FastAPI. - Run LangGraph and
model/bioinformatics tasks. - Persist state, stage events, outputs and
errors to PostgreSQL. - Acknowledge the queue message only after the job
state/output is durably committed. - Retry transient errors; mark
permanent errors and route exhausted messages to DLQ.

**FastAPI** - Python application API. - Pydantic request/response
schemas. - Research orchestration service. - Model loading/inference
service or client to a separate GPU inference service. - Internal job
execution endpoint only if using push-based queue delivery; prefer one
clear queue-consumption design, not both. - Job status and result
endpoints. - Document ingestion and variant/sequence analysis endpoints.

**PostgreSQL + pgvector** - Source of truth for users, projects,
research sessions, jobs, workflow state, annotations, publications,
chunks, embeddings, predictions, reports and audit events. - pgvector
stores semantic embeddings. - PostgreSQL Full-Text Search
stores/searches sparse lexical terms. - Python RRF combines dense and
lexical rankings. - LangGraph PostgreSQL checkpointer for durable graph
checkpoints. - No Redis cache, broker, or transient graph state.

**Cloudflare R2** - Original PDFs, XML, FASTA, VCF, uploaded datasets,
large generated reports and other binary objects. - Store object keys,
checksums, content type, owner/project and version metadata in
PostgreSQL. - Keep sensitive genomic files private; use short-lived
signed access or authenticated proxy downloads.

**Frontend** - React + Vite + TypeScript + Tailwind CSS. - Cloudflare
Worker can route frontend/API requests. - Frontend submits a research
job, receives `job_id`, polls status or uses SSE/WebSocket for progress,
then fetches the report.

### 4.2 Recommended async job flow

``` text
React client
   |
   v
Cloudflare Worker (edge gateway)
   |
   +----> FastAPI: validate request, create research_jobs row
   |
   v
Cloudflare Queue: research-jobs
   |
   v
Python queue-pull worker (no Celery)
   |
   v
FastAPI application service / LangGraph
   |
   +--> Variant annotation tools
   +--> Sequence analysis / DNABERT-2
   +--> RAG retrieval / pgvector + PostgreSQL FTS
   +--> Reranking
   +--> Evidence verification
   +--> Qwen report generation
   |
   v
PostgreSQL (job status, checkpoints, results, audit)
   |
   +--> Cloudflare R2 (large source files and reports)
   |
   v
React client retrieves status/report
```

Cloudflare Queues supports pull consumers for external HTTP-speaking
infrastructure. Use that model for the Python worker if it is the
selected implementation. Do not create a custom Redis queue.

### 4.3 Queue reliability rules

Cloudflare Queues delivery is at least once by default. Duplicate
delivery is possible. Therefore:

-   `job_id` is the idempotency key.
-   Use unique constraints and atomic status transitions.
-   A worker must not create duplicate reports or duplicate annotation
    records on redelivery.
-   Acknowledge only after durable database commit.
-   Set retry policy and DLQ.
-   Record attempt count, error category, last error and timestamps.
-   Distinguish retryable errors (timeouts, rate limits, temporary
    upstream failures) from permanent errors (invalid input, unsupported
    assembly, malformed VCF).
-   Do not place large sequence/file contents in queue messages; use R2
    object keys and database IDs.

### 4.4 Why Cloudflare Workers do not run the models

Cloudflare Workers are edge runtime components with a 128 MB per-isolate
memory limit. Workers also have CPU execution limits. The tested PyTorch
model stack needs a separate Python runtime on suitable CPU/GPU
infrastructure. Workers handle routing, authentication, queue publishing
and lightweight coordination; Python/FastAPI services on compute
infrastructure run DNABERT-2, Qwen, embeddings and reranking.

Do not attempt to deploy the current PyTorch models inside a Cloudflare
Worker.

### 4.5 No Redis / no Celery decision

Remove Redis and Celery from the original project blueprint's selected
stack.

  -----------------------------------------------------------------------
  Original use                        Replacement
  ----------------------------------- -----------------------------------
  Redis broker / Celery queue         Cloudflare Queues

  Celery task workers                 Python queue-pull worker service

  Redis temporary job status          PostgreSQL `research_jobs` and
                                      `job_events`

  Redis LangGraph state               PostgreSQL LangGraph checkpointer

  Redis cache                         Initially no cache; add PostgreSQL
                                      indexes and application-level
                                      bounded caching only if measured
                                      need exists

  Redis document/object cache         Cloudflare R2 for objects;
                                      PostgreSQL metadata
  -----------------------------------------------------------------------

Do not add Cloudflare Durable Objects to the MVP unless real-time
coordination needs justify them. PostgreSQL job state plus Queues is
sufficient initially.

------------------------------------------------------------------------

## 5. Technology stack

  ------------------------------------------------------------------------
  Area                    Selected technology     Responsibility
  ----------------------- ----------------------- ------------------------
  Language                Python 3.12+            Backend, AI,
                                                  bioinformatics

  Package management      `uv`                    Environments and
                                                  dependencies

  Deep learning           PyTorch                 Inference and
                                                  fine-tuning

  Model loading           Hugging Face            DNABERT-2 and Qwen
                          Transformers            

  DNA model               DNABERT-2 117M          DNA contextual
                                                  embeddings

  LLM                     Qwen3-0.6B              Planning, extraction,
                                                  explanation and reports

  Text embedding          Sentence Transformers + Scientific text
                          BGE-small-en-v1.5       embeddings

  Reranker                BGE-reranker-base local Cross-encoder reranking
                          baseline                

  RAG framework           LangChain               Loaders, document
                                                  abstractions,
                                                  retrievers, prompt/model
                                                  integrations

  Agent orchestration     LangGraph               Typed state, graph
                                                  routing, retries,
                                                  parallel branches,
                                                  checkpointing

  API                     FastAPI                 HTTP API and Python
                                                  service layer

  Validation              Pydantic v2             Requests, responses, job
                                                  messages and graph state

  SQL toolkit             SQLAlchemy 2 + Alembic  ORM and migrations

  Database                PostgreSQL              Relational source of
                                                  truth

  Vector extension        pgvector                Dense vector retrieval

  Sparse retrieval        PostgreSQL Full-Text    Lexical retrieval
                          Search                  

  Hybrid ranking          Python RRF              Combine dense and sparse
                                                  rankings

  Document parsing        PyMuPDF (`pymupdf`)     PDF extraction; use
                                                  `import pymupdf`, not
                                                  deprecated `fitz`
                                                  package import

  Scientific XML          lxml                    XML parsing

  Sequence files          BioPython               FASTA, sequence
                                                  manipulation and
                                                  utilities

  VCF parsing             cyvcf2                  VCF parsing where
                                                  appropriate

  Sequence alignment      NCBI BLASTn             Identify/align raw
                                                  sequences against
                                                  reference databases

  Variant annotation      Ensembl VEP             Consequence/transcript
                                                  annotation

  Variant normalization   Ensembl Variant Recoder Normalize supported
                          / normalization service variant representations

  Queue                   Cloudflare Queues       Durable async job
                                                  delivery

  Edge                    Cloudflare Workers      Gateway, auth/rate-limit
                                                  integration, queue
                                                  producer

  Object storage          Cloudflare R2           PDFs, FASTA, VCF,
                                                  datasets, reports

  Frontend                React + Vite +          Research UI
                          TypeScript              

  Styling                 Tailwind CSS            UI styling

  Containers              Docker                  Reproducible services

  CI                      GitHub Actions          Tests, lint, build

  Experiment tracking     MLflow                  Model experiments and
                                                  metrics
  ------------------------------------------------------------------------

### Model precision / device policy

The M1 prototype uses MPS. Production inference should be configurable
by device and precision. Do not hardcode MPS in application services.
Support CPU/MPS/CUDA selection and explicit model configuration.
Validate numerical stability for FP16 on each target. Record model ID,
revision, precision, device, tokenizer revision and inference parameters
for every result.

------------------------------------------------------------------------

## 6. RAG design

### 6.1 Ingestion pipeline (offline / background job)

1.  Accept PDF, XML, TXT, Markdown and supported publication metadata.
2.  Store original file in R2.
3.  Extract text with PyMuPDF or lxml.
4.  Extract metadata: PMID, PMCID, DOI, title, authors, publication
    date, journal, source URL, license and retrieval date where
    available.
5.  Clean boilerplate while preserving section headings, tables and
    paragraph boundaries.
6.  Chunk by scientific section/paragraph boundaries. Initial target may
    start near 800 characters with 150 overlap, then evaluate
    token-aware chunking.
7.  Embed with Sentence Transformers BGE-small-en-v1.5 (384 dimensions).
8.  Store chunk text, metadata, embedding and PostgreSQL `tsvector` in
    PostgreSQL/pgvector.
9.  Make ingestion idempotent using source ID + content checksum +
    parser/embedding version.
10. Track ingestion status and errors in PostgreSQL.

Do not embed the full corpus on every user request. The pipeline
prototype did this only as a temporary test. Production query-time
processing must reuse stored vectors.

### 6.2 Retrieval pipeline

1.  Normalize research question and identify entities/filters.
2.  Generate query embedding with the same embedding model/version.
3.  Dense retrieval using pgvector.
4.  Sparse retrieval using PostgreSQL Full-Text Search.
5.  Combine rankings using Python Reciprocal Rank Fusion.
6.  Apply metadata filters (organism, gene, variant, date, source type,
    publication type).
7.  Rerank a candidate set with the selected cross-encoder.
8.  Return top evidence passages with stable source identifiers and
    metadata.
9.  Preserve retrieval score and reranker score separately; do not
    interpret either as truth probability.
10. Pass evidence and citation metadata to Qwen.

Initial retrieval settings (top-K, chunk size, overlap) are experiment
parameters, not permanent truths. Evaluate Recall@K, Precision@K, MRR,
nDCG and citation correctness.

### 6.3 Embedding separation

Do not mix DNABERT-2 768-dimensional DNA embeddings with BGE
384-dimensional text embeddings in one vector column or compare them
using cosine similarity. They are different embedding spaces.

Store genomic embeddings separately with model/version/task metadata.
The initial product uses DNA embeddings as computational
features/results, not as text retrieval vectors. Cross-modal fusion
requires a trained and evaluated projection/fusion component and is out
of scope for the initial pipeline.

------------------------------------------------------------------------

## 7. Genomic workflows

### 7.1 Raw sequence workflow

1.  Validate raw/FASTA input and allowed alphabet.
2.  Record organism and reference assembly if supplied.
3.  Compute sequence checksum and preserve original input.
4.  Run DNABERT-2 tokenization and embedding extraction.
5.  For sequence identification, use an alignment/identification tool
    such as BLASTn against an explicitly selected database.
6.  Store alignments, identity, coverage, strand, database version and
    source.
7.  Only after a defensible match, retrieve gene/transcript/reference
    context.
8.  Retrieve literature using identified gene/region/entities plus user
    question.
9.  Rerank and generate an evidence-backed report.
10. If no confident match or reference context is missing, say so; do
    not invent a gene or disease association.

For long sequences, implement model-specific tokenization/chunking and
overlap carefully. Do not assume a simple character chunk is equivalent
to the tokenizer's token window. Preserve chunk coordinates and strand
orientation.

### 7.2 Variant workflow

1.  Parse rsID, HGVS, or genomic coordinates.
2.  Require genome assembly for coordinate-based variants.
3.  Normalize and validate reference/alternate alleles.
4.  Resolve identifiers and retrieve authoritative records.
5.  Use Ensembl VEP for transcript/gene consequences and relevant
    annotations.
6.  Retrieve ClinVar, dbSNP, gnomAD and other sources as appropriate;
    preserve version and review status.
7.  Fetch reference sequence window where available.
8.  Build reference and alternate sequence windows.
9.  Run DNABERT-2 on both windows with identical preprocessing.
10. Store embeddings and difference/features as model-derived signals
    only.
11. Retrieve literature and rerank evidence.
12. Verify source claims and conflicting classifications.
13. Qwen generates a report that distinguishes existing clinical
    submissions from computational predictions.

Do not label a variant pathogenic/benign solely from DNABERT-2 embedding
differences, LLM output, population frequency or a single database
submission.

### 7.3 Combined workflow

When both sequence and variant are submitted:

-   Verify organism, assembly, coordinate system, strand and reference
    context.
-   Check whether the variant position/alleles are consistent with the
    supplied sequence only when mapping information supports the check.
-   If the sequence is an unanchored fragment, do not infer genomic
    coordinates from its position in the input string.
-   Run sequence and variant branches independently, then reconcile
    their outputs in a deterministic verification node.
-   Report mismatches and ambiguity rather than silently choosing one
    input.

------------------------------------------------------------------------

## 8. LangGraph agent design

Use LangGraph for a stateful graph with deterministic tools and
controlled LLM reasoning. Do not create many autonomous agents without
clear responsibilities.

### 8.1 Initial graph

``` text
START
  |
Input validation
  |
Input router
  |-----------------------------|
  |                             |
Sequence branch              Variant branch
  |                             |
DNABERT-2                  Variant normalization
BLASTn / identification    Ensembl VEP / databases
  |                             |
  |----------- merge -----------|
              |
      Research planning
              |
      Literature retrieval
              |
       Reranking
              |
   Biological interpretation
              |
   Evidence verification
              |
       Report generation
              |
             END
```

Branches can run in parallel when independent. Keep tool calls
deterministic and validate outputs with Pydantic.

### 8.2 Initial node/agent responsibilities

-   `input_validation`: Pydantic validation and normalization.
-   `input_router`: route sequence, variant or combined request.
-   `sequence_analysis`: DNABERT-2, sequence alignment and sequence
    metadata.
-   `variant_annotation`: normalization, VEP and database lookups.
-   `research_planner`: create bounded research sub-questions.
-   `literature_retrieval`: LangChain retriever backed by
    PostgreSQL/pgvector + FTS.
-   `reranking`: cross-encoder reranking.
-   `biological_interpretation`: connect validated annotations and
    evidence.
-   `evidence_verification`: deterministic checks for identifiers,
    source presence, assembly consistency, evidence coverage and
    unsupported claims.
-   `report_generation`: Qwen structured report.
-   `error_handler`: classify failures, retry only safe transient
    operations.

### 8.3 Shared graph state

Use a typed Pydantic model or TypedDict with explicit fields, for
example:

-   `research_id`
-   `input_type`
-   `sequence_input`
-   `variant_input`
-   `organism`
-   `genome_assembly`
-   `sequence_analysis`
-   `variant_annotations`
-   `literature_candidates`
-   `retrieved_evidence`
-   `reranked_evidence`
-   `biological_findings`
-   `verification_results`
-   `warnings`
-   `errors`
-   `final_report`

Use PostgreSQL-backed LangGraph checkpointing. Keep large binary files
in R2 and store object references in graph state, not entire
PDF/FASTA/VCF payloads.

------------------------------------------------------------------------

## 9. PostgreSQL data model (initial)

Create migrations with Alembic. Suggested core tables:

-   `users`
-   `projects`
-   `research_sessions`
-   `research_jobs`
-   `job_events`
-   `uploaded_files`
-   `genes`
-   `variants`
-   `variant_annotations`
-   `sequence_analyses`
-   `sequence_embeddings` (model name, revision, dimension, vector,
    sequence checksum, window metadata)
-   `publications`
-   `documents`
-   `document_chunks` (text, metadata JSONB, embedding vector(384),
    tsvector)
-   `retrieval_runs`
-   `retrieval_results`
-   `model_predictions`
-   `agent_runs`
-   `verification_results`
-   `research_reports`
-   `source_records`

Use foreign keys, unique source identifiers, checksums, timestamps and
indexes. Keep embedding model version and dimension in metadata. Do not
put 768-dimensional DNABERT vectors into the 384-dimensional BGE column.

Use PostgreSQL's full-text search with pgvector hybrid retrieval. Use
HNSW only after the corpus and benchmark justify it; exact search can be
a useful baseline.

------------------------------------------------------------------------

## 10. FastAPI API contract

Use versioned endpoints under `/api/v1`.

### Research

-   `POST /api/v1/research` --- validate request, create job, publish
    queue message, return `research_id` and `job_id`.
-   `GET /api/v1/research/{research_id}` --- return status and summary.
-   `GET /api/v1/research/{research_id}/events` --- progress events (SSE
    optional).
-   `GET /api/v1/research/{research_id}/report` --- report when
    complete.
-   `POST /api/v1/research/{research_id}/cancel` --- request
    cancellation if supported safely.

### Sequence

-   `POST /api/v1/sequences/analyze`
-   `GET /api/v1/sequences/{analysis_id}`

### Variants

-   `POST /api/v1/variants/annotate`
-   `GET /api/v1/variants/{identifier}`

### Literature

-   `GET /api/v1/literature/search`
-   `POST /api/v1/literature/ingest` --- enqueue ingestion job.
-   `GET /api/v1/literature/ingest/{job_id}`

### Files

-   `POST /api/v1/files/upload-url` --- create an authorized upload URL
    / upload session for R2.
-   `GET /api/v1/files/{file_id}` --- metadata and authorized download
    information.

### Models / health

-   `GET /api/v1/models`
-   `GET /health`
-   `GET /ready`

Long-running work returns a job ID quickly. The frontend polls or
subscribes for status. Do not hold a browser HTTP request open while a
long LangGraph research workflow runs.

------------------------------------------------------------------------

## 11. Repository structure

Use a modular monorepo. Adapt existing folders rather than duplicating
modules.

``` text
biomind/
├── apps/
│   ├── api/
│   │   └── app/
│   │       ├── main.py
│   │       ├── api/v1/
│   │       ├── schemas/
│   │       ├── services/
│   │       ├── dependencies/
│   │       └── config/
│   ├── worker/
│   │   └── app/
│   │       ├── queue_consumer.py
│   │       ├── job_runner.py
│   │       └── main.py
│   └── frontend/
├── biomind/
│   ├── models/
│   │   ├── dna/
│   │   ├── llm/
│   │   ├── embeddings/
│   │   └── reranker/
│   ├── bioinformatics/
│   │   ├── sequence/
│   │   ├── alignment/
│   │   └── variants/
│   ├── rag/
│   │   ├── ingestion/
│   │   ├── parsing/
│   │   ├── chunking/
│   │   ├── embeddings/
│   │   ├── retrieval/
│   │   └── reranking/
│   ├── agents/
│   │   ├── graph.py
│   │   ├── state.py
│   │   └── nodes/
│   ├── persistence/
│   └── evaluation/
├── cloudflare/
│   └── worker/
│       ├── src/index.ts
│       └── wrangler.toml
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── pipeline/
│   └── fixtures/
├── data/
│   ├── sample_inputs/
│   └── research_docs/
├── models/                  # local ignored weights/snapshots only
├── docs/
│   ├── architecture.md
│   └── decisions/
├── experiments/
├── docker/
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
└── README.md
```

Never commit model weights, private genomic input, raw datasets,
credentials or large research corpora. Keep `.env`, `.venv`, local model
folders, user uploads and generated private data out of Git.

------------------------------------------------------------------------

## 12. Implementation phases and acceptance criteria

Build in this order. Do not jump to the frontend or many agents before
the core pipeline is reliable.

### Phase 0 --- Repository and prototype preservation

-   Inspect existing `bio-mind-stress-test.py`,
    `prepare_dnabert2_mps.py`, `biomind_pipeline_test.py` and local
    DNABERT-2 snapshot.
-   Add tests around working model loaders and inference wrappers.
-   Move code into modules only after baseline tests pass.
-   Pin model revisions and package versions.
-   Replace deprecated `fitz` import with `pymupdf`.

**Done when:** the four-model local smoke test still passes.

### Phase 1 --- Input schemas and genomic validation

-   Add Pydantic schemas for sequence, variant and combined input.
-   Add FASTA parsing and nucleotide validation.
-   Add variant coordinate validation with explicit genome assembly.
-   Add tests for invalid bases, empty sequence, malformed variant,
    missing assembly and mismatched reference allele.

**Done when:** valid/invalid inputs are deterministically
accepted/rejected with clear errors.

### Phase 2 --- Persistent RAG

-   Implement document ingestion and metadata extraction.
-   Persist files in R2 and metadata/chunks/embeddings in PostgreSQL.
-   Implement BGE-small embeddings.
-   Implement PostgreSQL FTS + pgvector retrieval + RRF.
-   Implement reranking.
-   Add ingestion idempotency and source citations.

**Done when:** a corpus is embedded once, query-time retrieval uses
stored embeddings, and results cite exact source passages.

### Phase 3 --- Genomic services

-   DNABERT-2 model wrapper and tests.
-   Sequence chunking with token-aware limits and coordinate tracking.
-   BLASTn adapter with timeout, retry, response parsing and provenance.
-   Variant normalization and Ensembl VEP adapter.
-   Store raw external response metadata and normalized annotation
    records.
-   Keep external-service failure separate from invalid user input.

**Done when:** raw sequence and variant workflows each return typed,
source-attributed annotation results or explicit uncertainty.

### Phase 4 --- LangGraph workflow

-   Define typed graph state.
-   Implement deterministic nodes first.
-   Add conditional sequence/variant/combined routing.
-   Add parallel execution only for independent branches.
-   Add PostgreSQL checkpointing.
-   Add evidence verification before generation.
-   Add structured report output.

**Done when:** one end-to-end graph test passes for sequence, variant
and combined input.

### Phase 5 --- Cloudflare async architecture

-   Build Worker gateway and queue producer.
-   Create research queue and DLQ.
-   Implement Python pull-consumer worker (no Celery).
-   Implement idempotent job claim/complete/fail transitions in
    PostgreSQL.
-   Store large files in R2.
-   Add status polling/events.
-   Test duplicate delivery, retries, DLQ, worker restart and upstream
    timeout.

**Done when:** jobs survive API process restarts and duplicate queue
deliveries do not create duplicate results.

### Phase 6 --- Frontend and reports

-   React/Vite/TypeScript UI.
-   Input mode selector: sequence, variant, combined.
-   FASTA/file upload.
-   Variant form with assembly selection.
-   Research question input.
-   Job progress, errors and report viewer.
-   Evidence citations, source metadata and limitations.

**Done when:** a user can submit all supported input types and retrieve
a complete report.

### Phase 7 --- Evaluation and deployment

-   Unit, integration and pipeline tests.
-   RAG metrics: Recall@K, Precision@K, MRR, nDCG, citation correctness.
-   Genomic model evaluation on a task-specific benchmark, not arbitrary
    examples.
-   Latency breakdown: queue delay, annotation, DNA inference,
    embedding/retrieval, reranking, generation, total.
-   Memory/CPU/GPU metrics and failure rates.
-   Docker deployment and CI.

**Done when:** repeatable evaluation results and documented known
limitations exist.

------------------------------------------------------------------------

## 13. Required test matrix

  -----------------------------------------------------------------------
  Case                                Expected behavior
  ----------------------------------- -----------------------------------
  Short raw DNA sequence              Validate, embed, attempt
                                      identification, return provenance

  Long DNA sequence                   Token-aware windows, coordinates
                                      preserved, bounded memory

  FASTA with header/wrapping          Parse and normalize correctly

  Invalid nucleotide symbol           Reject with clear error

  rsID variant                        Resolve annotation or report
                                      unavailable

  HGVS variant                        Normalize/resolve or report
                                      unsupported syntax

  Coordinate variant without assembly Reject; require assembly

  Reference allele mismatch           Flag mismatch; do not continue
                                      silently

  Combined sequence + variant         Verify mapping only with sufficient
                                      coordinate context

  No BLAST match                      Return no confident identification;
                                      no invented gene

  VEP timeout                         Retry safely and preserve job
                                      status

  Empty literature corpus             Explain no literature evidence was
                                      available

  Poor retrieval relevance            Abstain/qualify; do not fabricate
                                      evidence

  Duplicate queue message             Idempotent processing

  Worker restart mid-job              Resume/retry from durable state

  Qwen truncation                     Detect incomplete output; retry
                                      with bounded strategy or mark
                                      partial

  Unsupported claim                   Evidence verifier flags it before
                                      report finalization
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 14. Scientific safety and quality requirements

-   Never diagnose a user or claim a variant causes disease.
-   Preserve ClinVar review status and conflicting submissions.
-   Distinguish evidence from prediction.
-   Include genome assembly and transcript version.
-   Keep sequence and variant coordinates explicit.
-   Preserve source identifiers and versions.
-   Show uncertainty and missing evidence.
-   Do not use an LLM as the only verifier of another LLM's claims.
-   Do not send identifiable genomic data to third-party APIs without an
    explicit privacy and authorization decision.
-   Use public/synthetic test sequences for development.
-   Validate all source licenses and terms.
-   Treat external service responses as untrusted data.

------------------------------------------------------------------------

## 15. Antigravity working protocol

For each phase:

1.  State the files it plans to create or modify.
2.  Explain the smallest implementation step.
3.  Implement that step.
4.  Run relevant tests and show results.
5.  Summarize changed files, assumptions, failures and next step.
6.  Do not silently skip failing tests.
7.  Do not proceed to the next phase until acceptance criteria are met.

**First task for Antigravity:** inspect the current repository, map
existing files to this specification, preserve the four-model smoke test
and current end-to-end prototype, then propose a minimal Phase 0/Phase 1
implementation plan. Do not scaffold the entire product in one pass.

------------------------------------------------------------------------

## 16. Official technical references

-   Cloudflare Workers limits:
    https://developers.cloudflare.com/workers/platform/limits/
-   Cloudflare Queues overview:
    https://developers.cloudflare.com/queues/
-   Cloudflare Queues pull consumers:
    https://developers.cloudflare.com/queues/configuration/pull-consumers/
-   Cloudflare Queues delivery guarantees:
    https://developers.cloudflare.com/queues/reference/delivery-guarantees/
-   Cloudflare Queues retries and DLQ:
    https://developers.cloudflare.com/queues/configuration/batching-retries/
-   Cloudflare R2: https://developers.cloudflare.com/r2/
-   LangGraph overview:
    https://docs.langchain.com/oss/python/langgraph/overview
-   LangGraph persistence:
    https://docs.langchain.com/oss/python/langgraph/persistence
-   LangChain vector store integrations:
    https://docs.langchain.com/oss/python/integrations/vectorstores
-   pgvector: https://github.com/pgvector/pgvector
-   Ensembl VEP: https://www.ensembl.org/info/docs/tools/vep/index.html
-   NCBI BLAST: https://blast.ncbi.nlm.nih.gov/Blast.cgi

------------------------------------------------------------------------

## 17. Decision log

  -----------------------------------------------------------------------
  Decision                            Current status
  ----------------------------------- -----------------------------------
  Support raw DNA sequence input      Confirmed

  Support genetic variant input       Confirmed

  Support combined sequence + variant Confirmed as target
  input                               

  DNABERT-2 117M                      Local inference tested

  Qwen3 0.6B                          Local inference tested

  BGE-small-en-v1.5                   Local inference tested

  BGE-reranker-base                   Local inference tested

  All four models resident together   Passed for sequential small-input
  on M1                               test

  Full scientific validity            Not yet established

  Persistent PostgreSQL/pgvector RAG  Target; not yet implemented in
                                      prototype

  LangGraph orchestration             Target; not yet implemented in
                                      prototype

  FastAPI production API              Target; not yet implemented in
                                      prototype

  Cloudflare Workers + Queues         Selected target async architecture

  Cloudflare R2                       Selected object storage

  Redis                               Explicitly excluded

  Celery                              Explicitly excluded

  Human reference assembly default    Not decided; require explicit
                                      assembly for coordinate variants

  Fine-tuning                         Later phase; not required to make
                                      initial end-to-end MVP work
  -----------------------------------------------------------------------

**End of implementation guide.**
