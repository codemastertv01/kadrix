from factory.logging import setup_logging


def test_secrets_redacted(tmp_path):
    f = tmp_path / "x.log"
    log = setup_logging(str(f), ["SUPERSECRET"])
    log.info("token=SUPERSECRET ok")
    for h in log.handlers:
        h.flush()
    text = f.read_text()
    assert "SUPERSECRET" not in text and "***" in text
