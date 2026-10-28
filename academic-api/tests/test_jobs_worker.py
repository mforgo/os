import threading

from app.jobs import worker


def test_worker_fails_without_a_scheduler(monkeypatch, tmp_path):
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ACADEMIC_API_ENABLE_SCHEDULER", "0")
    assert worker.main(stop=threading.Event()) == 1


def test_worker_starts_the_scheduler_and_stops_cleanly(monkeypatch, tmp_path):
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ACADEMIC_API_ENABLE_SCHEDULER", "1")
    stop = threading.Event()
    stop.set()
    assert worker.main(stop=stop) == 0


def test_worker_installs_termination_handlers(monkeypatch, tmp_path):
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ACADEMIC_API_ENABLE_SCHEDULER", "1")
    stop = threading.Event()
    installed: list[int] = []
    monkeypatch.setattr(
        worker.signal,
        "signal",
        lambda signum, handler: installed.append(signum),
    )
    stop.set()
    assert worker.main(stop=stop) == 0
    assert worker.signal.SIGTERM in installed
    assert worker.signal.SIGINT in installed
