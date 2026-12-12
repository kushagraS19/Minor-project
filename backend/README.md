# SiteSightAI Backend

Backend API for **SiteSightAI**, an AI-driven construction progress monitoring and delay detection platform.

## Prerequisites

- Python 3.10 or higher

## Setup Instructions

### 1. Navigate to the backend directory

```bash
cd backend
```

### 2. Create a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
```

**macOS / Linux:**

```bash
python3 -m venv .venv
```

### 3. Activate the virtual environment

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
source .venv/bin/activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure environment variables (optional)

Copy `.env.example` to `.env` if you want to customize local settings:

```powershell
Copy-Item .env.example .env
```

*(Default values are already provided in `app/core/config.py`, so the app runs even without a `.env` file.)*

## Running the Server

Start the FastAPI development server from inside the `backend/` directory:

```bash
uvicorn app.main:app --reload
```

The server will start at `http://127.0.0.1:8000`.

## API Documentation & Health Check

- **Health Check:** `GET http://127.0.0.1:8000/health`
- **Swagger UI Documentation:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
