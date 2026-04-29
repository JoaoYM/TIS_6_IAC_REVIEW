import os
import subprocess
from typing import List

from config import (
    LLM_PROVIDER,
    GEMINI_API_KEY,
    COPILOT_MODEL,
)

# defer import of Google Gemini SDK until it's actually needed
genai = None

# cached GenerativeModel so it is not rebuilt on every generate() call
_gemini_model = None


def configure():
    """Initialize the chosen LLM provider. Should be called once at program startup."""
    if LLM_PROVIDER == "gemini":
        global genai
        if genai is None:
            try:
                import google.generativeai as genai_module
                genai = genai_module
            except ImportError:
                raise ImportError("google-generativeai is required for Gemini provider")
        genai.configure(api_key=GEMINI_API_KEY)
    elif LLM_PROVIDER == "copilot":
        # ensure the CLI is on the path and usable
        if subprocess.run(["which", "copilot"], capture_output=True).returncode != 0:
            raise RuntimeError("Copilot CLI não está disponível no PATH.")
        # optionally we could verify login by executing a harmless command
        try:
            subprocess.run(["copilot", "--version"], check=True, capture_output=True)
        except Exception:
            # ignore; user might not be logged in yet
            pass
    else:
        raise ValueError(f"Provedor desconhecido: {LLM_PROVIDER}")


def generate(prompt: str, max_tokens: int = 1000) -> str:
    """Generate text from the selected LLM provider using a simple prompt.

    The function returns the raw text produced by the model.
    """
    if LLM_PROVIDER == "gemini":
        # ensure SDK imported
        global genai, _gemini_model
        if genai is None:
            import google.generativeai as genai
        # create model lazily and cache it for the lifetime of the process
        if _gemini_model is None:
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            _gemini_model = genai.GenerativeModel(model_name)
        response = _gemini_model.generate_content(prompt)
        return response.text

    elif LLM_PROVIDER == "copilot":
        # call the Copilot CLI non-interactively
        cmd: List[str] = ["copilot", "-p", prompt]
        if COPILOT_MODEL:
            cmd += ["--model", COPILOT_MODEL]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"Copilot CLI falhou: {result.stderr.strip()}")
        return result.stdout.strip()

    else:
        raise ValueError(f"LLM_PROVIDER desconhecido: {LLM_PROVIDER}")
