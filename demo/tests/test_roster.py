from teamplan.roster import drop_inactive


def test_inactive_member_is_removed():
    team = [{"name": "Ana", "active": True}, {"name": "Ben", "active": False}, {"name": "Cy", "active": True}]
    assert [m["name"] for m in drop_inactive(team)] == ["Ana", "Cy"]
