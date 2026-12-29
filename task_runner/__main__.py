"""CLI: `python3 -m task_runner [--once]`."""

import argparse
import logging

from task_runner.config import DEFAULT_CONFIG, build_scheduler


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="task_runner", description="Run scheduled tasks with per-user quotas."
    )
    parser.add_argument("--once", action="store_true", help="run one tick, then exit")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    scheduler = build_scheduler(DEFAULT_CONFIG)
    try:
        if args.once:
            scheduler.tick()
        else:
            scheduler.run_forever()
    except KeyboardInterrupt:
        pass  # Ctrl+C adalah cara normal menghentikan scheduler.


if __name__ == "__main__":
    main()
