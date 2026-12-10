import argparse
import os
from pathlib import Path

import uvicorn

from civis_brain.settings import load_settings


def main():
    parser = argparse.ArgumentParser(description="Run CIVIS Brain")
    parser.add_argument("--env-file", help="Explicit local environment file, e.g. .env.partner")
    parser.add_argument("--phase2", action="store_true", help="Use the Triplet B partner contract")
    args = parser.parse_args()
    if args.phase2:
        from dotenv import load_dotenv

        if args.env_file:
            env_file = Path(args.env_file).expanduser().resolve(strict=True)
            load_dotenv(env_file)
        uvicorn.run("civis_brain.phase2_app:create_app", factory=True,
                    host=os.getenv("BRAIN_HOST", "127.0.0.1"), port=int(os.getenv("BRAIN_PORT", "8002")))
        return
    if args.env_file:
        os.environ["CIVIS_ENV_FILE"] = str(Path(args.env_file).expanduser().resolve())
    settings = load_settings()
    uvicorn.run("civis_brain.app:create_app", factory=True, host=settings.brain_host,
                port=settings.brain_port)


if __name__ == "__main__":
    main()
