import requests
from pathlib import Path

# reuse a single Session across all GitHub API calls to benefit from connection pooling
_session = requests.Session()

# cache the GraphQL query so the file is only read once
_loaded_query: str | None = None

# --- PARTE 1: BUSCA DE REPOSITÓRIOS (GRAPHQL) ---

def carregar_query_graphql(caminho_arquivo: str) -> str:
    """Lê o conteúdo do arquivo .graphql (cached após a primeira leitura)."""
    global _loaded_query
    if _loaded_query is not None:
        return _loaded_query
    caminho = Path(caminho_arquivo)
    if not caminho.is_file():
        raise FileNotFoundError(f"Arquivo de query não encontrado: {caminho_arquivo}")
    _loaded_query = caminho.read_text(encoding="utf-8")
    return _loaded_query

def fetch_repositories(token: str, query_string: str, limit: int = 20, cursor: str = None) -> dict:
    """Executa uma query GraphQL na API do GitHub para buscar repositórios."""
    url = "https://api.github.com/graphql"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    query = carregar_query_graphql("query.graphql")
    
    variables = {
        "searchQuery": query_string,
        "first": limit,
        "after": cursor
    }

    # use session for connection reuse
    response = _session.post(url, json={'query': query, 'variables': variables}, headers=headers)
    
    if response.status_code == 200:
        return response.json()
    else:
        raise Exception(f"Erro na API GraphQL (Status {response.status_code}): {response.text}")

def buscar_arquivos_no_repositorio(token: str, repositorio: str, branch: str, extensoes_validas: tuple) -> list:
    url_tree = f"https://api.github.com/repos/{repositorio}/git/trees/{branch}?recursive=1"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    
    response = _session.get(url_tree, headers=headers)
    if response.status_code != 200:
        return []

    arvore = response.json().get('tree', [])
    # Agora filtra dinamicamente dependendo do framework
    arquivos = [
        item['path'] for item in arvore 
        if item['type'] == 'blob' and item['path'].endswith(extensoes_validas)
    ]
    return arquivos

def baixar_conteudo_arquivo(token: str, repositorio: str, branch: str, caminho_arquivo: str) -> str:
    """
    Faz o download do texto bruto (raw) de um arquivo específico no GitHub.
    """
    url_raw = f"https://raw.githubusercontent.com/{repositorio}/{branch}/{caminho_arquivo}"
    headers = {
        "Authorization": f"Bearer {token}"
    }
    
    # use shared session for better performance
    response = _session.get(url_raw, headers=headers)
    
    if response.status_code == 200:
        return response.text
    else:
        return ""