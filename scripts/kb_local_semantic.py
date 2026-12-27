"""Optional local embedding scores. The normal KB process stays dependency-free."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import subprocess
import sys


@dataclass
class LocalSemantic:
    python: Path
    model: Path
    max_passages: int
    timeout: int
    query_prefix: str
    _process: subprocess.Popen | None = field(default=None, init=False, repr=False, compare=False)
    _failed: bool = field(default=False, init=False, repr=False, compare=False)

    @classmethod
    def configured(cls, config: object):
        if not isinstance(config, dict) or not config.get("model"):
            return None
        try:
            python = Path(config.get("python") or sys.executable).expanduser()
            model = Path(config["model"]).expanduser()
            if (not python.is_absolute() or not os.access(python, os.X_OK)
                    or not model.is_absolute() or not (model / "config.json").is_file()):
                return None
            return cls(python, model, min(48, max(1, int(config.get("max_passages", 32)))),
                       min(60, max(1, int(config.get("timeout_seconds", 30)))),
                       str(config.get("query_prefix", "为这个句子生成表示以用于检索相关文章："))[:160])
        except (OSError, TypeError, ValueError):
            return None

    def close(self):
        proc, self._process = self._process, None
        if proc is None:
            return
        with proc:
            try:
                proc.stdin.close()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()

    def _exchange(self, message):
        proc = self._process
        proc.stdin.write(message + "\n")
        proc.stdin.flush()
        return proc.stdout.readline(4096)

    def scores(self, query: str, passages: list[str]) -> list[float]:
        if self._failed or not passages or len(passages) > self.max_passages:
            return []
        request = {"query": self.query_prefix + query[:512], "passages": [text[:1800] for text in passages]}
        try:
            if self._process is None:
                self._process = subprocess.Popen(
                    [str(self.python), "-I", "-B", str(Path(__file__).resolve()), str(self.model)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8",
                    env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                         "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false"},
                )
            # Cover the write as well as the read: a cold or hung Python process
            # may not yet be consuming a request larger than the pipe buffer.
            with ThreadPoolExecutor(max_workers=1) as io:
                try:
                    line = io.submit(self._exchange, json.dumps(request)).result(timeout=self.timeout)
                except TimeoutError:
                    self._process.kill()
                    raise
            scores = json.loads(line)
            if (line.endswith("\n") and isinstance(scores, list) and len(scores) == len(passages)
                    and all(type(value) in (float, int) and math.isfinite(value) and -1 <= value <= 1
                            for value in scores)):
                return scores
        except (OSError, TimeoutError, ValueError, OverflowError, subprocess.SubprocessError):
            pass
        # Failed workers must not consume further batches or shift responses.
        self._failed = True
        self.close()
        return []


def _worker(model: str) -> None:
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(2)
    tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True, trust_remote_code=False)
    encoder = AutoModel.from_pretrained(model, local_files_only=True, trust_remote_code=False,
                                         use_safetensors=True).eval()
    for line in sys.stdin:
        request = json.loads(line)
        texts = [request["query"], *request["passages"]]
        embeddings = []
        with torch.inference_mode():
            for start in range(0, len(texts), 8):
                batch = tokenizer(texts[start:start + 8], padding=True, truncation=True,
                                  max_length=256, return_tensors="pt")
                vectors = encoder(**batch).last_hidden_state[:, 0]
                embeddings.append(torch.nn.functional.normalize(vectors, p=2, dim=1))
            vectors = torch.cat(embeddings)
            scores = (vectors[1:] @ vectors[0]).clamp(-1, 1).tolist()
        print(json.dumps(scores, allow_nan=False), flush=True)


if __name__ == "__main__":
    _worker(sys.argv[1])
