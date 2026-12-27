import numpy as np


def create_vector_store(embeddings):
    return np.ascontiguousarray(embeddings, dtype=np.float32)


def search_vector_store(index, query_embedding, chunks, top_k=5):
    if top_k <= 0 or not chunks:
        return []
    scores = index @ query_embedding[0]
    return [chunks[i] for i in np.argsort(-scores)[:min(top_k, len(chunks))]]
