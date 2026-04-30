import os
import time

from model import setup_logging
from model.collector import collect_queued_tasks
from model.config import get_logger

logger = get_logger("worker")


def main():
    os.system("")
    setup_logging()

    poll_interval = max(int(os.getenv("TASK_WORKER_POLL_INTERVAL", "5")), 1)
    batch_limit = max(int(os.getenv("TASK_WORKER_BATCH_LIMIT", "1")), 1)

    logger.info("[worker] task worker started")
    logger.info("[worker] poll interval: %ss", poll_interval)
    logger.info("[worker] batch limit: %s", batch_limit)

    while True:
        try:
            handled = collect_queued_tasks(limit=batch_limit)
            if handled:
                logger.info("[worker] handled %d queued tasks in this round", handled)
                continue
            time.sleep(poll_interval)
        except KeyboardInterrupt:
            logger.info("[worker] task worker stopped by user")
            break
        except Exception as exc:
            logger.error("[worker] task worker loop failed: %s", exc, exc_info=True)
            time.sleep(poll_interval)


if __name__ == "__main__":
    main()
