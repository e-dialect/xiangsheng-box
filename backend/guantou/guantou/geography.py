"""Optional public cartography configured by the site operator."""

from django.conf import settings

from config.public_materials import read_material


def atlas_background():
    source = read_material("atlas-background.json", {})
    prefix = settings.BOX_ATLAS_ASSET_BASE_URL.rstrip("/")
    return {
        "bounds": source.get("bounds") if prefix else None,
        "basemap": (
            {
                tone: f"{prefix}/{filename}"
                for tone, filename in source.get("basemap", {}).items()
                if tone in {"light", "dark"}
            }
            if prefix
            else {}
        ),
        "attribution": source.get("attribution", "") if prefix else "",
        "attribution_url": source.get("attribution_url", "") if prefix else "",
    }
