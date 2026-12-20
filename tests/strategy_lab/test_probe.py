from scripts.strategy_lab_probe import final_values, differences


def test_last_readable_edit():
    rows = [("max", 24.0, 0.9), ("max", 22.0, 0.92)]
    assert final_values(rows) == {"max": 0.9}


def test_missing_and_wrong():
    assert differences({"hold": 0.05}, {"hold": 0.2, "min": 0.1}) == ["hold", "min"]
    assert differences({"min": 0.10}, {"min": 0.1}) == []


def test_ambiguous_latest_observation_is_omitted():
    rows = [
        ("max", 24.0, 0.90),
        ("max", 24.0, 0.92),
        ("min", 22.0, 0.10),
    ]
    assert final_values(rows) == {"min": 0.1}


def test_unreadable_value_is_omitted_and_surfaces_as_missing():
    rows = [("hold", 22.0, float("nan"))]
    assert final_values(rows) == {}
    assert differences({}, {"hold": 0.2}) == ["hold"]
