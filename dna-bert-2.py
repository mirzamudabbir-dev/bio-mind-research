
import torch
from transformers import AutoTokenizer, AutoModel
from transformers.models.bert.configuration_bert import BertConfig

# 1. Model
MODEL_ID = "zhihan1996/DNABERT-2-117M"

# 2. Device
if torch.backends.mps.is_available():
    device = torch.device("mps")
elif torch.cuda.is_available():
    device = torch.device("cuda")
else:
    device = torch.device("cpu")

print("Using:", device)

# 3. Load tokenizer
tokenizer = AutoTokenizer.from_pretrained(
    MODEL_ID,
    trust_remote_code=True
)

# 4. Load standard BERT config
config = BertConfig.from_pretrained(MODEL_ID)

# 5. Load DNABERT-2
model = AutoModel.from_pretrained(
    MODEL_ID,
    config=config,
    trust_remote_code=True,
    torch_dtype=torch.float32
).to(device)

model.eval()

# 6. DNA sequence
dna = "ACGTAGCATCGGATCTATCTATCGACACTTGGTTATCGATCTACGAGCATCTCGTTAGC"

# 7. Tokenize
inputs = tokenizer(
    dna,
    return_tensors="pt"
).to(device)

# 8. Inference
with torch.inference_mode():
    outputs = model(**inputs)

# 9. Extract hidden states
hidden_states = outputs[0]

# 10. Mean pooling
embedding = hidden_states[0].mean(dim=0)

print("\nToken IDs:", inputs["input_ids"])
print("Hidden states shape:", hidden_states.shape)
print("Embedding shape:", embedding.shape)
print("Embedding:", embedding)
