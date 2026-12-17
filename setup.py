from pathlib import Path
from setuptools import setup, find_packages

ROOT = Path(__file__).parent
SKILLS_ROOT = ROOT / "skills"
skill_data_files = {}
if SKILLS_ROOT.is_dir():
    for item in SKILLS_ROOT.rglob("*"):
        if item.is_file() and item.suffix.lower() in {".md", ".py", ".json"}:
            relative_dir = item.parent.relative_to(SKILLS_ROOT)
            destination = Path("share") / "connectai" / "skills" / relative_dir
            skill_data_files.setdefault(str(destination), []).append(item.relative_to(ROOT).as_posix())

setup(
    name="connectai",
    version="1.0.0",
    packages=find_packages(),
    py_modules=["ai_assistant"],
    include_package_data=True,
    data_files=sorted(skill_data_files.items()),
    install_requires=[
        "anthropic>=0.40.0",
        "openai>=1.30.0",
        "groq>=0.11.0",
        "huggingface_hub>=0.30.0",
        "rich>=13.7.0",
        "prompt_toolkit>=3.0.43",
        "InquirerPy>=0.3.4",
        "httpx>=0.27.0",
        "playwright>=1.44.0",
        "aiohttp>=3.9.0",
        "GitPython>=3.1.43",
        "mss>=10.0.0",
        "Pillow>=10.4.0",
        "psutil>=6.0.0",
        "pyautogui>=0.9.54",
        "keyboard>=0.13.5",
        "pyttsx3>=2.90",
        "SpeechRecognition>=3.10.4",
        "wikipedia>=1.4.0",
        "requests>=2.32.3",
        "pyjokes>=0.8.3",
        "yt-dlp>=2025.4.30",
        "opencv-contrib-python>=4.10.0.84",
        "numpy>=2.1.1",
        "boto3>=1.34.0",
        "PyJWT[crypto]>=2.10.1",
        "PyYAML>=6.0.2",
        "python-dotenv>=1.0.0",
        "keyring>=25.0.0",
        "mcp>=1.9.0,<2",
        "jsonschema>=4.21.0",
        "fastapi>=0.115.0",
        "uvicorn>=0.30.0",
    ],
    entry_points={
        "console_scripts": [
            "connect=imos.cli:main",
            "connectai=imos.cli:main",
            "imos=imos.cli:main",
        ],
    },
)
