import os
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env
load_dotenv()

# Validação simples para garantir que o token existe
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

if not GITHUB_TOKEN:
    raise ValueError("Erro: A variável GITHUB_TOKEN não foi encontrada no arquivo .env.")