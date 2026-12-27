"""Run the app with a hidden key prompt and no on-disk credentials."""
import getpass
import os
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    env = os.environ.copy()
    if not env.get("GROQ_API_KEY", "").strip():
        env["GROQ_API_KEY"] = getpass.getpass("Groq API key (hidden): ").strip()
    if not env["GROQ_API_KEY"]:
        raise SystemExit("No key entered. Visit https://console.groq.com/keys to create one.")
    raise SystemExit(subprocess.call([sys.executable, "-m", "streamlit", "run", "app.py"],
                                     cwd=Path(__file__).resolve().parent, env=env))
