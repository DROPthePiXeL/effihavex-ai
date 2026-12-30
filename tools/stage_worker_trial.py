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

VERSION = "0.11.0-alpha.11"
STAGE = ROOT / "dist" / "worker-trial" / VERSION
ARCHIVE = f"effihavex-worker-{ENGINE_VERSION}-pc-{VERSION}.zip"
GUIDE = """# EffiHavex AI · opcjonalny worker PC · 0.11.0-alpha.11

Wersja próbna L0. Worker nie steruje urządzeniami. To odrębny proces Pythona na komputerze.
Do odczytu danych w HA nie jest wymagany. Archiwum nie jest aplikacją Supervisor.
Potrzebujesz Pythona 3.12+ i polecenia openssl przy tworzeniu pary. Zwykłe podsumowanie
nie wymaga SciPy, sterowników GPU ani instalowania bibliotek w HAOS.

1. Rozpakuj ZIP na PC. Otwórz terminal w katalogu zawierającym worker_private.py.
2. Przygotuj na PC nową prywatną ścieżkę poza repozytorium i katalogami synchronizowanymi.
   Zadbaj o uprawnienia wyłącznie dla swojego konta, zwłaszcza w systemie Windows.
3. Uruchom polecenie po zastąpieniu parametrów własnym prywatnym IPv4 komputera i ścieżką.
   Adres 127.0.0.1 nadaje się wyłącznie do testu w tym samym środowisku sieciowym.

    python -B worker_private.py pair --worker-ip ADRES_PC --output KATALOG

Powstaną dwa prywatne podkatalogi. Pliki w pc zostają na komputerze. Do prywatnego katalogu
konfiguracji HA, poza www i innymi folderami publicznymi, przenieś poufnym kanałem wyłącznie
pliki z core. W ustawieniach integracji podaj adres https://ADRES_PC:8765, wartość worker.token
oraz ścieżki widoczne w Core do ca.pem, client.pem i client.key. Zachowaj poufność obu zestawów.
Nie dołączaj ich do zgłoszeń. Nie przekierowuj portu na routerze. W zaporze zezwól tylko na
ruch z adresu HA. Użyj oddzielnego zestawu dla każdego połączenia.

    python -B worker_private.py serve --pc KATALOG/pc

Proces pracuje na pierwszym planie. Zatrzymaj go Ctrl+C. W trybie sieciowym obsługuje wyłącznie
podsumowanie zminimalizowanej serii danych. Lokalne zadania testowe wykraczające poza ten zakres
nie są dostępne przez mTLS. Sprawdź stan i wynik ręcznego zadania w integracji.

Certyfikaty końcowe są ważne 90 dni. Przy zmianie adresu, wygaśnięciu lub podejrzeniu ujawnienia
klucza zatrzymaj proces, odłącz integrację, wygeneruj nową parę w innym katalogu i wymień oba
zestawy. Nie uruchamiaj ponownie procesu ze starymi danymi. Kopie zapasowe zawierające parę
chroń tak samo jak oryginały. Proces nie włącza autostartu i nie zmienia zapory.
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
