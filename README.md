# SecondRide

A pan-India marketplace for buying and selling used bikes and cars directly from verified sellers via private in-site chat.

## Stack

- **Frontend:** Plain HTML, CSS, vanilla JavaScript, Django templates
- **Backend:** Django 5.2 LTS + Django ORM
- **Database:** PostgreSQL (never SQLite)
- **Config:** Environment variables via `.env` and `django-environ`

---

## Phase 0: Project Setup

### Prerequisites

- Python 3.12+
- PostgreSQL 16+ (or Docker + Docker Compose)

### Setup

1. **Create and activate a virtual environment, then install dependencies:**

   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate

   python -m pip install -r requirements-dev.txt
   ```

2. **Create your `.env` file from `.env.example`:**

   ```bash
   cp .env.example .env
   ```

   Update `DJANGO_SECRET_KEY` and `DATABASE_URL` with your PostgreSQL credentials.

3. **Start PostgreSQL (and Redis) with Docker Compose, or use a local PostgreSQL instance:**

   ```bash
   docker compose up -d
   ```

4. **Run database migrations (creates tables and seeds all Indian states, union territories, and cities):**

   ```bash
   python manage.py migrate
   ```

5. **Run the development server:**

   ```bash
   python manage.py runserver
   ```

   Visit `http://127.0.0.1:8000/`.

### Commands

- **Run tests:**
  ```bash
  pytest
  ```
- **Re-seed / verify Indian states & cities:**
  ```bash
  python manage.py seed_locations
  ```
- **Lint & format check:**
  ```bash
  ruff check .
  ruff format --check .
  ```
- **Install pre-commit hooks:**
  ```bash
  pre-commit install
  ```
