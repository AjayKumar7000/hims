"""Check that GLM-OCR is installed and download it if it is missing.

Usage (from the hims folder):
    backend\\.venv\\Scripts\\python.exe scripts\\setup_ocr.py          # Windows
    backend/.venv/bin/python scripts/setup_ocr.py                     # Linux/macOS

Default engine: GLM-OCR served by Ollama (https://ollama.com), model "glm-ocr"
from the official Ollama library (see the zai-org/GLM-OCR model card).
Everything runs on this machine; patient images are never sent elsewhere.

Options:
    --engine transformers   Download zai-org/GLM-OCR from Hugging Face instead
                            (needs: pip install torch transformers accelerate huggingface_hub)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import urllib.request

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "glm-ocr"
HF_REPO = "zai-org/GLM-OCR"


def ollama_running() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as r:
            json.load(r)
        return True
    except Exception:
        return False


def ollama_has_model() -> bool:
    with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as r:
        models = json.load(r).get("models", [])
    return any(m.get("name", "").split(":")[0] == MODEL for m in models)


def gpu_info() -> str:
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                return "NVIDIA GPU: " + out.stdout.strip()
        except Exception:
            pass
    return "No NVIDIA GPU found: OCR will run on the CPU (roughly 15-60 seconds per page)."


def setup_ollama() -> int:
    if not shutil.which("ollama"):
        print("Ollama is not installed.")
        print("  1. Download and install it from https://ollama.com/download")
        print("  2. Run this script again.")
        return 1
    if not ollama_running():
        print("Ollama is installed but not running. Start the Ollama app (or run `ollama serve`), then retry.")
        return 1
    if ollama_has_model():
        print(f"GLM-OCR is already installed in Ollama (model '{MODEL}').")
    else:
        print(f"Downloading GLM-OCR ('{MODEL}', about 2.7 GB). This happens once...")
        result = subprocess.run(["ollama", "pull", MODEL])
        if result.returncode != 0 or not ollama_has_model():
            print("Download failed. Check your internet connection and disk space, then retry.")
            return 1
        print("GLM-OCR downloaded.")
    print(gpu_info())
    return 0


def setup_transformers() -> int:
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print("Install first: pip install torch transformers accelerate huggingface_hub")
        return 1
    path = snapshot_download(HF_REPO)
    print(f"GLM-OCR downloaded to {path}")
    print("Set HIMS_OCR_PROVIDER=glm-transformers in .env")
    print(gpu_info())
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--engine", choices=["ollama", "transformers"], default="ollama")
    args = p.parse_args()
    return setup_ollama() if args.engine == "ollama" else setup_transformers()


if __name__ == "__main__":
    sys.exit(main())
