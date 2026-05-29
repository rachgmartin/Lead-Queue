from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.services.sponsor_scanner.csv_io import read_creators_csv, write_findings_csv
from app.services.sponsor_scanner.scanner import scan_creators


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run Sponsor Signal Scanner against a creator CSV.")
    parser.add_argument("--input", default="data/target_shows.csv", help="Input target creator/show CSV path.")
    parser.add_argument("--output", default=None, help="Output findings CSV path.")
    args = parser.parse_args()

    output = args.output or str(Path(settings.sponsor_scanner_output_dir) / "sponsor_signal_findings.csv")
    creators = read_creators_csv(args.input)
    findings = await scan_creators(creators)
    write_findings_csv(findings, output)
    print(f"Scanned {len(creators)} creators/shows and wrote {len(findings)} sponsor findings to {output}.")


if __name__ == "__main__":
    asyncio.run(main())
