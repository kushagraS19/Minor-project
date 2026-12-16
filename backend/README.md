# SiteSightAI Backend

Backend API for **SiteSightAI**, an AI-driven construction progress monitoring and delay detection platform.

## Prerequisites

- Python 3.10 or higher
- PostgreSQL (running locally or accessible over the network)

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

### 5. Configure PostgreSQL (`DATABASE_URL`)

1. Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

2. Update `DATABASE_URL` in `backend/.env` with your PostgreSQL credentials in the async `asyncpg` format:

```env
DATABASE_URL=postgresql+asyncpg://username:password@host:5432/database_name
```

3. Make sure your PostgreSQL server is running and the target database exists.

## Running the Server

Start the FastAPI development server from inside the `backend/` directory:

```bash
uvicorn app.main:app --reload
```

The server will start at `http://127.0.0.1:8000`.

## Verifying Database Connectivity

Run the database connectivity test from inside the `backend/` directory:

```bash
python -m tests.test_database
```

This runs a `SELECT 1` query against PostgreSQL using SQLAlchemy's async engine and `AsyncSession`.

## API Documentation & Health Check

- **Health Check:** `GET http://127.0.0.1:8000/health`
- **Swagger UI Documentation:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

## Seeding Development Sample Data

Populate the local development database idempotently with 2 demonstration accounts, 3 Madhya Pradesh projects (Indore, Bhopal, Ujjain), construction schedules, authentic sample photos/videos, progress snapshots, and rule-based delay assessments:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.db.seed_dev_data
```

Development seed credentials (development environment only, shared password `SiteSightDev#2026`):
- **Project Manager:** `rajesh.verma@sitesight.dev` (owns all 3 demo projects)
- **Site Engineer:** `amit.sharma@sitesight.dev` (assigned to all 3 demo projects)
