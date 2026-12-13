"""Verify that the CPU HA OS app requests only its own app configuration."""

import json

from tools.package_dev import app_manifest


_DENIED = {"homeassistant_api", "hassio_api", "auth_api", "docker_api", "host_network"}
_ALLOWED = _DENIED | {
    "name", "version", "slug", "description", "arch", "stage", "init", "startup", "boot",
    "apparmor", "map", "options", "schema",
}


def verify_manifest(manifest: object) -> None:
    if type(manifest) is not dict or set(manifest) - _ALLOWED:
        raise ValueError("the HA OS CPU app uses an unsupported manifest privilege or field")
    if any(manifest.get(field) is not False for field in _DENIED):
        raise ValueError("Home Assistant/Supervisor/Docker APIs and host networking must be false")
    if manifest.get("apparmor", True) is not True:
        raise ValueError("The CPU app requires AppArmor protection")
    mounts = manifest.get("map")
    if (type(mounts) is not list or len(mounts) != 1 or type(mounts[0]) is not dict
            or set(mounts[0]) != {"type", "read_only"} or mounts[0]["type"] != "app_config"
            or mounts[0]["read_only"] is not True):
        raise ValueError("only a read-only app configuration mount is allowed")


def main() -> None:
    manifest = app_manifest()
    verify_manifest(manifest)
    print(json.dumps({key: manifest[key] for key in ("slug", "version", "arch", "stage")}, sort_keys=True))
    print("HA OS CPU app manifest uses only its read-only app config and denied API flags.")


if __name__ == "__main__":
    main()
