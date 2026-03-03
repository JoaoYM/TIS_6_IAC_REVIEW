# import time
# import pandas as pd
# from config import GITHUB_TOKEN
# from analyze_repo import analisar_repositorio
# from graphql_client import fetch_repositories


# def achatar_recursos(recursos_dict: dict) -> dict:
#     if not recursos_dict:
#         return {
#             "total_always_on": 0, "total_serverless": 0, "total_storage": 0,
#             "qtd_ec2": 0, "qtd_lambda": 0, "qtd_s3": 0
#         }
#     return {
#         "total_always_on": sum(recursos_dict.get("always_on", {}).values()),
#         "total_serverless": sum(recursos_dict.get("serverless", {}).values()),
#         "total_storage": sum(recursos_dict.get("storage", {}).values()),
#         "qtd_ec2": sum(qtd for chave, qtd in recursos_dict.get("always_on", {}).items() if "aws_instance" in chave or "AWS::EC2" in chave),
#         "qtd_lambda": sum(qtd for chave, qtd in recursos_dict.get("serverless", {}).items() if "aws_lambda_function" in chave),
#         "qtd_s3": sum(qtd for chave, qtd in recursos_dict.get("storage", {}).items() if "aws_s3_bucket" in chave or "AWS::S3" in chave)
#     }

# def main():
#     print("Iniciando a Pipeline Completa do Green Cloud Miner...\n")
    
#     # queries_por_framework = {
#     #     "Terraform": 'topic:aws topic:terraform stars:10..150 "api" OR "backend" OR "app" OR "saas"',
#     #     "Serverless": 'topic:aws topic:serverless stars:10..150 "api" OR "backend" OR "app" OR "saas"',
#     #     "AWS CDK": 'topic:aws topic:aws-cdk stars:10..150 "api" OR "backend" OR "app" OR "saas"'
#     # }
#     queries_por_framework = {
#         "Terraform": 'topic:aws topic:terraform stars:10..500',
#         "Serverless": 'topic:serverless-framework stars:10..500',
#         "AWS CDK": 'topic:aws-cdk stars:10..500' 
#     }
    
#     PALAVRAS_PROIBIDAS = [
#         # Filtros de Estudo/Teoria (que já tínhamos)
#         "awesome", "tutorial", "interview", "exercise", "course", "study", "example", "learn", "demo", "bootcamp",
        
#         # NOVOS: Filtros de Ferramentas e Ecossistema
#         "module", "plugin", "library", "framework", "cli", "tool", "scanner", "security", "testing",
#         "construct", "pattern", "boilerplate", "starter", "generator", "wrapper",
#         "linter", "ruleset", "adapter", "compiler", "eslint"
#     ]
    
#     meta_por_framework = 30 # Buscará 5 de CADA (15 no total)
#     dataset_final = []

#     for framework, query in queries_por_framework.items():
#         print(f"\n{'='*50}\nMinerando e Analisando: {framework}\n{'='*50}")
#         cursor = None
#         count_framework = 0
        
#         try:
#             while count_framework < meta_por_framework:
#                 dados = fetch_repositories(GITHUB_TOKEN, query, limit=10, cursor=cursor)
#                 search_data = dados['data']['search']
                
#                 for repo in search_data['nodes']:
#                     if not repo or not repo.get('defaultBranchRef'): continue
                        
#                     nome = repo['nameWithOwner']
#                     descricao = repo.get('description') or ""
#                     total_commits = repo['defaultBranchRef']['target']['history']['totalCount']
                    
#                     texto_analise = (nome + " " + descricao).lower()
#                     if any(palavra in texto_analise for palavra in PALAVRAS_PROIBIDAS): continue
                        
#                     if total_commits > 100:
#                         print(f"\n[+] Extraindo: {nome}")
                        
#                         # Chama a função inteligente passando o framework
#                         recursos_brutos = analisar_repositorio(nome, framework)
                        
#                         if not recursos_brutos:
#                             print(f"[-] {nome} falhou ou vazio. Descartando...")
#                             continue
                            
#                         recursos_achatados = achatar_recursos(recursos_brutos)
                        
#                         # O FILTRO DE QUALIDADE FINAL: Descarta linhas com 0 recursos úteis
#                         if sum(recursos_achatados.values()) == 0:
#                             print(f"[-] {nome} não declarou infra AWS real. Descartando...")
#                             continue
                        
#                         linha = {
#                             "framework": framework,
#                             "repositorio": nome,
#                             "commits": total_commits,
#                             **recursos_achatados
#                         }
                        
#                         dataset_final.append(linha)
#                         count_framework += 1
#                         print(f"[*] Progresso: {count_framework}/{meta_por_framework} repositórios válidos.")
                        
#                         if count_framework >= meta_por_framework: break

#                 if search_data['pageInfo']['hasNextPage'] and count_framework < meta_por_framework:
#                     cursor = search_data['pageInfo']['endCursor']
#                     time.sleep(1)
#                 else: break
                    
#         except Exception as e:
#             print(f"[!] Falha na mineração: {e}")

#     print("\n" + "=" * 50 + "\nGerando Dataset (CSV)...")
#     if dataset_final:
#         df = pd.DataFrame(dataset_final)
#         df.to_csv("data/dataset_green_cloud.csv", index=False)
#         print("[V] Sucesso! Dataset unificado salvo.")
#         print(df.head(15))

# if __name__ == "__main__":
#     main()


import time
import requests
import base64
import pandas as pd
import google.generativeai as genai
from config import GITHUB_TOKEN, GEMINI_API_KEY
from graphql_client import fetch_repositories
from analyze_repo import analisar_repositorio

# --- CONFIGURAÇÃO DA IA (GEMINI) ---
genai.configure(api_key=GEMINI_API_KEY)
# Vamos usar o modelo flash porque ele é extremamente rápido e barato para ler textos
modelo_ia = genai.GenerativeModel('gemini-2.5-flash') 
# modelo_ia = genai.GenerativeModel('gemini-pro')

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
    texto_contexto = readme_texto[:3000] if readme_texto else descricao
    
    prompt = f"""
    Você é um pesquisador acadêmico rigoroso avaliando repositórios do GitHub.
    Sua missão é classificar o repositório '{repositorio}'.
    
    Abaixo está a introdução do README (ou descrição) deste repositório:
    ---
    {texto_contexto}
    ---
    
    Com base neste texto, este repositório é:
    1. Uma aplicação de software final, sistema em produção, SaaS, API ou infraestrutura corporativa real.
    2. Uma ferramenta de desenvolvedor, biblioteca, módulo reutilizável, CLI, plugin, linter, blueprint ou material de estudo.
    
    Responda APENAS com a palavra "APP" se for a opção 1.
    Responda APENAS com a palavra "FERRAMENTA" se for a opção 2.
    """
    
    # try:
    #     resposta = modelo_ia.generate_content(prompt)
    #     veredito = resposta.text.strip().upper()
    #     # Garante que a IA só devolva as duas opções
    #     return "APP" if "APP" in veredito else "FERRAMENTA"
    # except Exception as e:
    #     print(f"      [IA] Erro ao classificar: {e}. Descartando por segurança.")
    #     return "FERRAMENTA" # Na dúvida, descarta.
    try:
        resposta = modelo_ia.generate_content(prompt)
        veredito = resposta.text.strip().upper()
        return "APP" if "APP" in veredito else "FERRAMENTA"
    except Exception as e:
        print(f"      [IA] Erro FATAL da API: {e}")
        # Retorna APP provisoriamente ou levanta o erro para você ver
        raise Exception("A API do Gemini falhou. Verifique o modelo ou sua conexão.")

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
    
    queries_por_framework = {
        "Terraform": 'topic:aws topic:terraform stars:10..500',
        "Serverless": 'topic:serverless-framework stars:10..500',
        "AWS CDK": 'topic:aws-cdk stars:10..500' 
    }
    
    PALAVRAS_PROIBIDAS = [
        # Filtros de Estudo/Teoria (que já tínhamos)
        "awesome", "tutorial", "interview", "exercise", "course", "study", "example", "learn", "demo", "bootcamp",
        
        # NOVOS: Filtros de Ferramentas e Ecossistema
        "module", "plugin", "library", "framework", "cli", "tool", "scanner", "security", "testing",
        "construct", "pattern", "boilerplate", "starter", "generator", "wrapper",
        "linter", "ruleset", "adapter", "compiler", "eslint"
    ]
    
    meta_por_framework = 5 # Meta (ajuste para 30 quando for rodar o dataset oficial)
    dataset_final = []

    for framework, query in queries_por_framework.items():
        print(f"\n{'='*50}\nMinerando e Analisando: {framework}\n{'='*50}")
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
                        
                        # --- 3. Salvando no Dataset ---
                        linha = {
                            "framework": framework,
                            "repositorio": nome,
                            "commits": total_commits,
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