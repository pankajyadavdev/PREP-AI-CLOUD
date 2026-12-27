"""MiniLM inference with a shared, read-only CPU session and no runtime downloads."""
from functools import lru_cache
from pathlib import Path
import numpy as np

MODEL = Path(__file__).resolve().parents[1] / "model"


@lru_cache(maxsize=1)
def get_embedding_model():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(MODEL / "model_quint8_avx2.onnx"),
                                   sess_options=options, providers=["CPUExecutionProvider"])
    return tokenizer, session


def create_embeddings(texts):
    tokenizer, session = get_embedding_model()
    vectors = []
    for offset in range(0, len(texts), 8):
        batch = tokenizer.encode_batch(texts[offset:offset+8])
        ids = np.asarray([x.ids for x in batch], dtype=np.int64)
        mask = np.asarray([x.attention_mask for x in batch], dtype=np.int64)
        tokens = session.run(None, {"input_ids": ids, "attention_mask": mask,
                                    "token_type_ids": np.zeros_like(ids)})[0]
        # Mean pooling followed by unit normalization for cosine search.
        pooled = (tokens * mask[..., None].astype(np.float32)).sum(axis=1)
        vectors.append(pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9))
    return np.concatenate(vectors)


def create_query_embedding(query):
    return create_embeddings([query])
