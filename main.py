"""
Primary runtime entrypoint.

Default behavior now favors the productized flow:
1. admin console
2. task worker
3. DB-backed tasks/templates/accounts

Legacy full-account collection is still available, but it must be requested explicitly.
"""

import argparse
import os

from model import collect, setup_logging
from model.config import get_logger

logger = get_logger("collector")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Auto Huili runtime entrypoint")
    parser.add_argument(
        "--legacy-collect",
        action="store_true",
        help="run the legacy one-shot collect flow (DB first, optional Excel fallback)",
    )
    parser.add_argument(
        "--worker-once",
        action="store_true",
        help="run one worker-style collection round through collect() and exit",
    )
    return parser


def main():
    os.system("")
    setup_logging()
    args = build_parser().parse_args()

    if not args.legacy_collect and not args.worker_once:
        logger.info("[entry] main.py no longer serves as the default day-to-day entrypoint")
        logger.info("[entry] use http://127.0.0.1:5004/admin for operations and run_task_worker.py for task execution")
        logger.info("[entry] if you really need the legacy flow, rerun with --legacy-collect")
        return

    mode_label = "legacy-collect" if args.legacy_collect else "worker-once"
    logger.info("[entry] starting %s", mode_label)

    try:
        collect()
        logger.info("[entry] %s completed", mode_label)
    except KeyboardInterrupt:
        logger.info("[entry] %s interrupted by user", mode_label)
    except Exception as exc:
        logger.error("[entry] %s failed: %s", mode_label, exc, exc_info=True)


if __name__ == "__main__":
    main()
