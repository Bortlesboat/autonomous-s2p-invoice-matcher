import os

from dotenv import load_dotenv
from pydantic_ai.models.gemini import GeminiModel

load_dotenv()

API_KEY = os.environ.get("GEMINI_API_KEY")
if not API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY is not set. Create a .env file in the project root.\n"
        "  Windows:  Set-Content -Path .env -Value 'GEMINI_API_KEY=your-key' -Encoding utf8\n"
        "  Unix:     echo 'GEMINI_API_KEY=your-key' > .env\n"
        "PowerShell's > redirect writes UTF-16, which python-dotenv cannot read."
    )

# Instantiated directly rather than by name string, which bypasses PydanticAI's
# known-model validation and lets us pin a newer Gemini release than the pinned
# pydantic-ai-slim version has in its list.
gemini_model = GeminiModel("gemini-2.5-flash", api_key=API_KEY)
