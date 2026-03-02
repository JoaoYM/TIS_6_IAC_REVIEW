import requests
from pathlib import Path

def carregar_query_graphql(caminho_arquivo: str) -> str:
    caminho = Path(caminho_arquivo)
    if not caminho.is_file():
        raise FileNotFoundError(f"Arquivo de query não encontrado: {caminho_arquivo}")
    return caminho.read_text(encoding="utf-8")

def fetch_repositories(token: str, query_string: str, limit: int = 20, cursor: str = None) -> dict:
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

    response = requests.post(url, json={'query': query, 'variables': variables}, headers=headers)
    
    if response.status_code == 200:
        return response.json()
    else:
        raise Exception(f"Erro na API GraphQL (Status {response.status_code}): {response.text}")