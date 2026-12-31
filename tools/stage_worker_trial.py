"""Build the optional offline PC distribution. Never touch historical releases."""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from tools.package_dev import DOMAIN, ENGINE_VERSION, archive, include

VERSION = "0.11.0-alpha.12"
STAGE = ROOT / "dist" / "worker-trial" / VERSION
ARCHIVE = f"effihavex-worker-{ENGINE_VERSION}-pc-{VERSION}-r3.zip"
GUIDE = """# EffiHavex AI · opcjonalny worker PC · 0.11.0-alpha.12 r3

Wersja próbna L0. Worker nie steruje urządzeniami. To odrębny proces Pythona na komputerze.
Do odczytu danych w HA nie jest wymagany. Archiwum nie jest aplikacją Supervisor.
Potrzebujesz Pythona 3.12+ i polecenia openssl przy tworzeniu pary.

Nowości w r3 (z zachowaniem zgodności z r2):
- `dataset_summary` obsługuje zarówno pojedynczą dobę (wczoraj), jak i statystykę wielodniową (7 lub 30 zamkniętych dób).
- `remote_import_forecast` (nowa, wersjonowana funkcja w zakresie mTLS) oblicza prognozę poboru z sieci na następną dobę wyłącznie na podstawie zminimalizowanego szeregu liczb dobowych (`day_offset`, `weekday`, `kWh` — bez nazw encji, dat kalendarzowych, tokenów HA).
- Starszy worker r2 pozostaje obsługiwany dla `dataset_summary`, a przy próbie `remote_import_forecast` integracja odmawia wysłania danych przed transferem i wskazuje obliczenie lokalne lub aktualizację.

1. Rozpakuj ZIP na PC. Otwórz terminal w katalogu zawierającym worker_private.py.
2. Przygotuj na PC nową prywatną ścieżkę poza repozytorium i katalogami synchronizowanymi.
3. Uruchom polecenie po zastąpieniu parametrów własnym prywatnym IPv4 komputera i ścieżką.
   Adres 127.0.0.1 nadaje się wyłącznie do testu w tym samym środowisku sieciowym.

    python -B worker_private.py pair --worker-ip ADRES_PC --output "KATALOG"

W Windows bez openssl w PATH możesz utworzyć parę przez zainstalowane Ubuntu w WSL
z Pythonem 3.12+ i openssl:

    wsl -d Ubuntu --exec python3 -B worker_private.py pair --worker-ip ADRES_PC --output "KATALOG_W_WSL"

Do prywatnego katalogu konfiguracji HA, poza www i innymi folderami publicznymi, przenieś
poufnym kanałem wyłącznie pliki z core. W ustawieniach integracji podaj adres https://ADRES_PC:8765,
wartość worker.token oraz ścieżki widoczne w Core do ca.pem, client.pem i client.key.

    python -I -S -B worker_private.py serve --pc "KATALOG/pc"

Proces pracuje na pierwszym planie. Zatrzymaj go Ctrl+C. W trybie sieciowym mTLS obsługuje wyłącznie
`dataset_summary` i `remote_import_forecast`.
"""


def stage(destination: Path = STAGE) -> Path:
    entries = {
        **include(DOMAIN, "ehx_core/*.py", {".py"}),
        **include(Path("ehx_worker"), "*.py", {".py"}),
        "worker_private.py": (ROOT / "tools/observer_worker_tls.py").read_bytes(),
        "START_PC_PL.md": GUIDE.encode(),
    }
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / ARCHIVE
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        candidate = Path(tmp) / ARCHIVE
        archive(candidate, entries)
        with ZipFile(candidate) as zipped:
            if (zipped.testzip() is not None or len(zipped.namelist()) != len(entries)
                    or any(zipped.read(name) != data for name, data in entries.items())):
                raise RuntimeError("PC worker archive failed its source verification")
        for name, data in entries.items():
            if name.endswith(".py"):
                compile(data, name, "exec")
        blob = candidate.read_bytes()
        digest = sha256(blob).hexdigest()
        checksum = f"{digest}  {ARCHIVE}\n".encode("ascii")
        files = [(target, blob), (target.with_suffix(".sha256"), checksum)]
        for path, data in files:
            if path.exists() and path.read_bytes() != data:
                raise FileExistsError("Use a new empty --output directory for changed files")
        for path, data in files:
            if not path.exists():
                with path.open("xb") as file:
                    file.write(data)
    print(f"{target.name}  SHA256 {digest}  {len(entries)} files")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=STAGE)
    stage(parser.parse_args().output)
