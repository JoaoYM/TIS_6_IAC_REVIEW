import os
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env
load_dotenv()

# tokens / chaves necessários para acessar APIs
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Qual provedor LLM utilizar (gemini | copilot)
# por padrão usamos 'copilot' para aproveitar o CLI gratuito de Copilot
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "copilot").lower()

# Configuração para Copilot CLI (quando LLM_PROVIDER == 'copilot')
COPILOT_MODEL = os.getenv("COPILOT_MODEL")  # opcional, selecione o modelo via flag --model

# validações básicas
if not GITHUB_TOKEN:
    raise ValueError("Erro: A variável GITHUB_TOKEN não foi encontrada no arquivo .env.")

if LLM_PROVIDER == "gemini":
    if not GEMINI_API_KEY:
        raise ValueError("Erro: A variável GEMINI_API_KEY não foi encontrada no arquivo .env.")
elif LLM_PROVIDER == "copilot":
    # apenas garantir que a CLI esteja instalada; login é responsabilidade do usuário
    import shutil
    if shutil.which("copilot") is None:
        raise ValueError("Copilot CLI não encontrado no PATH. Instale-o para usar o provedor 'copilot'.")
else:
    raise ValueError(f"LLM_PROVIDER desconhecido: {LLM_PROVIDER}. Escolha 'gemini' ou 'copilot'.")