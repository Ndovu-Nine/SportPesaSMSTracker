from fastapi import FastAPI, Request
import sqlite3, re, datetime

app = FastAPI()
DB = "bets.db"

# ---------- DB Setup ----------
def init_db():
    conn = sqlite3.connect(DB)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS bets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day DATETIME NOT NULL,
        email TEXT NOT NULL,
        bet_id TEXT UNIQUE NOT NULL,
        details TEXT,
        bet_amount REAL,
        gain REAL DEFAULT 0,
        outcome TEXT DEFAULT 'pending',
        previous_balance REAL,
        new_balance REAL,
        pct_change REAL
    )""")
    conn.close()

init_db()

# ---------- Helper: Compute % change ----------
def compute_pct_change(previous_balance, new_balance):
    if previous_balance is None or previous_balance == 0:
        return 0
    return ((new_balance - previous_balance) / previous_balance) * 100

# ---------- Receive SMS ----------
@app.post("/sms")
async def receive_sms(request: Request):
    body = await request.json()
    message = body.get("message", "")
    email = body.get("email", "").lower().strip()

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    # --- Bet Confirmation (Single) ---
    confirm = re.match(
        r"BetID (\d+) on (.*?), (.*?), confirmed. Amount ([\d\.]+)/=.*?KSH([\d\.]+) Your S-Pesa balance:KSH([\d\.]+)",
        message
    )
    if confirm:
        bet_id, fixture, market, amount, possible_win, balance_after = confirm.groups()
        bet_id, details = bet_id.strip(), f"{fixture.strip()}, {market.strip()}"
        bet_amount = float(amount)
        balance_after_val = float(balance_after)
        previous_balance = balance_after_val + bet_amount

        # Insert only if bet_id not exists
        cur.execute("SELECT 1 FROM bets WHERE bet_id = ?", (bet_id,))
        if not cur.fetchone():
            cur.execute("""
                INSERT INTO bets(day,email,bet_id,details,bet_amount,gain,outcome,previous_balance,new_balance,pct_change)
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (datetime.datetime.now(), email, bet_id, details, bet_amount, 0, "pending", previous_balance, balance_after_val, 0))
            conn.commit()

        conn.close()
        return {"status": "ok", "type": "single", "bet_id": bet_id}

    # --- Bet Confirmation (Multi) ---
    multi = re.match(
        r"BET:(\d+) ([A-Z0-9#\.]+) Amnt:KSH([\d\.]+) POSSIBLE PAYOUT:KSH([\d\.]+) Bal:KSH([\d\.]+)",
        message
    )
    if multi:
        bet_id, bet_details, amount, possible_win, balance_after = multi.groups()
        bet_id, details = bet_id.strip(), bet_details.replace("#", " / ")
        bet_amount = float(amount)
        balance_after_val = float(balance_after)
        previous_balance = balance_after_val + bet_amount
        # Insert only if bet_id not exists
        cur.execute("SELECT 1 FROM bets WHERE bet_id = ?", (bet_id,))
        if not cur.fetchone():
            cur.execute("""
                INSERT INTO bets(day,email,bet_id,details,bet_amount,gain,outcome,previous_balance,new_balance,pct_change)
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (datetime.datetime.now(), email, bet_id, details, bet_amount, 0, "pending", previous_balance, balance_after_val, 0))
            conn.commit()

        conn.close()
        return {"status": "ok", "type": "multi", "bet_id": bet_id}

    # --- Win Notification ---
    win = re.match(
        r"CONGRATULATIONS! You WON KSH([\d\.]+) on (.*?), (.*?) \(BetID (\d+)\).",
        message
    )
    if win:
        gain, fixture, market, bet_id = win.groups()
        gain = float(gain)
        bet_id, details = bet_id.strip(), f"{fixture.strip()}, {market.strip()}"

        # fetch balances to calculate percentage change
        cur.execute("SELECT previous_balance, new_balance, bet_amount FROM bets WHERE email=? AND bet_id=?", (email, bet_id))
        row = cur.fetchone()
        if row:
            previous_balance, balance_after_bet, bet_amount = row
            new_balance_after_win = previous_balance + (gain - bet_amount)
            pct_change = compute_pct_change(previous_balance, new_balance_after_win)
            cur.execute("""
                UPDATE bets
                SET gain=?, outcome='won', new_balance=?, pct_change=?
                WHERE email=? AND bet_id=?
            """, (gain, new_balance_after_win, pct_change, email, bet_id))
            conn.commit()

        conn.close()
        return {"status": "ok", "type": "win", "bet_id": bet_id}

    conn.close()
    return {"status": "ignored", "msg": message}

# ---------- Progress Endpoint ----------
@app.get("/progress/{email}")
def get_progress(email: str):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    # Mark losses older than 24h
    cur.execute("""
        UPDATE bets
        SET outcome='loss',
            pct_change = ( -bet_amount / previous_balance ) * 100
        WHERE outcome='pending'
        AND datetime(day, '+24 hours') <= datetime('now')
    """)
    conn.commit()

    cur.execute("""
        SELECT day, bet_id, details, bet_amount, gain, outcome,previous_balance, new_balance, pct_change
        FROM bets
        WHERE email = ?
        ORDER BY id
    """, (email.lower(),))
    rows = cur.fetchall()
    conn.close()

    # Convert to JSON-friendly list of dicts
    return [
        {
            "day": r[0],
            "bet_id": r[1],
            "details": r[2],
            "bet_amount": r[3],
            "gain": r[4],
            "outcome": r[5],
            "previous_balance": r[6],
            "new_balance": r[7],
            "pct_change": r[8]
        }
        for r in rows
    ]
