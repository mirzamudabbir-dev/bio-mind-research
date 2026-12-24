
from pathlib import Path
from huggingface_hub import snapshot_download

MODEL_ID = "zhihan1996/DNABERT-2-117M"
MODEL_REVISION = "7bce263b15377fc15361f52cfab88f8b586abda0"

# Download the complete model repository locally at the pinned revision
model_dir = Path(
    snapshot_download(
        repo_id=MODEL_ID,
        revision=MODEL_REVISION,
        local_dir="models/dnabert2-mps"
    )
)

print("Model downloaded:", model_dir)

# Locate the optional Triton implementation
triton_file = model_dir / "flash_attn_triton.py"

if not triton_file.exists():
    raise FileNotFoundError(
        f"Could not find {triton_file}. "
        "Inspect the downloaded model repository."
    )

# Disable optional Triton acceleration.
# DNABERT-2 will use its existing PyTorch fallback.
triton_file.write_text(
    '"""MPS-compatible Triton fallback."""\n'
    'flash_attn_qkvpacked_func = None\n'
)

print("Optional Triton acceleration disabled.")
print("DNABERT-2 is prepared for PyTorch/MPS.")
