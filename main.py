from fastapi import FastAPI, Request
import sqlite3, re, datetime, json
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Union, Optional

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
    conn.execute("""
    CREATE TABLE IF NOT EXISTS fixtures (
        id INTEGER PRIMARY KEY,
        sms_id INTEGER,
        competition TEXT,
        country TEXT,
        home_team TEXT,
        away_team TEXT,
        match_date DATETIME,
        home_odds REAL,
        draw_odds REAL,
        away_odds REAL,
        markets TEXT
    )""")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS markets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fixture_id INTEGER NOT NULL,
        market_id INTEGER NOT NULL,
        market_name TEXT,
        specifier TEXT,
        selections TEXT,
        UNIQUE(fixture_id, market_id, specifier) ON CONFLICT REPLACE
    )""")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS dailyStats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        start_time TEXT,
        league_name TEXT,
        home_team TEXT,
        home_form TEXT,
        away_team TEXT,
        away_form TEXT,
        home_odds REAL,
        draw_odds REAL,
        away_odds REAL,
        u_35_pct TEXT,
        avg REAL,
        UNIQUE(start_time, home_team, away_team) ON CONFLICT REPLACE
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

# ---------- Receive Fixtures ----------
@app.post("/fixtures")
async def receive_fixtures(request: Request):
    fixtures_data = await request.json()

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    for fixture in fixtures_data:
        match_id = fixture.get("id")
        sms_id = fixture.get("smsId")
        competition = fixture.get("competition", {}).get("name")
        country = fixture.get("country", {}).get("name")

        competitors = fixture.get("competitors", [])
        home_team = competitors[0].get("name") if len(competitors) > 0 else None
        away_team = competitors[1].get("name") if len(competitors) > 1 else None

        timestamp = fixture.get("dateTimestamp")
        match_date = datetime.datetime.fromtimestamp(timestamp / 1000) if timestamp else None

        home_odds, draw_odds, away_odds = 0.0, 0.0, 0.0
        for market in fixture.get("markets", []):
            if market.get("id") == 10:  # 3 Way market
                for selection in market.get("selections", []):
                    short_name = selection.get("shortName")
                    try:
                        odds = float(selection.get("odds", 0))
                    except (ValueError, TypeError):
                        odds = 0.0
                    if short_name == "1":
                        home_odds = odds
                    elif short_name == "X":
                        draw_odds = odds
                    elif short_name == "2":
                        away_odds = odds
                break

        if match_id:
            cur.execute("""
                INSERT OR REPLACE INTO fixtures (id, sms_id, competition, country, home_team, away_team, match_date, home_odds, draw_odds, away_odds, markets)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (match_id, sms_id, competition, country, home_team, away_team, match_date, home_odds, draw_odds, away_odds, None))

    conn.commit()
    conn.close()

    return {"status": "ok", "message": f"{len(fixtures_data)} fixtures processed."}

# ---------- Todays Fixtures Endpoint ----------
@app.put("/fixtures/markets")
async def update_fixture_markets(request: Request):
    """
    Receives a dictionary of fixture IDs to lists of markets and updates the database.
    """
    markets_data = await request.json()
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    updated_count = 0

    for fixture_id_str, markets in markets_data.items():
        try:
            fixture_id = int(fixture_id_str)
            # Store individual markets
            for market in markets:
                cur.execute("""
                    INSERT INTO markets (fixture_id, market_id, market_name, specifier, selections)
                    VALUES (?, ?, ?, ?, ?)
                """, (fixture_id, market.get('id'), market.get('name'), str(market.get('specValue')), json.dumps(market.get('selections'))))

            # Cache the full market list in the fixtures table
            cur.execute("UPDATE fixtures SET markets = ? WHERE id = ?", (json.dumps(markets), fixture_id))
            if cur.rowcount > 0:
                updated_count += 1
        except (ValueError, TypeError) as e:
            print(f"Skipping invalid fixture data for key {fixture_id_str}: {e}")

    conn.commit()
    conn.close()
    return {"status": "ok", "message": f"{updated_count} fixtures updated with new markets."}

@app.get("/fixtures/today")
def get_todays_fixtures():
    """
    Returns a list of fixtures scheduled for the current day.
    """
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute("""
        SELECT id, sms_id, competition, country, home_team, away_team, match_date, home_odds, draw_odds, away_odds, markets
        FROM fixtures
        WHERE DATE(match_date) >= DATE('now', 'localtime')
        ORDER BY match_date
    """)
    rows = cur.fetchall()
    conn.close()

    # Convert to JSON-friendly list of dicts
    return [
        {
            "id": r[0],
            "sms_id": r[1],
            "competition": r[2],
            "country": r[3],
            "home_team": r[4],
            "away_team": r[5],
            "match_date": r[6],
            "home_odds": r[7],
            "draw_odds": r[8],
            "away_odds": r[9],
            "markets": json.loads(r[10]) if r[10] else []
        }
        for r in rows
    ]

# ---------- Daily Stats Endpoint ----------
@app.post("/dailyStats")
async def daily_stats(request: Request):
    """
    Accepts JSON DOM structure and extracts match data to save into the dailyStats table.
    """
    data = await request.json()

    def get_text(node):
        """Recursively extract text from a JSON DOM node."""
        if isinstance(node, str):
            return node.strip()
        if isinstance(node, dict):
            children = node.get("children", [])
            texts = [get_text(c) for c in children]
            return " ".join([t for t in texts if t])
        if isinstance(node, list):
            texts = [get_text(c) for c in node]
            return " ".join([t for t in texts if t])
        return ""

    def find_all_nodes(node, tag=None, class_contains=None):
        """Recursively find nodes by tag/class substring."""
        results = []
        if isinstance(node, dict):
            tag_match = not tag or node.get("tagName") == tag
            cls = node.get("attributes", {}).get("class", "")
            class_match = not class_contains or (class_contains in cls)
            if tag_match and class_match:
                results.append(node)
            for child in node.get("children", []):
                results.extend(find_all_nodes(child, tag, class_contains))
        elif isinstance(node, list):
            for child in node:
                results.extend(find_all_nodes(child, tag, class_contains))
        return results

    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    inserted = 0

    # Loop through all <ul class="match ..."> entries
    for match_node in find_all_nodes(data, "ul", "match row"):
        league_node = find_all_nodes(match_node, "div", "hover-modal-content semi-bold")
        league_name = get_text(league_node[0]) if league_node else ""

        # --- Start Time ---
        start_time = ""
        start_time_node = find_all_nodes(match_node, "span", "timezone-convert-match-regular")
        if start_time_node:
                # Try to get data-time attribute (epoch seconds)
                data_time = start_time_node[0].get("attributes", {}).get("data-time")
                if data_time and data_time.isdigit():
                    # Convert from epoch to yyyy-MM-dd HH:mm
                    dt = datetime.datetime.fromtimestamp(int(data_time))
                    start_time = dt.strftime("%Y-%m-%d %H:%M")
                else:
                    # fallback: use visible time text if no attribute
                    start_time = get_text(start_time_node[0])

        home_team_node = find_all_nodes(match_node, "a", "team home")
        home_team = get_text(home_team_node[0]) if home_team_node else ""

        away_team_node = find_all_nodes(match_node, "a", "team away")
        away_team = get_text(away_team_node[0]) if away_team_node else ""

        form_nodes = find_all_nodes(match_node, "div", "form-box")
        home_form = get_text(form_nodes[0]) if len(form_nodes) > 0 else ""
        away_form = get_text(form_nodes[1]) if len(form_nodes) > 1 else ""

        # Odds
        odds_nodes = find_all_nodes(match_node, "div", "stat odds")
        odds_texts = [get_text(o) for o in odds_nodes]
        odds_numbers = []
        for t in odds_texts:
            odds_numbers.extend([x for x in t.split() if x.replace(".", "", 1).isdigit()])
        home_odds, draw_odds, away_odds = (odds_numbers + ["", "", ""])[:3]

        # under3.5Pct & avg
        stats_nodes = find_all_nodes(match_node, "div", "stat dark-gray")
        stat_vals = []

        for s in stats_nodes:
            # Extract only the first numeric token (e.g. 86%, 2.08)
            text = get_text(s)
            m = re.search(r"[\d.]+%?", text)
            stat_vals.append(m.group(0) if m else "")

        u_35_pct, avg = (stat_vals + ["", ""])[:2]

        cur.execute("""
            INSERT OR REPLACE INTO dailyStats
            (start_time, league_name, home_team, home_form, away_team, away_form,
             home_odds, draw_odds, away_odds, u_35_pct, avg)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (start_time, league_name, home_team, home_form, away_team, away_form,
              home_odds, draw_odds, away_odds, u_35_pct, avg))
        inserted += 1

    conn.commit()
    conn.close()

    return {"status": "ok", "message": f"{inserted} records saved to dailyStats"}
