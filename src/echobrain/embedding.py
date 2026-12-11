"""Optional CPU-only ONNX sentence embeddings. The loader only opens local files."""

import hashlib
import math
from array import array


class LocalEncoder:
    def __init__(self, folder):
        if not folder.is_absolute() or str(folder).startswith(("//", "\\\\")):
            raise ValueError("Expected local model directory")
        model = folder / "model.onnx"
        tokenizer = folder / "tokenizer.json"
        digest = hashlib.sha256(b"mean-pooling-v1")
        for file in (model, tokenizer):
            if file.is_symlink() or not file.is_file():
                raise ValueError("Missing local model")
            with file.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        self.fingerprint = digest.hexdigest()
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.inputs = {i.name: i.type for i in self.session.get_inputs()}
        outputs = {o.name for o in self.session.get_outputs()}
        self.output = (
            "sentence_embedding" if "sentence_embedding" in outputs else "last_hidden_state"
        )

    def encode(self, text):
        import numpy as np

        data = self.tokenizer.encode(text)
        values = {
            "input_ids": data.ids,
            "attention_mask": data.attention_mask,
            "token_type_ids": data.type_ids,
        }
        feed = {
            name: np.asarray(
                [values[name]], dtype=np.int32 if kind == "tensor(int32)" else np.int64
            )
            for name, kind in self.inputs.items()
        }
        result = self.session.run([self.output], feed)[0][0]
        if result.ndim == 2:
            result = np.average(result, axis=0, weights=data.attention_mask)
        norm = np.linalg.norm(result)
        if result.ndim != 1 or not 0 < result.size <= 8192 or not math.isfinite(norm) or norm <= 0:
            raise ValueError("Invalid embedding")
        return array("f", result / norm)

    def score(self, rows, query):
        scores = {}
        fresh = []
        for mid, body, _, _, cached in rows:
            if cached is None:
                vector = self.encode(body)
                fresh.append((mid, body, vector.tobytes()))
            else:
                vector = array("f", cached)
            scores[mid] = sum(a * b for a, b in zip(vector, query, strict=True))
        return scores, fresh
