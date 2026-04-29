import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from config import GITHUB_TOKEN
from graphql_client import buscar_arquivos_no_repositorio, baixar_conteudo_arquivo
from iac_parser import IaCExtractor, ServerlessParser, TerraformParser, CdkParser

def agregar_recursos(global_dict: dict, novo_dict: dict):
    """Soma os recursos ou guarda as variáveis extraídas de um novo ficheiro."""
    for categoria in ["always_on", "serverless", "storage", "variables"]:
        if categoria not in global_dict:
            global_dict[categoria] = {}
            
        for recurso, quantidade_ou_valor in novo_dict.get(categoria, {}).items():
            if categoria == "variables":
                global_dict[categoria][recurso] = quantidade_ou_valor
            else:
                global_dict[categoria][recurso] = global_dict[categoria].get(recurso, 0) + quantidade_ou_valor

def resolver_variaveis_ast(recursos_totais: dict) -> dict:
    """Varre os recursos e substitui as expressões ${var.nome} pelo valor real."""
    variaveis = recursos_totais.pop("variables", {}) 
    
    for categoria in ["always_on", "serverless", "storage"]:
        novos_recursos = {}
        for chave, quantidade in recursos_totais[categoria].items():
            nova_chave = chave
            
            matches = re.findall(r'\$\{?var\.([a-zA-Z0-9_-]+)\}?', chave)
            for var_nome in matches:
                if var_nome in variaveis:
                    valor_real = str(variaveis[var_nome])
                    nova_chave = nova_chave.replace(f"${{var.{var_nome}}}", valor_real)
                    nova_chave = nova_chave.replace(f"var.{var_nome}", valor_real)
            
            # BASELINE CIENTÍFICO: Substitui variáveis sem default por t3.micro
            nova_chave = re.sub(r'\$\{?var\.[a-zA-Z0-9_-]+\}?', 't3.micro', nova_chave)
            
            novos_recursos[nova_chave] = novos_recursos.get(nova_chave, 0) + quantidade
            
        recursos_totais[categoria] = novos_recursos
        
    return recursos_totais

def processar_arquivo(caminho, repositorio, branch_padrao, extrator):
    conteudo = baixar_conteudo_arquivo(GITHUB_TOKEN, repositorio, branch_padrao, caminho)
    if conteudo:
        try:
            return extrator.extrair_recursos(conteudo)
        except Exception:
            pass
    return None

def analisar_repositorio(repositorio: str, framework: str, branch_padrao: str = "main"):
    print(f"[{repositorio}] Verificando a árvore de arquivos na branch '{branch_padrao}'...")
    
    # Decide qual estratégia de parser e quais arquivos buscar baseado no framework
    if framework == "Terraform":
        extensoes = ('.tf',)
        extrator = IaCExtractor(TerraformParser())
    elif framework == "Serverless":
        extensoes = ('serverless.yml', 'serverless.yaml')
        extrator = IaCExtractor(ServerlessParser())
    elif framework == "AWS CDK":
        # CDK usa código imperativo, focaremos nas linguagens principais
        extensoes = ('.ts', '.py')
        extrator = IaCExtractor(CdkParser())
    elif framework == "CloudFormation":
        # YAML ou JSON contendo recursos AWS::
        extensoes = ('.yml', '.yaml', '.json')
        extrator = IaCExtractor(ServerlessParser())  # reusa o parser Serverless para recursos CF
    else:
        return {}

    arquivos_alvo = buscar_arquivos_no_repositorio(GITHUB_TOKEN, repositorio, branch_padrao, extensoes)
    
    if not arquivos_alvo:
        if branch_padrao == "main":
            return analisar_repositorio(repositorio, framework, "master")
        return {}

    LIMITE_ARQUIVOS = 300
    if len(arquivos_alvo) > LIMITE_ARQUIVOS:
        print(f"[{repositorio}] [!] Repositório GIGANTE detectado (>300 arqs). Ignorando.\n")
        return {}
    
    recursos_totais = {"always_on": {}, "serverless": {}, "storage": {}, "variables": {}}
    arquivos_com_sucesso = 0

    with ThreadPoolExecutor(max_workers=10) as executor:
        futuros = {executor.submit(processar_arquivo, caminho, repositorio, branch_padrao, extrator): caminho for caminho in arquivos_alvo}
        for futuro in as_completed(futuros):
            resultado = futuro.result()
            if resultado:
                agregar_recursos(recursos_totais, resultado)
                arquivos_com_sucesso += 1
                
    if framework == "Terraform":
        recursos_resolvidos = resolver_variaveis_ast(recursos_totais)
    else:
        recursos_totais.pop("variables", None)
        recursos_resolvidos = recursos_totais
    
    print(f"[{repositorio}] Concluído: {arquivos_com_sucesso} arquivos {framework} lidos.\n")
    return recursos_resolvidos

if __name__ == "__main__":
    REPO_TESTE = "chadgeary/cloudblock" 
    analisar_repositorio(REPO_TESTE)