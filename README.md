# ShareHub

Reliable neighbourhood lending built with **Django + SQLite + Django Templates + Tailwind CSS (CDN)**.

## Features
- **Landing & Browse**: Live community stats (items shared, members, successful returns), newest-first browse with 12-per-page pagination, search by name/description, filters by category and area, and `Available` / `Lent out` badges.
- **Auth & Profiles**: Signup, login, logout, neighbourhood/area and phone settings, plus borrower reliability stats (**Returned on time** count and **1–5 star average rating**).
- **Item Management**: Owner-only add, edit, **My Items** page, and delete (blocked while lent out).
- **Reliable Borrow Flow**: Booked date ranges shown on item pages, validation against self-borrowing, past dates, invalid date ranges, and overlapping approved requests, plus borrower **Cancel Request** for pending requests.
- **Two-Tab Dashboard & Trust Layer**:
  - *Requests for my items*: Approve, Decline, Mark Returned, and rate borrowers 1–5 stars with an optional comment.
  - *My borrow requests*: Status tracking, **Overdue (X days)** badges, and owner contact details revealed only after approval.
- **Console Email Notifications**: Sends emails via Django's console mailer on new request, approved, declined, returned, overdue reminders (`python manage.py send_overdue_reminders`), issue resolution, and Request Board offers.
- **Request Board**: Members can post items they need (`/board/`, `/board/new/`) with date validation, filter by category/area, and receive offers (linking to an offered item or message-only) with requester-only Fulfill/Close actions.
- **Borrower Trust Score Badge**: Computed trust levels (`New`, `Reliable`, `Trusted`) shown across profiles, dashboards, item pages, and navbar; owners can set a minimum trust level (`Anyone`, `Reliable`, `Trusted`) per item.
- **Loan Extension Requests**: Borrowers on approved loans can request up to +14 days (with overlap checking and cancel support), and owners can approve or decline from the dashboard with automatic due-date, overdue, and email updates.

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
- `ananya` (Block A — member)
- `rohan` (Block B — member)
- `maya` (Green Park — member)
- `manager1` (Block A — Community Manager)

### Useful Commands
```powershell
# Run full test suite
python manage.py test

# Send overdue reminder emails to console
python manage.py send_overdue_reminders
```

## 2-Minute Demo Script
1. **Landing & Browse (0:00–0:25)**: Open `/` to show the pitch and live community counts, then click **Browse Items**. Filter by category or area and point out the `Available` and `Lent out` badges.
2. **Booked Dates & Borrow Request (0:25–0:55)**: Log in as `rohan` (`sharehub123`), open `Aluminum Step Ladder (6 ft)`, note that the owner's phone is hidden and booked dates are shown, and submit a borrow request.
3. **Approve, Overdue Badge & Contact Reveal (0:55–1:30)**: Log in as `ananya` (`sharehub123`), open **Dashboard -> Requests for my items**, show `rohan`'s reliability count and the **Overdue (X days)** badge on the seeded overdue item, then click **Approve** on `rohan`'s request (check the server console for the email notification).
4. **Return & Rate Borrower (1:30–2:00)**: Switch to `rohan` to show the revealed owner phone number, then as `ananya` click **Mark Returned** and submit a **5 ★** rating. Show `rohan`'s updated profile with **Returned on time** and **Average rating**.
5. **Community Manager & Issue Resolution (Bonus)**: Report an issue on an item as `rohan`, then log in as `manager1` (`sharehub123`) and open **Manager** (`/manager/`) to view Block A stats, overdue colony loans, and resolve an issue with a manager note (visible on the reporter's **My Reports** page).
6. **Request Board**: Open **Request Board** (`/board/`), view `maya`'s open post with `ananya`'s offer, or post a new request as `rohan`.
7. **Borrower Trust Score Badge**: Try requesting `Projector (1080p Mini)` (`Reliable+ only`) as `maya` (`New`, blocked) vs. `rohan` (`Reliable`, allowed), and view `ananya`'s `Trusted` badge.
8. **Loan Extension Requests**: Log in as `rohan` (`sharehub123`), open **Dashboard -> Requests for my items**, and approve `ananya`'s pending extension on `Soldering Iron Kit` (updating `due_date` and sending a console email).
