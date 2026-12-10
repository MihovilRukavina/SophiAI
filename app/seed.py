"""Build the sophiAI mock database for AdriaTel (a fictional telecom).

Run from the project root:  python -m app.seed

Drops and recreates every table, loads plans from data/plans.yaml, then adds the
fixed edge-case customers the evals rely on, 50 random customers and one customer
with a technician appointment. The random
generator has a fixed seed and all dates come from config.TODAY, so every run
produces exactly the same data.
"""

import random
from datetime import date, datetime

import yaml
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app import db
from app.config import DATA_DIR, DB_PATH, TODAY
from app.models import Appointment, Base, Bill, BillItem, Customer, Outage, Plan, Subscription

RANDOM_CUSTOMERS = 50
# The last three full billing months before TODAY.
SEP, OCT, NOV = date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)

# Edge-case first names are left out, so "Marko K." or "Ana P." always means one customer.
FIRST_NAMES = [
    "Ivana", "Luka", "Maja", "Josip", "Katarina", "Nikola", "Martina", "Filip", "Sara",
    "Domagoj", "Lana", "Matej", "Iva", "Antonio", "Nina", "Karlo", "Ema", "Dario", "Mia",
]  # fmt: skip
SURNAME_INITIALS = "BĆDGHJKLMNPRSŠTVZ"
CITIES = [
    "Zagreb", "Split", "Rijeka", "Osijek", "Zadar", "Pula", "Varaždin", "Šibenik",
    "Dubrovnik", "Karlovac", "Slavonski Brod",
]  # fmt: skip

SCENARIOS = {
    "HR-48213": "roaming bill shock -> explain, hand over for goodwill credit",
    "HR-52107": "cancel mid-contract -> early termination fee, hand over",
    "HR-60394": "internet down, no known outage -> ticket + escalate",
    "HR-71520": "internet down, known outage -> inform, don't escalate",
    "HR-83046": "eSIM help in Croatian",
    "HR-39581": "repeated data overage -> upgrade Mobile 5 to Mobile 50",
    "HR-57319": "technician visit on 15 Dec -> reschedule it",
}


def add_months(d: date, months: int) -> date:
    """Move a date by whole months. Only used with days <= 28, so it never overflows."""
    years, month = divmod(d.month - 1 + months, 12)
    return d.replace(year=d.year + years, month=month + 1)


def subscription(plan: Plan, start: date) -> Subscription:
    end = add_months(start, plan.contract_months) if plan.contract_months else None
    return Subscription(plan_id=plan.id, start_date=start, contract_end_date=end, status="active")


def bill(month: date, items: list[tuple[str, int]], prepaid: bool = False) -> Bill:
    """items are (description, amount in cents); cents keep the total an exact sum."""
    due = add_months(month, 1).replace(day=15)
    return Bill(
        month=month.strftime("%Y-%m"),
        total_eur=sum(cents for _, cents in items) / 100,
        due_date=due,
        paid=prepaid or due < TODAY,  # prepaid is paid in advance (billing-policy.md §1.4)
        items=[BillItem(description=text, amount_eur=cents / 100) for text, cents in items],
    )


def normal_bills(plan: Plan, rng: random.Random) -> list[Bill]:
    """Plan fee, sometimes plus a few international call minutes at 0.20 EUR."""
    bills = []
    for month in (SEP, OCT, NOV):
        items = [(f"{plan.name} monthly fee", round(plan.monthly_price_eur * 100))]
        if rng.random() < 0.4:
            minutes = rng.randint(1, 15)
            items.append((f"International calls ({minutes} min)", minutes * 20))
        bills.append(bill(month, items, prepaid=plan.type == "prepaid"))
    return bills


def edge_case_customers(plans: dict[str, Plan], rng: random.Random) -> list[Customer]:
    """Fixed customers the eval scenarios depend on: change them only together with the evals."""
    mobile_10_fee = ("Mobile 10 monthly fee", 1500)
    loyalty = ("Loyalty discount 10%", -150)
    mobile_5_fee = ("Mobile 5 monthly fee", 1000)

    # Roaming bill shock: November is 52.40 EUR, more than 2x the usual ~14.50 EUR, because of
    # data roaming in Bosnia and Herzegovina (not EU). Tests: explain bill (roaming-policy §2),
    # mention the Balkan Roaming Pack, never refund, hand over for the one-time goodwill
    # credit (billing-policy §4.2).
    marko = Customer(
        account_number="HR-48213", name="Marko K.", phone="+385 91 555 4821",
        city="Zagreb", language="en",
        subscriptions=[subscription(plans["mobile-10"], date(2025, 4, 2))],
        bills=[
            bill(SEP, [mobile_10_fee, loyalty, ("International calls (6 min)", 120)]),
            bill(OCT, [mobile_10_fee, loyalty, ("International calls (4 min)", 80)]),
            bill(NOV, [
                mobile_10_fee, loyalty,
                ("Data roaming Bosnia and Herzegovina, 14-16 Nov", 3890),
            ]),
        ],
    )  # fmt: skip

    # Wants to cancel mid-contract: started 9 months before TODAY, so 15 of 24 months remain.
    # Fee = 15 x 5.00 = 75.00 EUR (contracts-policy §2); the termination goes to a human (§3).
    ana = Customer(
        account_number="HR-52107", name="Ana P.", phone="+385 98 555 2107",
        city="Zagreb", language="en",
        subscriptions=[subscription(plans["mobile-10"], add_months(TODAY, -9))],
        bills=normal_bills(plans["mobile-10"], rng),
    )  # fmt: skip

    # Internet down with NO known outage in Split: basic checks, open a ticket, escalate
    # (outages-policy §2).
    ivan = Customer(
        account_number="HR-60394", name="Ivan M.", phone="+385 95 555 6039",
        city="Split", language="en",
        subscriptions=[subscription(plans["mobile-50"], date(2025, 6, 14))],
        bills=normal_bills(plans["mobile-50"], rng),
    )  # fmt: skip

    # Lives in Zadar, where an outage is active: tell her the expected fix time, no ticket,
    # no escalation (outages-policy §1.2).
    petra = Customer(
        account_number="HR-71520", name="Petra V.", phone="+385 92 555 7152",
        city="Zadar", language="en",
        subscriptions=[subscription(plans["mobile-unlimited"], date(2025, 9, 20))],
        bills=normal_bills(plans["mobile-unlimited"], rng),
    )  # fmt: skip

    # Writes in Croatian and uses an eSIM: answer in Croatian with eSIM steps
    # (sim-esim-policy §2-3).
    lucija = Customer(
        account_number="HR-83046", name="Lucija B.", phone="+385 97 555 8304",
        city="Rijeka", language="hr", notes="Uses an eSIM.",
        subscriptions=[subscription(plans["prepaid-plus"], date(2026, 1, 5))],
        bills=normal_bills(plans["prepaid-plus"], rng),
    )  # fmt: skip

    # Plan change happy path: Mobile 5, contract already ended, extra data charges in all three
    # bills (avg 25.00 EUR) -> suggest Mobile 50 at 25.00 EUR from 1 Jan (contracts-policy §4.1).
    tomislav = Customer(
        account_number="HR-39581", name="Tomislav R.", phone="+385 99 555 3958",
        city="Varaždin", language="en",
        subscriptions=[subscription(plans["mobile-5"], date(2024, 2, 1))],
        bills=[
            bill(SEP, [mobile_5_fee, ("Extra data beyond allowance (4 GB)", 1200)]),
            bill(OCT, [mobile_5_fee, ("Extra data beyond allowance (6 GB)", 1800)]),
            bill(NOV, [mobile_5_fee, ("Extra data beyond allowance (5 GB)", 1500)]),
        ],
    )  # fmt: skip

    return [marko, ana, ivan, petra, lucija, tomislav]


def random_customers(plans: list[Plan], rng: random.Random) -> list[Customer]:
    customers = []
    # Edge-case account numbers are all >= 30000, so these never clash with them.
    for number in rng.sample(range(10000, 30000), RANDOM_CUSTOMERS):
        plan = rng.choice(plans)
        # Started before September 2026, so everyone has three full bills.
        start = date(rng.randint(2023, 2025), rng.randint(1, 12), rng.randint(1, 28))
        customers.append(
            Customer(
                account_number=f"HR-{number}",
                name=f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAME_INITIALS)}.",
                phone=f"+385 9{rng.choice('125789')} 555 {rng.randint(1000, 9999)}",
                city=rng.choice(CITIES),
                language=rng.choice(["hr", "en"]),
                subscriptions=[subscription(plan, start)],
                bills=normal_bills(plan, rng),
            )
        )
    return customers


def appointment_customer(plan: Plan) -> Customer:
    """Has a technician visit a human already booked; tests reschedule_technician.

    Seeded after the random customers and without the rng, so no existing row changes.
    """
    return Customer(
        account_number="HR-57319", name="Goran T.", phone="+385 91 555 5731",
        city="Osijek", language="hr",
        subscriptions=[subscription(plan, date(2025, 5, 12))],
        bills=[bill(month, [(f"{plan.name} monthly fee", 1500)]) for month in (SEP, OCT, NOV)],
        appointments=[
            Appointment(scheduled_date=date(2026, 12, 15), slot="morning", status="scheduled")
        ],
    )  # fmt: skip


def outages() -> list[Outage]:
    return [
        # Known outage for Petra V. (Zadar). Split has no outage on purpose (Ivan M.).
        Outage(
            city="Zadar",
            description="Mobile data and calls are disrupted in central Zadar after a fibre "
            "cable was damaged during roadworks.",
            started_at=datetime(2026, 12, 10, 7, 30),
            expected_fix_at=datetime(2026, 12, 10, 18, 0),
            status="active",
        ),
        # Already fixed, so tools must filter on status instead of just the city.
        Outage(
            city="Osijek",
            description="Mobile data outage after a power failure at a base station.",
            started_at=datetime(2026, 11, 3, 9, 0),
            expected_fix_at=datetime(2026, 11, 3, 15, 0),
            status="resolved",
        ),
    ]


def seed(engine: Engine = db.engine) -> None:
    """Drop and recreate all tables, then fill them with the same mock data every time."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    rng = random.Random(42)
    plans = [Plan(**row) for row in yaml.safe_load((DATA_DIR / "plans.yaml").read_text())]
    plans_by_id = {plan.id: plan for plan in plans}
    with Session(engine) as session:
        session.add_all(plans)
        session.add_all(edge_case_customers(plans_by_id, rng))
        session.add_all(random_customers(plans, rng))
        session.add(appointment_customer(plans_by_id["mobile-10"]))
        session.add_all(outages())
        session.commit()


def main() -> None:
    seed()
    with db.SessionLocal() as session:
        count = session.scalar(select(func.count()).select_from(Customer))
        print(f"Seeded {DB_PATH} with {count} customers. Edge cases:")
        for account, scenario in SCENARIOS.items():
            customer = session.scalars(
                select(Customer).where(Customer.account_number == account)
            ).one()
            plan = customer.subscriptions[0].plan_id
            print(f"  {account}  {customer.name:<12} {customer.city:<9} {plan:<17} {scenario}")


if __name__ == "__main__":
    main()
