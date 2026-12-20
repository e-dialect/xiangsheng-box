"""Optional release materials provisioned by the site operator."""

import json
import os
from pathlib import Path


def material_path(name):
    directory = os.environ.get("BOX_PUBLIC_MATERIALS_DIR")
    return Path(directory) / name if directory else None


def read_material(name, default):
    path = material_path(name)
    if path is None:
        return default
    try:
        with path.open(encoding="utf-8") as source:
            return json.load(source)
    except FileNotFoundError:
        return default
