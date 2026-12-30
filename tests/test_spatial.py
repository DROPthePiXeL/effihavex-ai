"""Unit tests for the future SpatialScene contract and GLB/glTF security bounds."""

import pytest

from custom_components.effihavex_ai.ehx_core.spatial import (
    ModelAssetRef,
    SpatialFloor,
    SpatialObject,
    SpatialRoom,
    SpatialScene,
)


def test_spatial_scene_maps_entities_and_validates_asset_security():
    digest = "a" * 64
    asset = ModelAssetRef("models/house.glb", digest, 1024)
    obj = SpatialObject("inv-1", "Deye Inverter", "inverter", (1.0, 2.0, 1.5), entity_ids=("sensor.pv_power",))
    room = SpatialRoom("utility", "Utility Room", thermal_zone_id="zone_1", area_m2=8.5, objects=(obj,))
    floor = SpatialFloor("ground", "Ground Floor", 0.0, rooms=(room,))
    scene = SpatialScene("home-1", "Reference House", (floor,), model_asset=asset)
    assert scene.mapped_entity_ids() == frozenset({"sensor.pv_power"})

    for bad_path in ("../secret.glb", "https://evil.example/a.glb", "/etc/passwd.glb", "models/script.js"):
        with pytest.raises(ValueError):
            ModelAssetRef(bad_path, digest, 1024)
    with pytest.raises(ValueError):
        ModelAssetRef("models/house.gltf", digest, 1024, allow_external_buffers=True)
