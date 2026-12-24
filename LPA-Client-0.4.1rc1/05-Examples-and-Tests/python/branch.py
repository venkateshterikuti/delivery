"""FastAPI fixture. Separate household and payroll tables with borrower-local position IDs."""
from fastapi import FastAPI
import sqlite3

app = FastAPI()


def load(case, db):
    members = []
    for (person,) in db.execute("select person from roster where case_no=? order by person", (case,)):
        places, earnings = [], []
        for role, cents in db.execute("select role, monthly from wages where case_no=? and person=? order by role", (case, person)):
            places.append(dict(key=role, employment_status_type="Current", FullName=f"Shop {role}"))
            earnings.append(dict(roleKey=role, paidByJob=True, kind="Base", monthlyPay=f"{cents//100}.{cents%100:02}"))
        earnings.append(dict(roleKey=None, paidByJob=False, kind="DividendsInterest", monthlyPay="35.00"))
        members.append(dict(key=person, workplaces=places, receipts=earnings, borrower_birth_date="1981-04-12"))
    return members


@app.post("/branch")
def prepare(case: str, rows: list[dict]):
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
        CREATE TABLE roster (case_no TEXT, person TEXT, PRIMARY KEY (case_no, person));
        CREATE TABLE wages (case_no TEXT, person TEXT, role TEXT, monthly INTEGER,
          PRIMARY KEY (case_no, person, role), FOREIGN KEY (case_no, person) REFERENCES roster(case_no, person));
        """)
        for row in rows:
            db.execute("insert into roster values (?,?)", (row["case"], row["member"]))
            db.executemany("insert into wages values (?,?,?,?)",
                           [(row["case"], row["member"], code, amt) for code, amt in row["roles"].items()])
        members = load(case, db)
    finally:
        db.close()
    application = {"members": members, "application_id": case}
    return application
