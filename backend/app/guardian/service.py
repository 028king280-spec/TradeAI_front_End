"""Standalone local background Guardian AI service (browser-independent, single-instance lock)."""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from typing import Optional

from app.core.logging import logger
from app.guardian.supervisor import GuardianSupervisor

DEFAULT_LOCK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "guardian_service.lock",
)


class SingleInstanceGuard:
    """Prevents duplicate Guardian supervisor processes using an OS file lock."""

    def __init__(self, lock_path: str = DEFAULT_LOCK_PATH) -> None:
        self.lock_path = lock_path
        self._fp = None

    def acquire(self) -> bool:
        os.makedirs(os.path.dirname(os.path.abspath(self.lock_path)), exist_ok=True)
        self._fp = open(self.lock_path, "a+")
        try:
            if sys.platform == "win32":
                import msvcrt
                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fp.seek(0)
            self._fp.truncate()
            self._fp.write(str(os.getpid()))
            self._fp.flush()
            return True
        except OSError:
            self._fp.close()
            self._fp = None
            return False

    def release(self) -> None:
        if self._fp is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._fp.close()
            self._fp = None


async def run_guardian_loop(
    interval_seconds: int = 180,
    once: bool = False,
    lock_path: str = DEFAULT_LOCK_PATH,
    db_path: Optional[str] = None,
) -> int:
    guard = SingleInstanceGuard(lock_path=lock_path)
    if not guard.acquire():
        logger.warning("[GuardianService] Another Guardian instance is already running. Exiting duplicate.")
        return 2

    supervisor = GuardianSupervisor(db_path=db_path)
    logger.info(f"[GuardianService] Started (pid={os.getpid()}, interval={interval_seconds}s, once={once}).")
    try:
        while True:
            try:
                res = await supervisor.run_audit_cycle(include_constituents=True)
                logger.info(
                    f"[GuardianService] Cycle {res['cycleId']} completed in {res['latencyMs']}ms "
                    f"(health={res['health']['overallStatus']})."
                )
            except Exception as e:
                logger.error(f"[GuardianService] Audit cycle error: {e}", exc_info=True)
            if once:
                break
            await asyncio.sleep(max(15, interval_seconds))
    finally:
        guard.release()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="AIVOLVE Guardian AI Standalone Local Service")
    parser.add_argument("--interval", type=int, default=180, help="Audit interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run one audit cycle and exit")
    args = parser.parse_args()
    code = asyncio.run(run_guardian_loop(interval_seconds=args.interval, once=args.once))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
