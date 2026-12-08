from app.state import AuthorizedGroups


def test_groups_survive_a_restart(tmp_path):
    path = tmp_path / "data" / "authorized_groups.json"
    groups = AuthorizedGroups(path)
    groups.add(-100123)
    groups.add(-100456)
    groups.discard(-100456)

    after_restart = AuthorizedGroups(path)

    assert -100123 in after_restart
    assert -100456 not in after_restart


def test_starts_empty_without_a_file(tmp_path):
    assert -1 not in AuthorizedGroups(tmp_path / "missing.json")


def test_unreadable_file_does_not_prevent_startup(tmp_path):
    path = tmp_path / "authorized_groups.json"
    path.write_text("{not json")

    groups = AuthorizedGroups(path)
    groups.add(-7)

    assert -7 in AuthorizedGroups(path)
