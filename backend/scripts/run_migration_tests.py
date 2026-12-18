import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def main() -> int:
    environment = os.environ.copy()
    environment["CORVUS_RUN_POSTGRES_MIGRATION_TESTS"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-m",
            "integration",
            "tests/test_muscle_group_migration_postgres.py",
            "-p",
            "no:cacheprovider",
        ],
        cwd=BACKEND_DIR,
        env=environment,
        check=False,
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
