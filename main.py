import time
from config import GITHUB_TOKEN
from graphql_client import fetch_repositories

def main():
    print("Iniciando a Pipeline do Green Cloud Miner (Multi-Framework com Filtro Local)...\n")
    
    # As queries voltam a ser simples, limpas e garantidas de funcionar na API
    queries_por_framework = {
        "Terraform": "topic:aws topic:terraform stars:>50",
        "AWS CDK": "topic:aws topic:aws-cdk stars:>50",
        "Serverless": "topic:aws topic:serverless stars:>50"
    }
    
    # Nossa lista de bloqueio no lado da aplicação
    PALAVRAS_PROIBIDAS = [
        "awesome", "tutorial", "interview", "exercise", 
        "course", "study", "example", "learn", "demo", "bootcamp"
    ]
    
    meta_por_framework = 15
    repositorios_validos = []

    for framework, query in queries_por_framework.items():
        print(f"\n{'='*50}")
        print(f"Buscando infraestruturas reais em: {framework}")
        print(f"{'='*50}")
        
        cursor = None
        count_framework = 0
        
        try:
            while count_framework < meta_por_framework:
                dados = fetch_repositories(GITHUB_TOKEN, query, limit=20, cursor=cursor)
                search_data = dados['data']['search']
                
                for repo in search_data['nodes']:
                    if not repo or not repo.get('defaultBranchRef'):
                        continue
                        
                    nome = repo['nameWithOwner']
                    descricao = repo.get('description') or ""
                    estrelas = repo['stargazerCount']
                    total_commits = repo['defaultBranchRef']['target']['history']['totalCount']
                    
                    # -------------------------------------------------------------
                    # O FILTRO LOCAL: Verifica se é um repositório de estudos/teoria
                    # -------------------------------------------------------------
                    texto_analise = (nome + " " + descricao).lower()
                    eh_repositorio_teorico = any(palavra in texto_analise for palavra in PALAVRAS_PROIBIDAS)
                    
                    if eh_repositorio_teorico:
                        # Ignora e vai para o próximo
                        continue
                        
                    # Filtro de histórico
                    if total_commits > 100:
                        print(f"[+] {framework} | {nome} | Commits: {total_commits}")
                        repositorios_validos.append({
                            "framework": framework,
                            "nome": nome,
                            "url": repo['url'],
                            "commits": total_commits
                        })
                        count_framework += 1
                        
                        if count_framework >= meta_por_framework:
                            break

                if search_data['pageInfo']['hasNextPage'] and count_framework < meta_por_framework:
                    cursor = search_data['pageInfo']['endCursor']
                    time.sleep(1)
                else:
                    break
                    
        except Exception as e:
            print(f"[!] Falha ao buscar {framework}: {e}")

    print("\n" + "-" * 50)
    print(f"Extração Concluída! Total de repositórios válidos: {len(repositorios_validos)}")

if __name__ == "__main__":
    main()