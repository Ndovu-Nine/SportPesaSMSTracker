# Interactive Martingale Tracker with 5% Target Profit
# Author: Football GPT

import math

class MartingaleTracker:
    def __init__(self, balance, target_percent=0.05):
        self.initial_balance = balance
        self.balance = balance
        self.target_percent = target_percent
        self.target_profit = target_percent * self.initial_balance
        self.cumulative_loss = 0.0
        self.history = []

    def next_bet(self, odds, outcome=None, bet_amount=None):
        """Calculate next bet and update based on outcome."""

        # Auto-calc bet if not given
        if bet_amount is None:
            bet_amount = (self.cumulative_loss + self.target_profit) / (odds - 1)
            bet_amount = math.ceil(bet_amount)

        # Process outcome
        if outcome:
            outcome = outcome.lower()
            if outcome == 'w':
                profit = bet_amount * (odds - 1)
                net_profit = profit - self.cumulative_loss
                self.balance += profit
                self.cumulative_loss = 0.0
                result = "WIN"
            elif outcome == 'l':
                self.balance -= bet_amount
                self.cumulative_loss += bet_amount
                net_profit = -bet_amount
                result = "LOSE"
            else:
                raise ValueError("Outcome must be 'w' or 'l'.")

            self.history.append({
                "odds": odds,
                "stake": round(bet_amount, 2),
                "outcome": result,
                "net_profit": round(net_profit, 2),
                "balance": round(self.balance, 2)
            })

        # Suggest next stake
        next_bet = (self.cumulative_loss + self.target_profit) / (odds - 1)
        next_bet = math.ceil(next_bet)

        return {
            "next_bet": round(next_bet, 2),
            "current_balance": round(self.balance, 2),
            "cumulative_loss": round(self.cumulative_loss, 2)
        }

    def stats(self):
        total_bets = len(self.history)
        if total_bets == 0:
            return {"win_rate": 0, "profit_loss": 0, "total_bets": 0}

        wins = sum(1 for h in self.history if h["outcome"] == "WIN")
        profit_loss = self.balance - self.initial_balance
        win_rate = (wins / total_bets) * 100

        return {
            "win_rate": round(win_rate, 2),
            "profit_loss": round(profit_loss, 2),
            "total_bets": total_bets
        }

    def summary(self):
        print("\n--------------- Betting History ---------------")
        for i, h in enumerate(self.history, start=1):
            print(f"{i}. Odds={h['odds']} | Stake={h['stake']} | {h['outcome']} | "
                  f"P/L={h['net_profit']} | Balance={h['balance']}")
        s = self.stats()
        print(f"\n--------------- Summary ---------------")
        print(f"Total Bets: {s['total_bets']} | Win Rate: {s['win_rate']}% | "
              f"Profit/Loss: {s['profit_loss']:.2f}")
        print(f"Current Balance: {self.balance:.2f}")

    def profit_goal_reached(self):
        """Check if profit target is achieved."""
        current_profit = self.balance - self.initial_balance
        return current_profit >= self.target_profit


def main():
    print("🎯 Martingale Tracker (5% Target Profit)\n")

    # Initialize
    balance = float(input("Enter starting balance: "))
    tracker = MartingaleTracker(balance)

    while True:
        print("\n--------------- New Bet ---------------")
        try:
            odds = float(input("Enter odds (decimal): "))
        except ValueError:
            print("Invalid input, please enter a number for odds.")
            continue

        # Suggest next bet amount
        suggestion = tracker.next_bet(odds)
        print(f"Suggested stake: {suggestion['next_bet']}")
        print(f"Current balance: {suggestion['current_balance']}")
        print(f"Cumulative loss: {suggestion['cumulative_loss']}")

        # Confirm or override stake
        custom = input("Use suggested stake? (y/n): ").lower()
        if custom == 'n':
            bet_amount = float(input("Enter custom stake amount: "))
        else:
            bet_amount = suggestion['next_bet']

        # Ask for outcome
        outcome = input("Enter outcome ('win' or 'lose'): ").lower()
        tracker.next_bet(odds, outcome, bet_amount)

        # Show summary stats
        stats = tracker.stats()
        print(f"\nWin Rate: {stats['win_rate']}% | Profit/Loss: {stats['profit_loss']} | "
              f"Balance: {tracker.balance:.2f}")

        # Auto-check for profit target
        if tracker.profit_goal_reached():
            print(f"\n🎉 Target profit reached! You made {stats['profit_loss']:.2f}, "
                  f"which is ≥ {tracker.target_profit:.2f}. Exiting...")
            break

        # Ask to continue
        cont = input("\nDo you want to enter another bet? (y/n): ").lower()
        if cont != 'y':
            break

    tracker.summary()


if __name__ == "__main__":
    main()
