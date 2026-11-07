from factory.reports.base import run_report


def run(channel_id: str, send: bool = False, **kw):
    return run_report(channel_id, "yearly", send=send, **kw)
