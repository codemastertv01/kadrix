from factory.settings import Settings


def test_dry_run_default_true():
    assert Settings(_env_file=None).dry_run is True


def test_secret_values_only_nonempty():
    s = Settings(_env_file=None, gemini_api_key="abc", fernet_key="")
    assert s.secret_values == ["abc"]
