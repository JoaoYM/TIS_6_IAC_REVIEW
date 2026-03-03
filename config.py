import os
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env
load_dotenv()

# Validação simples para garantir que o token existe
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GITHUB_TOKEN:
    raise ValueError("Erro: A variável GITHUB_TOKEN não foi encontrada no arquivo .env.")

if not GEMINI_API_KEY:
    raise ValueError("Erro: A variável GEMINI_API_KEY não foi encontrada no arquivo .env.")