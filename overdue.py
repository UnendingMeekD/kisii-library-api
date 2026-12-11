import datetime
import sqlite3

# local only: makes a loan late so you can show a fine
loan_id = input("Loan id to make late: ")
days = 5

past = datetime.date.today() - datetime.timedelta(days=days)

db = sqlite3.connect("library.db")
db.execute("UPDATE loans SET dueDate = ? WHERE id = ?", (past.isoformat(), loan_id))
db.commit()
count = db.total_changes
db.close()

if count == 0:
    print("No loan found with that id")
else:
    print("Done, the loan is now", days, "days late")