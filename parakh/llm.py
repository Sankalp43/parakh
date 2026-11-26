"""Small local model wrapper (llama.cpp). Everything runs on the CPU, offline."""
import json
import os
import time
from functools import lru_cache
from pathlib import Path

MODELS_DIR = Path(os.environ.get("PARAKH_MODELS", Path(__file__).resolve().parent.parent / "models"))
DEFAULT_MODEL = os.environ.get("PARAKH_MODEL", "Llama-3.2-3B-Instruct-Q4_K_M.gguf")

KNOWN = {
    "gemma-3-1b": ("bartowski/google_gemma-3-1b-it-GGUF", "google_gemma-3-1b-it-Q4_K_M.gguf"),
    "qwen2.5-1.5b": ("Qwen/Qwen2.5-1.5B-Instruct-GGUF", "qwen2.5-1.5b-instruct-q4_k_m.gguf"),
    "llama-3.2-3b": ("bartowski/Llama-3.2-3B-Instruct-GGUF", "Llama-3.2-3B-Instruct-Q4_K_M.gguf"),
}


def download(name="llama-3.2-3b"):
    from huggingface_hub import hf_hub_download
    repo, fn = KNOWN[name]
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    return hf_hub_download(repo, fn, local_dir=str(MODELS_DIR))


@lru_cache(maxsize=2)
def get(model_file=None, n_ctx=4096):
    from llama_cpp import Llama
    path = MODELS_DIR / (model_file or DEFAULT_MODEL)
    if not path.exists():
        raise FileNotFoundError(f"Model not found: {path}. Run: python -m parakh.cli download")
    # use_mmap=False: llama.cpp repacks weights for faster CPU matmul; with mmap on, both copies stay
    # resident (4.4 GB for the 3B model instead of 2.8 GB) at no speed gain.
    return Llama(str(path), n_ctx=n_ctx, n_threads=os.cpu_count(), use_mmap=False, verbose=False)


class Stats:
    calls = 0
    prompt_tokens = 0
    completion_tokens = 0
    seconds = 0.0

    @classmethod
    def reset(cls):
        cls.calls = cls.prompt_tokens = cls.completion_tokens = 0
        cls.seconds = 0.0


def chat(messages, schema=None, max_tokens=256, temperature=0.0, model_file=None, stream_cb=None):
    llm = get(model_file)
    kw = dict(messages=messages, max_tokens=max_tokens, temperature=temperature)
    if schema is not None:
        kw["response_format"] = {"type": "json_object", "schema": schema}
    t = time.time()
    if stream_cb:
        text = ""
        for ch in llm.create_chat_completion(stream=True, **kw):
            d = ch["choices"][0]["delta"].get("content")
            if d:
                text += d
                stream_cb(text)
        Stats.calls += 1
        Stats.seconds += time.time() - t
        return text
    out = llm.create_chat_completion(**kw)
    Stats.calls += 1
    Stats.seconds += time.time() - t
    Stats.prompt_tokens += out["usage"]["prompt_tokens"]
    Stats.completion_tokens += out["usage"]["completion_tokens"]
    text = out["choices"][0]["message"]["content"]
    if schema is not None:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    return text
