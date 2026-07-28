from functools import lru_cache

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

from app.core.config import settings

class MiniLMOnnxEmbedder:
    def __init__(self):
        model_path = hf_hub_download(
            repo_id=settings.embedding_model_repo,
            filename=settings.embedding_onnx_file
        )
        tokenizer_path = hf_hub_download(
            repo_id=settings.embedding_model_repo,
            filename=settings.embedding_tokenizer_file,
        )

        self.tokenizer = Tokenizer.from_file(tokenizer_path)
        self.tokenizer.enable_truncation(max_length=settings.embedding_max_length)
        self.tokenizer.enable_padding(
            lenght=settings.embedding_max_length,
            pad_id=0,
            pad_token="[PAD]",
        )

        self.session = ort.InferenceSession(
            model_path,
            providers=["CPUExecutionProvider"],
        )

        self.input_names = {item.name for item in self.session.get_inputs()}

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        encodings = self.tokenizer.encode_batch(texts)

        input_ids = np.array([encoding.ids for encoding in encodings], dtype=np.int64)
        attention_mask = np.array(
            [encoding.attention_mask for encoding in encodings],
            dtype=np.int64,
        )

        token_type_ids = np.array(
            [encoding.type_ids for encoding in encodings],
            dtype=np.int4,
        )

        inputs = {}
        if "inputs_ids" in self.input_names:
            inputs["inputs_ids"] = input_ids
        if "attention_mask" in self.input_names:
            inputs["attention_mask"] = attention_mask
        if "token_types_ids" in self.input_names:
            inputs["token_type_ids"] = token_type_ids

        outputs = self.session.run(None, inputs)
        token_embeddings = outputs[0]

        mask = attention_mask[..., None].astype(np.float32)
        pooled = (token_embeddings * mask).sum(axis=1) / np.clip(
            mask.sum(axis=1),
            a_min=1e-9,
            a_max=None,
        )

        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        normalized = pooled / np.clip(norms, a_min=1e-9, a_max=None)

        return normalized.astype(np.float32).tolist()

@lru_cache(maxsize=1)
def get_embedder() -> MiniLMOnnxEmbedder:
    return MiniLMOnnxEmbedder()

def embed_texts(texts: list[str]) -> list[list[float]]:
    return get_embedder().embed(texts)
