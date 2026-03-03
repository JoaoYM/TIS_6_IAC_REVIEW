# TIS_6_IAC_REVIEW

Este pequeno projeto pesquisa repositórios GitHub e usa um LLM para julgar se eles são aplicações ou ferramentas.

## Configuração

As chaves e parâmetros são definidos em um arquivo `.env` na raiz. Exemplo:

```
GITHUB_TOKEN=ghp_...
GEMINI_API_KEY=AIza...
# escolhe qual provedor usar: gemini ou copilot
LLM_PROVIDER=copilot
# quando usar copilot CLI (opcional):
COPILOT_MODEL=gpt-5.1            # qualquer modelo suportado pelo CLI
```

`LLM_PROVIDER` controla qual serviço de IA é usado. O valor padrão é `copilot`.

### Copilot CLI

Se optar por `copilot` precisa ter o [GitHub Copilot CLI](https://github.com/github/cli/tree/main/docs/copilot) instalado
(e geralmente disponível como `copilot` no PATH). Faça login com `copilot login` pelo menos uma
vez e então você pode gerar respostas com o provedor gratuito. Por exemplo:

```sh
copilot -p "Write a hello world in Python" --model gpt-5.1
```

Nos scripts Python, a biblioteca executa o mesmo comando em background.

## Uso

```sh
python main.py
```

Para listar modelos disponíveis utilize:

```sh
python testar_modelos.py
```

O restante do código não depende diretamente de qual LLM está configurado.

## Dependências

- Python 3.12+
- `requests`, `pandas`, `python-dotenv`, `google-generativeai` (quando Gemini)
- `copilot` CLI (quando usar provedor Copilot)

Veja `requirements.txt` para detalhes.
