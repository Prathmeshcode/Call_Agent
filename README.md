# AI Call Agent Live Service

A production-hardened Voice Call Agent built using FastAPI, supporting both Google Gemini Live (bidirectional audio WebSockets) and Groq LLMs (with Web Speech STT/TTS).

---

## Getting Started

### 1. Requirements
Ensure you have **Python 3.10+** installed on your system.

### 2. Configuration
1. Copy the template configuration file:
   ```bash
   copy .env.example .env
   ```
2. Open the `.env` file and set your keys:
   - Configure `GOOGLE_API_KEY` for Gemini Live.
   - Configure `GROQ_API_KEY` for Groq LLMs.
   - Configure `API_BASE_URL` to point to your local .NET API (default is `http://localhost:5121`).

### 3. Run the Service
On Windows, you can double-click or run the startup batch script in the command prompt to automatically create the virtual environment, install dependencies, and launch the service:
```cmd
start.bat
```

Alternatively, to set up manually:
```bash
# Create virtual environment
python -m venv .venv

# Activate virtual environment (Windows)
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run main server
python main_live.py
```

### 4. Open the Voice Simulator
Once running, open your web browser and navigate to:
```
http://localhost:5050/demo
```
Click **Start Simulator Call** to begin testing the conversational flows and database tools in real-time.
