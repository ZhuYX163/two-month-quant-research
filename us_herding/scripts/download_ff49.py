"""Download and unpack the official Fama/French 49 Industry daily CSV."""

from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
import io


SOURCE_URL = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
    "49_Industry_Portfolios_daily_CSV.zip"
)
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
OUTPUT_PATH = DATA_DIR / "49_Industry_Portfolios_Daily.csv"


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with urlopen(SOURCE_URL, timeout=30) as response:
        archive = ZipFile(io.BytesIO(response.read()))

    csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if len(csv_names) != 1:
        raise RuntimeError(f"Expected one CSV in the archive, found {csv_names}")

    OUTPUT_PATH.write_bytes(archive.read(csv_names[0]))
    print(f"Saved official source data to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

