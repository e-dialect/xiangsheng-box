"""Optional public cartography configured by the site operator."""

from functools import lru_cache

from django.conf import settings

from config.public_materials import read_material


@lru_cache(maxsize=1)
def administrative_labels():
    data = read_material("atlas-boundaries.geojson", {"features": []})
    labels = []
    for feature in data["features"]:
        properties = feature["properties"]
        if label := properties.get("label"):
            labels.append(
                {
                    "id": feature["id"],
                    "name": properties["name"],
                    "level": properties["level"],
                    "tier": properties["tier"],
                    "longitude": label["longitude"],
                    "latitude": label["latitude"],
                }
            )
    return labels


def atlas_background():
    source = read_material("atlas-background.json", {})
    prefix = settings.BOX_ATLAS_ASSET_BASE_URL.rstrip("/")
    if not prefix:
        return {
            "bounds": None,
            "basemap": {},
            "administrative": {},
            "attribution": "",
            "attribution_url": "",
        }

    basemap = {
        tone: f"{prefix}/{filename}"
        for tone, filename in source.get("basemap", {}).items()
        if tone in {"light", "dark"}
    }
    overlay = source.get("administrative", {})
    administrative = {}
    if overlay:
        administrative = {
            key: f"{prefix}/{overlay[key]}"
            for key in ("light", "dark", "source_url")
            if overlay.get(key)
        }
        administrative.update(
            (key, overlay[key]) for key in ("width", "height") if key in overlay
        )
        administrative["labels"] = administrative_labels()

    return {
        "bounds": source.get("bounds"),
        "basemap": basemap,
        "administrative": administrative,
        "attribution": source.get("attribution", ""),
        "attribution_url": source.get("attribution_url", ""),
    }
