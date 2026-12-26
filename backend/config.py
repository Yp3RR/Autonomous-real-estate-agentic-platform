from dotenv import load_dotenv
import os

load_dotenv()

# GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MODEL_NAME = os.getenv("MODEL_NAME", "openai/gpt-oss-120b")
#
# if not GEMINI_API_KEY:
#     raise ValueError("GEMINI_API_KEY is not set. Check your .env file.")

if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is not set. Check your .env file.")