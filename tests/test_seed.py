"""Checks for the sophiAI mock data. Seeds a temporary database, never data/sophiai.db."""

import re

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR, TODAY
from app.db import make_engine
from app.models import Base, Bill, Customer, Outage, Plan, Subscription
from app.seed import seed

POLICIES = sorted((DATA_DIR / "policies").glob("*.md"))


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    engine = make_engine(tmp_path_factory.mktemp("db") / "test.db")
    seed(engine)
    return engine


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


def customer(session, account_number):
    return session.scalars(select(Customer).where(Customer.account_number == account_number)).one()


def snapshot(engine):
    with engine.connect() as conn:
        return {
            table.name: conn.execute(table.select().order_by(*table.primary_key)).all()
            for table in Base.metadata.sorted_tables
        }


def test_seeding_twice_gives_identical_data(engine):
    first = snapshot(engine)
    seed(engine)
    assert first["customers"]
    assert snapshot(engine) == first


def test_marko_roaming_bill_shock(session):
    november = next(b for b in customer(session, "HR-48213").bills if b.month == "2026-11")
    assert november.total_eur == 52.40
    assert round(sum(item.amount_eur for item in november.items), 2) == 52.40
    assert any(
        "roaming" in item.description.lower() and item.amount_eur == 38.90
        for item in november.items
    )


def test_every_bill_items_sum_to_total(session):
    for bill in session.scalars(select(Bill)):
        assert round(sum(item.amount_eur for item in bill.items), 2) == bill.total_eur, bill.id


def test_outages_split_none_zadar_one(session):
    active = session.scalars(select(Outage.city).where(Outage.status == "active")).all()
    assert "Split" not in active
    assert active.count("Zadar") == 1


def test_ana_has_15_contract_months_left(session):
    end = customer(session, "HR-52107").subscriptions[0].contract_end_date  # Ana P.
    assert (end.year - TODAY.year) * 12 + (end.month - TODAY.month) == 15


def test_policy_files_have_numbered_sections():
    assert len(POLICIES) == 6
    for path in POLICIES:
        headings = re.findall(r"^#{2,} .*$", path.read_text(), re.MULTILINE)
        assert headings, path.name
        for heading in headings:
            # "## 2. Roaming outside the EU" or "### 2.1 Not included in any plan"
            assert re.match(r"(## \d+\. |### \d+\.\d+ )\S", heading), f"{path.name}: {heading}"


def test_subscriptions_reference_existing_plans(session):
    plan_ids = set(session.scalars(select(Plan.id)))
    assert set(session.scalars(select(Subscription.plan_id))) <= plan_ids


def test_pricing_doc_matches_plans_yaml():
    doc = (DATA_DIR / "policies" / "plans-and-pricing.md").read_text()
    for plan in yaml.safe_load((DATA_DIR / "plans.yaml").read_text()):
        row = next(line for line in doc.splitlines() if line.startswith(f"| {plan['name']} |"))
        assert f"| {plan['monthly_price_eur']:.2f} EUR |" in row, plan["id"]
