# ShareHub

Reliable neighbourhood lending built with **Django + SQLite + Django Templates + Tailwind CSS (CDN)**.

## Core Reliability Features
1. **Clear request / approve / return flow**: Borrowers request specific dates; owners approve, decline, or mark items returned from a two-tab Dashboard.
2. **Visible availability status**: Items display `Available` / `Lent out` badges, and overlapping approved requests are blocked automatically.
3. **Return deadlines & trust**: Overdue borrows are flagged on the Dashboard, owner contact details are revealed only after approval, and profiles track a borrower's **Returned on time** count.

## Quick Start

```powershell
# 1. Activate virtual environment and install dependencies
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Apply migrations & seed demo data (3 users, 12 items, sample requests)
python manage.py migrate
python manage.py seed_demo

# 3. Run the development server
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

### Demo Accounts
All demo accounts use password `sharehub123`:
- `ananya` (Block A)
- `rohan` (Block B)
- `maya` (Green Park)

### Run Tests
```powershell
python manage.py test
```

## 2-Minute Demo Script
1. **Browse & Filter (0:00–0:25)**: Open `/` logged out. Search for `"Drill"` or filter by `Equipment` / `Block A`. Point out the `Available` and `Lent out` badges.
2. **Request to Borrow & Contact Privacy (0:25–0:55)**: Log in as `rohan` (`sharehub123`), open `Aluminum Step Ladder (6 ft)`, and show that the owner's phone number is hidden. Submit a borrow request with pickup and return dates.
3. **Approve & Contact Reveal (0:55–1:25)**: Log in as `ananya` (`sharehub123`), open **Dashboard -> Requests for my items**, point out `rohan`'s *"1 returned on time"* reliability count and the **Overdue** flag on the seeded overdue item, then click **Approve** on `rohan`'s request.
4. **Return & Availability Reset (1:25–2:00)**: Switch back to `rohan` to show the revealed owner phone number, then as `ananya` click **Mark Returned** to show the item flipping back to `Available` and `rohan`'s on-time return count incrementing.
