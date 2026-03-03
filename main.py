import sys
import time
import requests
import base64
import pandas as pd

# ensure output is encoded as UTF-8 (helps when repo names contain … or emojis)
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    # older Python or non-TTY may not support reconfigure but that's fine
    pass

from config import GITHUB_TOKEN, LLM_PROVIDER
from graphql_client import fetch_repositories
from analyze_repo import analisar_repositorio
from llm_client import configure, generate

# --- CONFIGURAÇÃO DA IA (flexível entre Gemini ou Copilot) ---
configure()
# note: the concrete model name is chosen at call time by llm_client.generate()

def baixar_readme(repositorio: str) -> str:
    """Baixa o conteúdo do README.md do repositório via API do GitHub."""
    url = f"https://api.github.com/repos/{repositorio}/readme"
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}"}
    response = requests.get(url, headers=headers)
    
    if response.status_code == 200:
        dados = response.json()
        if 'content' in dados:
            return base64.b64decode(dados['content']).decode('utf-8', errors='ignore')
    return ""

def ia_juiza_classificar_repo(repositorio: str, descricao: str, readme_texto: str) -> str:
    """Usa o LLM para decidir se o repositório é uma Aplicação Final ou uma Ferramenta/Módulo."""
    # Se o README for gigante, pegamos apenas os primeiros 3000 caracteres (suficiente para entender o repo)
    texto_contexto = readme_texto[:20000] if readme_texto else ""

    # print(f"    [IA] Classificando o repositório '{repositorio}' com base no README/descrição...")
    # print(f"    [IA] Contexto para a IA (primeiros 20000 chars do README ou descrição):\n    ---\n    {texto_contexto}...\n    ---") # print dos primeiros 500 chars para debug
    
    prompt = f"""
    Você é um pesquisador acadêmico rigoroso avaliando repositórios do GitHub.
    Sua missão é classificar o repositório '{repositorio}'.
    
    Abaixo está a descrição deste repositório
    ---
    {descricao}
    ---

    E abaixo está o conteúdo do README (ou parte dele, se for muito longo):
    ---
    {texto_contexto}
    ---
    
    Com base neste texto, este repositório é:
    1. Uma aplicação de software final, sistema em produção, SaaS, API ou infraestrutura corporativa real.
    2. Uma ferramenta de desenvolvedor, biblioteca, módulo reutilizável, CLI, plugin, linter, blueprint ou material de estudo.
    
    Responda APENAS com a palavra "APP" se for a opção 1.
    Responda APENAS com a palavra "FERRAMENTA" se for a opção 2.
    """

    try:
        resposta_texto = generate(prompt)
        veredito = resposta_texto.strip().upper()
        return "APP" if "APP" in veredito else "FERRAMENTA"
    except Exception as e:
        print(f"      [IA] Erro FATAL da API ({LLM_PROVIDER}): {e}")
        raise Exception(f"A API do provedor {LLM_PROVIDER} falhou. Verifique o modelo ou sua conexão.")

def achatar_recursos(recursos_dict: dict) -> dict:
    if not recursos_dict:
        return {"total_always_on": 0, "total_serverless": 0, "total_storage": 0, "qtd_ec2": 0, "qtd_lambda": 0, "qtd_s3": 0}
    return {
        "total_always_on": sum(recursos_dict.get("always_on", {}).values()),
        "total_serverless": sum(recursos_dict.get("serverless", {}).values()),
        "total_storage": sum(recursos_dict.get("storage", {}).values()),
        "qtd_ec2": sum(qtd for chave, qtd in recursos_dict.get("always_on", {}).items() if "aws_instance" in chave or "AWS::EC2" in chave),
        "qtd_lambda": sum(qtd for chave, qtd in recursos_dict.get("serverless", {}).items() if "aws_lambda_function" in chave),
        "qtd_s3": sum(qtd for chave, qtd in recursos_dict.get("storage", {}).items() if "aws_s3_bucket" in chave or "AWS::S3" in chave)
    }

def main():
    print("Iniciando a Pipeline Green Cloud Miner com IA Juíza (LLM-as-a-Judge)...\n")
    
    # múltiplas estratégias de busca para cobrir diferentes tipos de IaC
    # cada entrada é um dicionário com o framework presumido (usado para escolher o parser)
    # e a query GitHub a ser enviada.
    search_specs = [
        {"framework": "Terraform", "query": 'topic:aws topic:terraform stars:10..500'},
        {"framework": "Terraform", "query": 'filename:*.tf language:Terraform stars:10..500'},
        {"framework": "Serverless", "query": 'topic:serverless-framework stars:10..500'},
        {"framework": "Serverless", "query": 'filename:serverless.yml OR filename:serverless.yaml stars:10..500'},
        {"framework": "AWS CDK", "query": 'topic:aws-cdk stars:10..500'},
        # queries adicionais para ampliar a cobertura
        {"framework": "Pulumi", "query": 'topic:pulumi stars:10..500'},
        {"framework": "CloudFormation", "query": 'filename:*.yml path:cloudformation stars:10..500'},
    ]
    
    PALAVRAS_PROIBIDAS = [
        # Filtros de Estudo/Teoria (que já tínhamos)
        "awesome", "tutorial", "interview", "exercise", "course", "study", "example", "learn", "demo", "bootcamp",
        
        # NOVOS: Filtros de Ferramentas e Ecossistema
        "module", "plugin", "library", "framework", "cli", "tool", "scanner", "security", "testing",
        "construct", "pattern", "boilerplate", "starter", "generator", "wrapper",
        # "linter", "ruleset", "adapter", "compiler", "eslint" # (filtros mais agressivos, podem ser reavaliados depois de rodar o dataset oficial)
    ]
    
    meta_por_framework = 1 # Meta (ajuste para 30 quando for rodar o dataset oficial)
    dataset_final = []

    # percorre cada estratégia de busca em vez de um dicionário estático
    for spec in search_specs:
        framework = spec["framework"]
        query = spec["query"]

        print(f"\n{'='*50}\nMinerando e Analisando: {framework} (query='{query}')\n{'='*50}")
        cursor = None
        count_framework = 0
        try:
            while count_framework < meta_por_framework:
                dados = fetch_repositories(GITHUB_TOKEN, query, limit=10, cursor=cursor)
                search_data = dados['data']['search']
                
                for repo in search_data['nodes']:
                    if not repo or not repo.get('defaultBranchRef'): continue
                        
                    nome = repo['nameWithOwner']
                    descricao = repo.get('description') or ""
                    total_commits = repo['defaultBranchRef']['target']['history']['totalCount']
                    
                    texto_analise = (nome + " " + descricao).lower()
                    if any(palavra in texto_analise for palavra in PALAVRAS_PROIBIDAS): continue
                        
                    if total_commits > 100:
                        print(f"\n[+] Extraindo: {nome}")
                        
                        # --- 1. Extração de Infra (AST Parser) ---
                        recursos_brutos = analisar_repositorio(nome, framework)
                        if not recursos_brutos:
                            print(f"    [-] Falhou ou vazio. Descartando...")
                            continue
                            
                        recursos_achatados = achatar_recursos(recursos_brutos)
                        if sum(recursos_achatados.values()) == 0:
                            print(f"    [-] Não declarou infra AWS real. Descartando...")
                            continue
                            
                        # --- 2. A MÁGICA DA IA (LLM-as-a-Judge) ---
                        print(f"    [IA] Lendo README de {nome} para classificar o projeto...")
                        readme_txt = baixar_readme(nome)
                        veredito_ia = ia_juiza_classificar_repo(nome, descricao, readme_txt)
                        
                        time.sleep(4)

                        if veredito_ia == "FERRAMENTA":
                            print(f"    [X] A IA julgou este repositório como FERRAMENTA/MÓDULO. Descartado!")
                            continue # Joga fora e vai pro próximo!
                            
                        print(f"    [V] A IA validou este repositório como APP! Salvando no Dataset.")
                        
                        # coletar metadados adicionais retornados pela query GraphQL
                        estrela = repo.get('stargazerCount', 0)
                        forks = repo.get('forkCount', 0)
                        criado = repo.get('createdAt')
                        atualizado = repo.get('updatedAt')
                        pushAt = repo.get('pushedAt')
                        cols = repo.get('collaborators', {}).get('totalCount', None)

                        # --- 3. Salvando no Dataset ---
                        linha = {
                            "framework": framework,
                            "repositorio": nome,
                            "commits": total_commits,
                            "stars": estrela,
                            "forks": forks,
                            "created_at": criado,
                            "updated_at": atualizado,
                            "pushed_at": pushAt,
                            "collaborators": cols,
                            **recursos_achatados
                        }
                        
                        dataset_final.append(linha)
                        count_framework += 1
                        print(f"[*] Progresso: {count_framework}/{meta_por_framework} repositórios válidos (Aprovados pela IA).")
                        
                        if count_framework >= meta_por_framework: break

                if search_data['pageInfo']['hasNextPage'] and count_framework < meta_por_framework:
                    cursor = search_data['pageInfo']['endCursor']
                    time.sleep(1)
                else: break
                    
        except Exception as e:
            print(f"[!] Falha na mineração: {e}")

    

    print("\n" + "=" * 50 + "\nGerando Dataset (CSV)...")
    if dataset_final:
        df = pd.DataFrame(dataset_final)
        df.to_csv("data/dataset_green_cloud_ia.csv", index=False)
        print("[V] Sucesso! Dataset puro e filtrado por IA salvo em: data/dataset_green_cloud_ia.csv")
        print(df.head(10))

if __name__ == "__main__":
    main()