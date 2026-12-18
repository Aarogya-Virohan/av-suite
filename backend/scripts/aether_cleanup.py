"""Run from a scheduler to apply approved Aether retention cleanup."""

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.aether_runtime import cleanup_expired


async def main() -> None:
    counts = await cleanup_expired()
    print("Aether cleanup completed:", counts)


if __name__ == "__main__":
    asyncio.run(main())
