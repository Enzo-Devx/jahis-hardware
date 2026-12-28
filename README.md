# JaHIS: Jabonillo Hardware Information System

A local inventory, sales, delivery, payment, restocking, and exchange management system built for **Jabonillo General Merchandise & Construction Supply** (Mayor Mariano Velez St., Barangay Balulang, Cagayan de Oro City).

[JaHIS Project Documentation (Google Docs)](https://docs.google.com/document/d/1gMz3ig1XOI3kM12JatWPmwyKaEzA73CcQJaY3i58WmU/edit?usp=sharing)

## Group Members and Roles

| Member | GitHub Username | Role |
| :--- | :--- | :--- |
| Milan Mojello | `@Enzo-Devx` | Backend Lead & README Maintainer |
| Dairjeen Abasolo | `@DJJ29` | Paper Lead |
| Joniel Amoguis | `@jonielAmoguis` | Database Lead|
| Karioca Leigh Ceniza | `@khailleigh` | Design Documenter|
| Jasper Emano | `@Xibalbasuar` | Frontend Lead|

## Tech Stack and Why

- **Language & Framework:** Python 3.12 and Flask
- **Database:** SQLite (via Python's built-in `sqlite3` module)
- **Why this stack:** Free, open-source, lightweight on memory, and requires no background database server so every group member can clone and run the system offline on a single store counter computer. MySQL and PostgreSQL were considered but require additional server setup and RAM.

## Project Files

- `app.py` — Flask application routes, role-based access control, parameterized queries, and business-rule checks
- `schema.sql` — 12-table physical schema (integer centavos for money), 7 indexes, 3 views (`v_unpaid_balances`, `v_low_stock_products`, `v_daily_sales`), and 6 triggers
- `seed.sql` — Synthetic sample data only (no real customers, prices, or live store records)
- `templates/` — HTML templates for dashboard, products, sales, balances, deliveries, restocking, exchanges, and connection test
- `requirements.txt` — Pinned Python dependencies
- `.env.example` — Sample environment configuration (copy to `.env` locally; real `.env` is gitignored)

## How to Run

### 1. Clone the repository

```bash
git clone [https://github.com/Enzo-Devx/jabonillo-hardware-db.git](https://github.com/Enzo-Devx/jabonillo-hardware-db.git)
cd jabonillo-hardware-db
```

### 2. Set up the environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 3. Configure `.env`
Open `.env` and set a value for `SECRET_KEY` (and optionally change `JAHIS_DEMO_PASSWORD`; if left unset, the default demo password is `jahis123`).

### 4. Start the application

```bash
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

### Demo Login Accounts
| Role | Username | Default Password |
| :--- | :--- | :--- |
| Owner | `owner` | `jahis123` |
| Admin | `admin` | `jahis123` |
| Cashier | `cashier` | `jahis123` |
| Driver | `driver` | `jahis123` |
