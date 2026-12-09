"""Super admin: obunani uzaytirish summasi tarif va muddatdan avtomatik (qo'lda yozilmaydi), faqat Payme/Click."""
import pytest
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from tests.conftest import auth_header, create_business
from tests.test_branches import create_branch

API = "/api/v1/superadmin/businesses"


@pytest.fixture
def sql():
    eng = create_engine(get_settings().migration_database_url)
    with eng.connect() as c:
        def run(q, **p):
            r = c.execute(text(q), p)
            c.commit()
            return r
        yield run
    eng.dispose()


def quote(client, superadmin, biz_id, days):
    r = client.get(f"{API}/{biz_id}/subscription/quote", params={"days": days}, headers=auth_header(superadmin))
    assert r.status_code == 200, r.text
    return r.json()


def test_amount_follows_plan_and_period(client, superadmin, sql):
    biz = create_business(client, superadmin)
    fee = sql("SELECT monthly_fee FROM businesses WHERE id = :b", b=biz["id"]).scalar()
    assert fee > 0
    q = quote(client, superadmin, biz["id"], 30)
    assert q["monthly"] == fee and q["months"] == 1 and q["amount"] == fee and q["plan_name"]
    assert q["lines"][0]["kind"] == "base" and q["lines"][0]["amount"] == fee
    for days, months in ((60, 2), (90, 3), (180, 6), (365, 12)):
        q = quote(client, superadmin, biz["id"], days)
        assert (q["months"], q["amount"]) == (months, fee * months), days
    q = quote(client, superadmin, biz["id"], 45)                       # oyga to'g'ri kelmaydi — kunbay
    assert q["months"] is None and q["amount"] == round(fee * 45 / 30)

    # Tarif narxi o'zgarsa — summa ham
    sql("UPDATE businesses SET monthly_fee = 399000 WHERE id = :b", b=biz["id"])
    assert quote(client, superadmin, biz["id"], 60)["amount"] == 798000
    for bad in (0, 3661):
        assert client.get(f"{API}/{biz['id']}/subscription/quote", params={"days": bad},
                          headers=auth_header(superadmin)).status_code == 422


def test_package_discount_and_due_charges(client, superadmin, sql):
    biz = create_business(client, superadmin)
    sql("UPDATE businesses SET monthly_fee = 100000 WHERE id = :b", b=biz["id"])
    old = sql("SELECT discount_pct FROM billing_packages WHERE months = 3").scalar()
    sql("UPDATE billing_packages SET discount_pct = 10 WHERE months = 3")
    try:
        q = quote(client, superadmin, biz["id"], 90)
        assert q["discount_pct"] == 10 and q["amount"] == 270000
    finally:
        sql("UPDATE billing_packages SET discount_pct = :d WHERE months = 3", d=old)

    # To'lanmagan qarz: qo'lda uzaytirish uni yopadi, shuning uchun summaga qo'shiladi
    sql("""INSERT INTO billing_charges (head_id, business_id, kind, amount, period_from, period_to)
           VALUES (:b, :b, 'activation', 25000, now(), now() + interval '5 days')""", b=biz["id"])
    q = quote(client, superadmin, biz["id"], 30)
    assert q["charges_amount"] == 25000 and q["amount"] == 125000 and q["lines"][-1]["kind"] == "charges"
    r = client.post(f"{API}/{biz['id']}/subscription/renew", headers=auth_header(superadmin),
                    json={"days": 30, "method": "click", "amount": 125000})
    assert r.status_code == 200, r.text
    assert sql("SELECT count(*) FROM billing_charges WHERE head_id = :b AND status = 'due'", b=biz["id"]).scalar() == 0
    hist = client.get(f"{API}/{biz['id']}/subscription/payments", headers=auth_header(superadmin)).json()
    assert (hist[0]["amount"], hist[0]["method"], hist[0]["days"]) == (125000, "click", 30)


def test_branch_quote_is_chain_total(client, superadmin):
    head = create_business(client, superadmin)
    r, _ = create_branch(client, superadmin, head)
    assert r.status_code == 201, r.text
    qh, qb = quote(client, superadmin, head["id"], 30), quote(client, superadmin, r.json()["id"], 30)
    assert qb == qh and qh["business_id"] == head["id"]
    assert {x["kind"] for x in qh["lines"]} >= {"base", "branch"} and qh["monthly"] == sum(x["amount"] for x in qh["lines"])


def test_renew_unblocks_and_writes_exact_amount(client, superadmin, sql):
    biz = create_business(client, superadmin)
    sql("UPDATE businesses SET is_active = FALSE, subscription_ends_at = now() - interval '1 day' WHERE id = :b", b=biz["id"])
    amount = quote(client, superadmin, biz["id"], 60)["amount"]
    r = client.post(f"{API}/{biz['id']}/subscription/renew", headers=auth_header(superadmin), json={"days": 60, "method": "payme"})
    assert r.status_code == 200 and r.json()["operational"] is True and r.json()["is_active"] is True
    hist = client.get(f"{API}/{biz['id']}/subscription/payments", headers=auth_header(superadmin)).json()
    assert (hist[0]["amount"], hist[0]["method"]) == (amount, "payme")
    # Direktor narxni so'rab ham, uzaytirib ham bo'lmaydi
    owner = auth_header(biz["owner"])
    assert client.get(f"{API}/{biz['id']}/subscription/quote", params={"days": 30}, headers=owner).status_code == 403
