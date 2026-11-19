"""Create a PostgreSQL custom archive using the running container's tools.

Example: python scripts/backup_postgres.py --output ../.verification/backups/local.dump
Run from simulated-services; no host PostgreSQL installation is needed.
"""
import argparse
from pathlib import Path
import subprocess
import uuid


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def backup(output: Path, container: str | None = None):
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidentally replacing an existing backup.
    with output.open("xb"):
        pass
    temporary = f"/tmp/incident-backup-{uuid.uuid4().hex}.dump"
    try:
        if container is None:
            container = run("docker", "compose", "--profile", "persistence", "ps", "-q", "postgres")
            if not container:
                raise RuntimeError("Start the PostgreSQL persistence service first")
        run("docker", "exec", container, "sh", "-c",
            'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-acl -f "$1"',
            "sh", temporary)
        run("docker", "cp", f"{container}:{temporary}", str(output))
        if output.stat().st_size == 0:
            raise RuntimeError("Backup archive is empty")
    except Exception:
        output.unlink(missing_ok=True)
        raise
    finally:
        if container:
            subprocess.run(["docker", "exec", container, "rm", "-f", temporary],
                           capture_output=True, check=False)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--container", help="Optional explicit PostgreSQL container")
    args = parser.parse_args()
    print(f"Backup saved: {backup(args.output, args.container)}")
