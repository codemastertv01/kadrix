import threading


def test_first_open_from_many_threads():
    from factory.db import get_engine, kv_set

    get_engine.cache_clear()
    errors, gate = [], threading.Barrier(8)

    def go(i):
        gate.wait()
        try:
            kv_set(f"k{i}", "1")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == []
