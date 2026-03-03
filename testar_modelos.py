import google.generativeai as genai
from config import GEMINI_API_KEY

genai.configure(api_key=GEMINI_API_KEY)

print("Modelos disponíveis para a sua API Key:")
for m in genai.list_models():
    if 'generateContent' in m.supported_generation_methods:
        print(f" -> {m.name.replace('models/', '')}")