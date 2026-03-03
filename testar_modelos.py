from config import LLM_PROVIDER
from llm_client import configure

configure()

print(f"Provedor LLM selecionado: {LLM_PROVIDER}\n")

if LLM_PROVIDER == "gemini":
    # importar somente quando necessário
    import google.generativeai as genai
    from config import GEMINI_API_KEY

    genai.configure(api_key=GEMINI_API_KEY)
    print("Modelos disponíveis para a sua API Key do Gemini:")
    for m in genai.list_models():
        if 'generateContent' in m.supported_generation_methods:
            print(f" -> {m.name.replace('models/', '')}")

elif LLM_PROVIDER == "copilot":
    # não há comando direto para listar todos os modelos suportados,
    # mas podemos extrair a lista das opções de --model na ajuda.
    print("Modelos disponíveis no Copilot CLI (veja a opção --model):")
    try:
        import subprocess
        helptext = subprocess.run(["copilot", "--help"], capture_output=True, text=True).stdout
        # tentativa simples de imprimir a linha que menciona choices
        for line in helptext.splitlines():
            if "--model" in line:
                print(line.strip())
    except Exception as e:
        print(f"Erro ao executar Copilot CLI: {e}")

else:
    print("Provedor desconhecido")