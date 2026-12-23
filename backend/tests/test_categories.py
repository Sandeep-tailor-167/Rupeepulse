from app.services.category_service import SYSTEM_CATEGORIES, classify, is_valid_category


def test_system_categories_cover_spec():
    for cat in ["Food", "Travel", "Shopping", "Bills", "Subscriptions", "Education",
                "Healthcare", "Entertainment", "Rent", "Transfers", "Income", "Other"]:
        assert cat in SYSTEM_CATEGORIES


def test_classify_food_delivery():
    assert classify("Swiggy", "Order #123") == ("Food", "rules")


def test_classify_travel():
    assert classify("Uber", None)[0] == "Travel"
    assert classify("Indian Railways", "IRCTC ticket")[0] == "Travel"


def test_classify_bills_vs_subscriptions():
    assert classify("JioFiber", "broadband bill")[0] == "Bills"
    assert classify("Netflix", "subscription")[0] == "Subscriptions"


def test_classify_income_and_transfers():
    assert classify("ACME Corp", "Salary credit")[0] == "Income"
    assert classify("Rahul", "UPI transfer received")[0] == "Transfers"


def test_unknown_defaults_to_other():
    assert classify("Zorblax Industries", None) == ("Other", "default")
    assert classify(None, None) == ("Other", "default")


def test_empty_text_is_other():
    assert classify("", "  ")[0] == "Other"


def test_is_valid_category():
    assert is_valid_category("Food")
    assert not is_valid_category("Snacks")
