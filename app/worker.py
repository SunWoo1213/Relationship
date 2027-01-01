from __future__ import annotations

import json
import logging
import logging.config
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.db.session import session_scope
from app.jobs import store, work
from app.observability import APP_DIR
from app.outside import Sessions

POLL_SECONDS = 1.0
UPKEEP_SECONDS = 10.0
THREADS = 4

logger = logging.getLogger("app.worker")


def _upkeep(sessions: Sessions) -> None:
    with sessions() as session:
        store.beat(session)
        store.delete_old_done(session)
    store.take_back_expired(sessions)


def loop(stop: threading.Event, sessions: Sessions = session_scope) -> None:
    free_hands = threading.Semaphore(THREADS)

    def run(job: store.ClaimedJob) -> None:
        try:
            work.run(job, sessions)
        except Exception:
            logger.exception("job_crashed", extra={"fields": {"job_id": job.id, "attempt": job.attempt}})
        finally:
            free_hands.release()

    next_upkeep = time.monotonic()
    with ThreadPoolExecutor(THREADS) as pool:
        while not stop.is_set():
            if time.monotonic() >= next_upkeep:
                _upkeep(sessions)
                next_upkeep = time.monotonic() + UPKEEP_SECONDS
            if not free_hands.acquire(timeout=POLL_SECONDS):
                continue
            with sessions() as session:
                job = store.claim(session)
            if job is None:
                free_hands.release()
                stop.wait(POLL_SECONDS)
            else:
                pool.submit(run, job)


def main() -> None:
    logging.config.dictConfig(json.loads((APP_DIR / "log_config.json").read_text(encoding="utf-8")))
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    logger.info("worker_started")
    try:
        loop(stop)
    except Exception:
        logger.exception("worker_crashed")
        sys.exit(1)
    logger.info("worker_stopped")


if __name__ == "__main__":
    main()
