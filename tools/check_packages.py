"""Check the generated archives from their own isolated extraction directories."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
from shutil import copyfile
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from ehx_worker import ENGINE_VERSION
from tools.check_app_manifest import verify_manifest
from tools.package_dev import APP_SLUG, ROOT, checksums, encoded_json, release_plan, version_file_names


def verify_archive(path: Path, destination: Path, expected: dict[str, bytes]) -> int:
    with ZipFile(path) as archive:
        members = archive.infolist()
        names = {member.filename for member in members}
        if len(members) != len({name.casefold() for name in names}):
            raise ValueError(f"{path.name} contains duplicate or case-colliding members")
        if names != expected.keys():
            missing = ", ".join(sorted(expected.keys() - names))
            extra = ", ".join(sorted(names - expected.keys()))
            raise ValueError(f"{path.name} has an unexpected layout (missing {missing!r}, extra {extra!r})")
        for member in members:
            contents = expected[member.filename]
            relative = PurePosixPath(member.filename)
            if (
                relative.is_absolute() or ".." in relative.parts or relative.as_posix() != member.filename
                or "\\" in member.filename or ":" in member.filename
                or member.create_system != 3 or not stat.S_ISREG(member.external_attr >> 16)
                or member.file_size != len(contents) or archive.read(member) != contents
            ):
                raise ValueError(f"{path.name} contains a stale or unsafe member: {member.filename}")
        archive.extractall(destination)
        return len(members)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home-assistant", action="store_true", help="Run the real HA suite from the integration archive")
    args = parser.parse_args()
    files, release = release_plan()
    dist = ROOT / "dist"
    metadata, checksum_name = version_file_names(release["product_version"])
    if (dist / metadata).read_bytes() != encoded_json({**release, "archives": sorted(files)}):
        raise ValueError("The release manifest has changed since the archives were built")
    if (dist / checksum_name).read_bytes() != checksums(dist, [*files, metadata]).encode("ascii"):
        raise ValueError("An archive or release manifest failed SHA-256 verification")
    environment = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    environment["PYTHONNOUSERSITE"] = "1"
    with TemporaryDirectory() as temp:
        extracted = Path(temp)
        for name, entries in files.items():
            package = dist / name
            destination = extracted / package.stem
            count = verify_archive(package, destination, entries)
            print(f"{package.name} {count} files SHA-256 {sha256(package.read_bytes()).hexdigest()}", flush=True)
            if name.endswith("-haos-app.zip"):
                app = destination / APP_SLUG
                verify_manifest(json.loads((app / "config.json").read_bytes()))
                check_engine(app, environment)
            if name.endswith("-lan-source.zip"):
                check_engine(destination, environment)
            if args.home_assistant and name.endswith("-ha-integration.zip"):
                check_home_assistant(destination, environment)


def check_engine(directory: Path, environment: dict[str, str]) -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-m", "ehx_worker", "--version"],
        cwd=directory, env=environment, check=True, capture_output=True, text=True,
    )
    if not result.stdout.startswith(f"EffiHavex AI Engine {ENGINE_VERSION} ("):
        raise ValueError("The packaged engine version and its declared metadata disagree")
    print(result.stdout.strip(), flush=True)


def check_home_assistant(directory: Path, environment: dict[str, str]) -> None:
    tests = directory / "tests"
    tests.mkdir()
    ha_tests = sorted((ROOT / "tests").glob("test_ha_*.py"))
    for test_file in ha_tests:
        copyfile(test_file, tests / test_file.name)
    subprocess.run(
        [
            sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-p", "no:respx",
            "-o", "asyncio_mode=auto", "-o", "asyncio_default_fixture_loop_scope=function",
            "-q", "--tb=short", *(f"tests/{path.name}" for path in ha_tests),
        ],
        cwd=directory, env=environment, check=True,
    )


if __name__ == "__main__":
    main()
