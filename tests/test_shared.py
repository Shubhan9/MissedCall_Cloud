"""Two messages updating the same list at the same moment must both be kept."""
from fakes import FakeTable, load

load("gsm_guard", "src/worker/gsm_guard.py")
safety = load("safety", "src/worker/safety.py")
cases = load("cases", "src/worker/cases.py")
scam = load("scam", "src/worker/scam.py")
alerts = load("alerts", "src/worker/alerts.py")

NOW = 1797400000


class RacingTable(FakeTable):
    """Before the first versioned write lands, another worker writes first (once)."""

    def __init__(self, rival):
        super().__init__()
        self.rival, self.raced = rival, False

    def put_item(self, Item, ConditionExpression=None, **kw):
        if ConditionExpression and "ver" in ConditionExpression and not self.raced:
            self.raced = True
            self.rival(self)
        return super().put_item(Item, ConditionExpression=ConditionExpression, **kw)


def test_two_people_applying_at_once_both_saved():
    table = RacingTable(lambda t: cases.handle(t, "+919811111111", "APPLIED RTI", now=NOW))
    cases.handle(table, "+919800000001", "APPLIED UTPANNA", now=NOW)
    assert table.raced and cases.watched_count(table) == 2


def test_two_scam_reports_at_once_both_counted():
    text = "Your SBI account will be blocked today. Update KYC at sbi-kyc-update.xyz immediately"
    table = RacingTable(lambda t: scam.handle(t, "+919811111111", text, True, now=NOW, use_ai=False))
    scam.handle(table, "+919800000001", text, True, now=NOW, use_ai=False)
    [campaign] = scam.load_campaigns(table)
    assert table.raced and campaign["reports"] == 2 and len(campaign["reporters"]) == 2


def test_two_alert_subscriptions_at_once_both_kept():
    table = RacingTable(lambda t: alerts.set_subscription(t, "+919811111111", "thane"))
    alerts.set_subscription(table, "+919800000001", "thane")
    import json
    subs = json.loads(table.items[("ALERTS#SUBSCRIBERS", "ALL")]["by_place"])
    assert sorted(subs["thane"]) == ["+919800000001", "+919811111111"]
