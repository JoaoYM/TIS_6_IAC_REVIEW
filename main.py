import sys
import time
import threading
import requests
import base64
import os
import sqlite3
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

# colored output (ANSI escapes) for logging
try:
    from colorama import Fore, Style, init as _colorama_init
    _colorama_init()
except ImportError:
    # colorama is optional; if missing we'll still use ANSI codes directly
    class Fore:
        RED = '\u001b[31m'; GREEN = '\u001b[32m'; YELLOW = '\u001b[33m'; CYAN = '\u001b[36m'
    class Style:
        RESET_ALL = '\u001b[0m'

# setup basic logger with color support
class ColorFormatter(logging.Formatter):
    COLORS = {
        'DEBUG': Fore.CYAN,
        'INFO': Fore.GREEN,
        'WARNING': Fore.YELLOW,
        'ERROR': Fore.RED,
        'CRITICAL': Fore.RED,
    }
    def format(self, record):
        msg = super().format(record)
        color = self.COLORS.get(record.levelname, '')
        return f"{color}{msg}{Style.RESET_ALL}"

logger = logging.getLogger("greencloud")
handler = logging.StreamHandler()
handler.setFormatter(ColorFormatter(fmt="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
logger.handlers = [handler]
logger.setLevel(logging.INFO)

# persistence for processed repositories
_db_conn: sqlite3.Connection | None = None
_db_lock = threading.Lock()

def init_db():
    global _db_conn
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect("data/processed_repos.db", check_same_thread=False)
    # table used for quick deduplication; repo_info will hold full metadata
    conn.execute("CREATE TABLE IF NOT EXISTS processed (repo TEXT PRIMARY KEY)")
    # table to store all gathered info about a repository
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS repo_info (
            repo TEXT PRIMARY KEY,
            description TEXT,
            readme TEXT,
            ai_verdict TEXT,
            stars INTEGER,
            forks INTEGER,
            commits INTEGER,
            created_at TEXT,
            updated_at TEXT,
            pushed_at TEXT,
            collaborators INTEGER,
            total_always_on INTEGER,
            total_serverless INTEGER,
            total_storage INTEGER,
            qtd_ec2 INTEGER,
            qtd_lambda INTEGER,
            qtd_s3 INTEGER
        )
        """
    )
    conn.commit()
    _db_conn = conn
    return conn

def has_been_processed(repo: str) -> bool:
    with _db_lock:
        cur = _db_conn.cursor()
        cur.execute("SELECT 1 FROM processed WHERE repo=?", (repo,))
        return cur.fetchone() is not None

def save_repo_info(info: dict):
    """Insert or replace full repository information into the database."""
    with _db_lock:
        cols = [
            "repo","description","readme","ai_verdict","stars","forks",
            "commits","created_at","updated_at","pushed_at","collaborators",
            "total_always_on","total_serverless","total_storage",
            "qtd_ec2","qtd_lambda","qtd_s3",
        ]
        placeholders = ",".join("?" for _ in cols)
        values = [info.get(col) for col in cols]
        _db_conn.execute(
            f"INSERT OR REPLACE INTO repo_info ({','.join(cols)}) VALUES ({placeholders})",
            values
        )
        _db_conn.commit()

def mark_as_processed(repo: str):
    with _db_lock:
        try:
            _db_conn.execute("INSERT INTO processed(repo) VALUES(?)", (repo,))
            _db_conn.commit()
        except sqlite3.IntegrityError:
            pass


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

# shared HTTP session for README downloads (connection pooling / keep-alive)
_http_session = requests.Session()

def baixar_readme(repositorio: str) -> str:
    """Baixa o conteúdo do README.md do repositório via API do GitHub."""
    url = f"https://api.github.com/repos/{repositorio}/readme"
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}"}
    response = _http_session.get(url, headers=headers)
    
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
    # prepare persistence and show startup banner
    init_db()
    logger.info("Iniciando a Pipeline Green Cloud Miner com IA Juíza (LLM-as-a-Judge)...\n")
    
    # múltiplas estratégias de busca para cobrir diferentes tipos de IaC
    search_specs = [
        {"framework": "Terraform", "query": 'topic:aws topic:terraform stars:>=500'},
        {"framework": "Terraform", "query": 'filename:*.tf language:Terraform stars:>=500'},
        {"framework": "Serverless", "query": 'topic:serverless-framework stars:>=500'},
        {"framework": "Serverless", "query": 'filename:serverless.yml OR filename:serverless.yaml stars:>=500'},
        {"framework": "AWS CDK", "query": 'topic:aws-cdk stars:>=500'},
        {"framework": "Pulumi", "query": 'topic:pulumi stars:>=500'},
        {"framework": "CloudFormation", "query": 'filename:*.yml path:cloudformation stars:>=500'},
    ]
    
    PALAVRAS_PROIBIDAS = [
        "awesome", "tutorial", "interview", "exercise", "course", "study", "example", "learn", "demo", "bootcamp",
        "module", "plugin", "library", "framework", "cli", "tool", "scanner", "security", "testing",
        "construct", "pattern", "boilerplate", "starter", "generator", "wrapper",
    ]
    
    meta_por_framework = 30  # Meta (ajuste para 30 quando for rodar o dataset oficial)
    dataset_final = []

    # --- deduplication across all concurrent specs ---
    seen_repos: set = set()
    seen_lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # mine_spec: processes one search spec end-to-end and returns a list  #
    # of validated row dicts.  Designed to be called from a thread pool.  #
    # ------------------------------------------------------------------ #
    def mine_spec(spec: dict) -> list:
        framework = spec["framework"]
        query     = spec["query"]

        logger.info(f"\n{'='*50}\nMinerando e Analisando: {framework} (query='{query}')\n{'='*50}")

        cursor          = None
        count_framework = 0
        results         = []

        try:
            while count_framework < meta_por_framework:
                dados       = fetch_repositories(GITHUB_TOKEN, query, limit=10, cursor=cursor)
                search_data = dados['data']['search']

                for repo in search_data['nodes']:
                    if not repo or not repo.get('defaultBranchRef'):
                        continue

                    nome         = repo['nameWithOwner']
                    descricao    = repo.get('description') or ""
                    total_commits = repo['defaultBranchRef']['target']['history']['totalCount']

                    texto_analise = (nome + " " + descricao).lower()
                    if any(p in texto_analise for p in PALAVRAS_PROIBIDAS):
                        continue
                    if total_commits <= 100:
                        continue

                    # --- dedup: skip repos already claimed by another spec ---
                    with seen_lock:
                        if nome in seen_repos:
                            continue
                        seen_repos.add(nome)

                    # --- persistent skip ---
                    if has_been_processed(nome):
                        logger.debug(f"Saltando {nome}: já processado anteriormente")
                        continue
                    # mark early so we don't revisit on crash/restart
                    mark_as_processed(nome)

                    logger.info(f"\n[+] Extraindo: {nome}")

                    # --- 1. Análise de infra + download do README em paralelo ---
                    with ThreadPoolExecutor(max_workers=2) as ex:
                        future_recursos = ex.submit(analisar_repositorio, nome, framework)
                        future_readme   = ex.submit(baixar_readme, nome)
                        recursos_brutos = future_recursos.result()
                        readme_txt      = future_readme.result()

                    if not recursos_brutos:
                        logger.warning(f"    [-] Falhou ou vazio. Descartando...")
                        continue

                    recursos_achatados = achatar_recursos(recursos_brutos)
                    if sum(recursos_achatados.values()) == 0:
                        logger.warning(f"    [-] Não declarou infra AWS real. Descartando...")
                        continue

                    # --- 2. LLM-as-a-Judge ---
                    logger.debug(f"    [IA] Lendo README de {nome} para classificar o projeto...")
                    veredito_ia = ia_juiza_classificar_repo(nome, descricao, readme_txt)

                    time.sleep(4)

                    if veredito_ia == "FERRAMENTA":
                        logger.info(f"    [X] A IA julgou este repositório como FERRAMENTA/MÓDULO. Descartado!")
                        continue

                    logger.info(f"    [V] A IA validou este repositório como APP! Salvando no Dataset.")

                    estrela   = repo.get('stargazerCount', 0)
                    forks     = repo.get('forkCount', 0)
                    criado    = repo.get('createdAt')
                    atualizado = repo.get('updatedAt')
                    pushAt    = repo.get('pushedAt')
                    coll_info = repo.get('collaborators') or {}
                    cols      = coll_info.get('totalCount', None)

                    linha = {
                        "framework":    framework,
                        "repositorio":  nome,
                        "commits":      total_commits,
                        "stars":        estrela,
                        "forks":        forks,
                        "created_at":   criado,
                        "updated_at":   atualizado,
                        "pushed_at":    pushAt,
                        "collaborators": cols,
                        **recursos_achatados,
                    }

                    # persist all details including description, readme and verdict
                    repo_info = {
                        "repo": nome,
                        "description": descricao,
                        "readme": readme_txt,
                        "ai_verdict": veredito_ia,
                        "stars": estrela,
                        "forks": forks,
                        "commits": total_commits,
                        "created_at": criado,
                        "updated_at": atualizado,
                        "pushed_at": pushAt,
                        "collaborators": cols,
                        **recursos_achatados,
                    }
                    save_repo_info(repo_info)

                    results.append(linha)
                    count_framework += 1
                    logger.info(f"[*] Progresso ({framework}): {count_framework}/{meta_por_framework} repositórios válidos.")

                    if count_framework >= meta_por_framework:
                        break

                if search_data['pageInfo']['hasNextPage'] and count_framework < meta_por_framework:
                    cursor = search_data['pageInfo']['endCursor']
                    time.sleep(1)
                else:
                    break

        except Exception as e:
            logger.error(f"[!] Falha na mineração de '{framework}': {e}")

        return results

    # --- Processa todos os specs em paralelo (máx 3 simultâneos para respeitar rate limits) ---
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(mine_spec, spec): spec for spec in search_specs}
        for future in as_completed(futures):
            spec = futures[future]
            try:
                dataset_final.extend(future.result())
            except Exception as e:
                logger.error(f"[!] Erro na spec '{spec['framework']}': {e}")

    logger.info("\n" + "=" * 50 + "\nGerando Dataset (CSV)...")
    if dataset_final:
        df = pd.DataFrame(dataset_final)
        df.to_csv("data/dataset_green_cloud_ia.csv", index=False)
        logger.info("[V] Sucesso! Dataset puro e filtrado por IA salvo em: data/dataset_green_cloud_ia.csv")
        logger.debug(df.head(10))

if __name__ == "__main__":
    main()