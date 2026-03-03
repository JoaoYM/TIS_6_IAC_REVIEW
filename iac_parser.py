import hcl2
import yaml
import re
from abc import ABC, abstractmethod
from typing import Dict, Any

# Ignora as tags "estranhas" do CloudFormation no YAML
yaml.SafeLoader.add_multi_constructor('!', lambda loader, suffix, node: None)

class IaCParserStrategy(ABC):
    @abstractmethod
    def parse(self, conteudo_arquivo: str) -> Dict[str, Any]:
        pass

class TerraformParser(IaCParserStrategy):
    def parse(self, conteudo_arquivo: str) -> Dict[str, Any]:
        resultado_padronizado = {"always_on": {}, "serverless": {}, "storage": {}, "variables": {}}
        
        def extrair_valor(config_dict, chaves_busca, valor_padrao):
            for chave in chaves_busca:
                if chave in config_dict:
                    val = config_dict[chave]
                    return val[0] if isinstance(val, list) else val
            return valor_padrao

        try:
            dict_hcl = hcl2.loads(conteudo_arquivo)
            
            variaveis = dict_hcl.get('variable', [])
            for bloco_var in variaveis:
                for nome_var, config_var in bloco_var.items():
                    if 'default' in config_var:
                        val = config_var['default']
                        resultado_padronizado["variables"][nome_var] = val[0] if isinstance(val, list) else val
            
            recursos = dict_hcl.get('resource', [])
            for bloco in recursos:
                for tipo_recurso, instancias in bloco.items():
                    for nome_instancia, config in instancias.items():
                        quantidade_raw = extrair_valor(config, ['count'], 1)
                        try:
                            quantidade = int(quantidade_raw)
                        except (ValueError, TypeError):
                            quantidade = 1 
                        
                        if tipo_recurso in ['aws_instance', 'aws_db_instance', 'aws_eks_cluster']:
                            tipo = extrair_valor(config, ['instance_type', 'instance_class'], 'unknown')
                            chave = f"{tipo_recurso} ({tipo})"
                            resultado_padronizado["always_on"][chave] = resultado_padronizado["always_on"].get(chave, 0) + quantidade
                            
                        elif tipo_recurso in ['aws_lambda_function', 'aws_dynamodb_table', 'aws_api_gateway_rest_api']:
                            memoria = extrair_valor(config, ['memory_size'], 'auto') if tipo_recurso == 'aws_lambda_function' else 'auto'
                            chave = f"{tipo_recurso} ({memoria}MB)" if memoria != 'auto' else tipo_recurso
                            resultado_padronizado["serverless"][chave] = resultado_padronizado["serverless"].get(chave, 0) + quantidade
                            
                        elif tipo_recurso in ['aws_s3_bucket', 'aws_ebs_volume']:
                            resultado_padronizado["storage"][tipo_recurso] = resultado_padronizado["storage"].get(tipo_recurso, 0) + quantidade
                            
        except Exception:
            pass
            
        return resultado_padronizado

class ServerlessParser(IaCParserStrategy):
    def parse(self, conteudo_arquivo: str) -> Dict[str, Any]:
        resultado_padronizado = {"always_on": {}, "serverless": {}, "storage": {}}
        
        try:
            sls_dict = yaml.safe_load(conteudo_arquivo)
            if not isinstance(sls_dict, dict):
                return resultado_padronizado

            functions = sls_dict.get('functions', {})
            provider = sls_dict.get('provider', {})
            default_memory = provider.get('memorySize', 1024) if isinstance(provider, dict) else 1024

            if isinstance(functions, dict):
                for func_name, func_config in functions.items():
                    if not isinstance(func_config, dict): continue
                    memory = func_config.get('memorySize', default_memory)
                    chave = f"aws_lambda_function ({memory}MB)"
                    resultado_padronizado["serverless"][chave] = resultado_padronizado["serverless"].get(chave, 0) + 1

            # Serverless frameworks often wrap CloudFormation fragments under a "resources" key.
            # But plain CloudFormation templates have a top-level "Resources" block as well.
            recursos_cf = {}
            resources_block = sls_dict.get('resources', {})
            if isinstance(resources_block, dict):
                recursos_cf = resources_block.get('Resources', {})
            # se não houver nada, tente pegar diretamente do nível raiz (CloudFormation puro)
            if not recursos_cf and isinstance(sls_dict.get('Resources', None), dict):
                recursos_cf = sls_dict.get('Resources', {})

            if isinstance(recursos_cf, dict):
                for res_name, res_config in recursos_cf.items():
                    if not isinstance(res_config, dict): continue
                    res_type = res_config.get('Type', '')
                    
                    if res_type == 'AWS::S3::Bucket':
                        resultado_padronizado["storage"]["aws_s3_bucket"] = resultado_padronizado["storage"].get("aws_s3_bucket", 0) + 1
                    elif res_type == 'AWS::DynamoDB::Table':
                        resultado_padronizado["serverless"]["aws_dynamodb_table"] = resultado_padronizado["serverless"].get("aws_dynamodb_table", 0) + 1
                    elif res_type in ['AWS::EC2::Instance', 'AWS::RDS::DBInstance']:
                        props = res_config.get('Properties', {})
                        inst_type = props.get('InstanceType', props.get('DBInstanceClass', 'unknown'))
                        chave = f"{res_type} ({inst_type})"
                        resultado_padronizado["always_on"][chave] = resultado_padronizado["always_on"].get(chave, 0) + 1
        except Exception:
            pass
            
        return resultado_padronizado

class CdkParser(IaCParserStrategy):
    """Parser heurístico baseado em expressões regulares para código imperativo (CDK)."""
    
    def parse(self, conteudo_arquivo: str) -> Dict[str, Any]:
        resultado_padronizado = {
            "always_on": {},
            "serverless": {},
            "storage": {}
        }
        
        try:
            # Padrões comuns de instanciação de classes no CDK (TypeScript e Python)
            # Ex: new ec2.Instance(...) ou ec2.Instance(...)
            
            # --- Always-On ---
            qtd_ec2 = len(re.findall(r'ec2\.Instance\b', conteudo_arquivo, re.IGNORECASE))
            qtd_rds = len(re.findall(r'rds\.DatabaseInstance\b', conteudo_arquivo, re.IGNORECASE))
            
            if qtd_ec2 > 0:
                # Como não conseguimos ler o tipo da instância dinamicamente facilmente no código, usamos a baseline
                resultado_padronizado["always_on"]["aws_instance (t3.micro)"] = qtd_ec2
            if qtd_rds > 0:
                resultado_padronizado["always_on"]["aws_db_instance (db.t3.micro)"] = qtd_rds
                
            # --- Serverless ---
            qtd_lambda = len(re.findall(r'lambda\.Function\b', conteudo_arquivo, re.IGNORECASE))
            qtd_dynamo = len(re.findall(r'dynamodb\.Table\b', conteudo_arquivo, re.IGNORECASE))
            
            if qtd_lambda > 0:
                resultado_padronizado["serverless"]["aws_lambda_function (1024MB)"] = qtd_lambda
            if qtd_dynamo > 0:
                resultado_padronizado["serverless"]["aws_dynamodb_table"] = qtd_dynamo

            # --- Storage ---
            qtd_s3 = len(re.findall(r's3\.Bucket\b', conteudo_arquivo, re.IGNORECASE))
            
            if qtd_s3 > 0:
                resultado_padronizado["storage"]["aws_s3_bucket"] = qtd_s3

        except Exception:
            pass
            
        return resultado_padronizado

class IaCExtractor:
    def __init__(self, strategy: IaCParserStrategy):
        self._strategy = strategy

    def set_strategy(self, strategy: IaCParserStrategy):
        self._strategy = strategy

    def extrair_recursos(self, conteudo_arquivo: str) -> Dict[str, Any]:
        return self._strategy.parse(conteudo_arquivo)