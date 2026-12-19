"""Extract public OSM boundaries and render overlays aligned with puxian_terrain.py."""

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

SOURCE = "https://download.geofabrik.de/asia/china/fujian.html"
ATTRIBUTION = "© OpenStreetMap contributors"
LICENSE = "https://opendatacommons.org/licenses/odbl/1-0/"


def relation_index(path):
    relations = json.loads(path.read_text(encoding="utf-8"))
    index = {}
    for tier, rows in relations.items():
        if tier not in {"city", "district", "neighbor", "town"} or not isinstance(
            rows, dict
        ):
            raise ValueError("Invalid boundary group")
        for key, name in rows.items():
            osm_id = int(key)
            if (
                osm_id <= 0
                or osm_id in index
                or not isinstance(name, str)
                or not name.strip()
            ):
                raise ValueError("Expected unique OSM relation identifiers and names")
            index[osm_id] = (name.strip(), tier)
    if not index:
        raise ValueError("No boundary relations supplied")
    return index


def extract(pbf, index, bounds, dimensions):
    import osmium
    from shapely import force_2d, from_wkb
    from shapely.geometry import LineString, MultiLineString, Point, box

    viewport = box(*bounds)
    factory = osmium.geom.WKBFactory()
    polygons, anchors, coordinates, relations = {}, {}, {}, {}

    class Relations(osmium.SimpleHandler):
        def relation(self, relation):
            if relation.id not in index:
                return
            expected, _ = index[relation.id]
            name = relation.tags.get("name:zh") or relation.tags.get("name")
            if relation.tags.get("boundary") != "administrative" or name != expected:
                raise ValueError(
                    f"Unexpected boundary for OSM relation {relation.id}: {name}"
                )
            members = relation.members
            relations[relation.id] = (
                int(relation.tags["admin_level"]),
                {
                    m.ref
                    for m in members
                    if m.type == "w" and m.role in ("outer", "inner", "")
                },
            )
            anchors[relation.id] = [
                (m.ref, m.role)
                for role in ("label", "admin_centre")
                for m in members
                if m.type == "n" and m.role == role
            ]

    Relations().apply_file(str(pbf))
    missing = index.keys() - relations.keys()
    if missing:
        raise ValueError(f"Missing OSM administrative relations: {sorted(missing)}")
    anchor_ids = {node for entries in anchors.values() for node, _ in entries}
    way_ids = set().union(*(members for _, members in relations.values()))
    ways = {}

    class Geometry(osmium.SimpleHandler):
        def node(self, node):
            if node.id in anchor_ids:
                coordinates[node.id] = Point(node.location.lon, node.location.lat)

        def way(self, way):
            if way.id not in way_ids:
                return
            if len(way.nodes) < 2 or not all(n.location.valid() for n in way.nodes):
                return
            ways[way.id] = LineString([(n.lon, n.lat) for n in way.nodes])

        def area(self, area):
            osm_id = area.orig_id()
            if area.from_way() or osm_id not in index:
                return
            shape = force_2d(from_wkb(factory.create_multipolygon(area)))
            if not shape.is_empty and shape.is_valid:
                polygons[osm_id] = shape

    Geometry().apply_file(str(pbf), locations=True, idx="flex_mem")

    features = []
    for osm_id, (name, tier) in index.items():
        level, members = relations[osm_id]
        polygon = polygons.get(osm_id)
        missing_ways = sorted(members - ways.keys())
        if polygon is not None:
            boundary = polygon.boundary
            visible = polygon.intersection(viewport)
        else:
            # A regional extract clips away some offshore member ways.
            # Render only present OSM ways without joining the gap.
            boundary = MultiLineString(
                [ways[i] for i in sorted(members.intersection(ways))]
            )
            visible = viewport
        # Clip the boundary lines themselves. Polygon clipping would add
        # artificial administrative boundaries along the atlas viewport.
        line = boundary.intersection(viewport).simplify(0.00021, preserve_topology=True)
        segments = [
            [(round(x, 6), round(y, 6)) for x, y in part.coords]
            for part in line_parts(line)
        ]
        if not segments:
            continue
        label = None
        for reference, role in anchors.get(osm_id, ()):
            candidate = coordinates.get(reference)
            if candidate and visible.covers(candidate):
                label = label_values(candidate, role, reference)
                break
        if label is None and polygon is not None and not visible.is_empty:
            label = label_values(visible.representative_point(), "interior", None)
        features.append(
            {
                "type": "Feature",
                "id": f"r{osm_id}",
                "properties": {
                    "name": name,
                    "level": level,
                    "tier": tier,
                    "osm_relation": osm_id,
                    "missing_ways": missing_ways,
                    "label": label,
                },
                "geometry": {"type": "MultiLineString", "coordinates": segments},
            }
        )
    with osmium.io.Reader(str(pbf)) as reader:
        snapshot = reader.header().get("osmosis_replication_timestamp")
    with pbf.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "type": "FeatureCollection",
        "bbox": list(bounds),
        "image_size": list(dimensions),
        "attribution": ATTRIBUTION,
        "source": SOURCE,
        "license": LICENSE,
        "snapshot": snapshot,
        "pbf_sha256": checksum,
        "features": features,
    }


def line_parts(shape):
    if shape.geom_type == "LineString" and not shape.is_empty:
        yield shape
    elif shape.geom_type in {"MultiLineString", "GeometryCollection"}:
        for part in shape.geoms:
            yield from line_parts(part)


def label_values(point, role, node):
    return {
        "longitude": round(point.x, 6),
        "latitude": round(point.y, 6),
        "role": role,
        "osm_node": node,
    }


def render(data, destination):
    bounds = data["bbox"]
    dimensions = tuple(data["image_size"])
    if not (bounds[0] < bounds[2] and bounds[1] < bounds[3]) or not all(
        type(n) is int and 1 < n <= 4096 for n in dimensions
    ):
        raise ValueError("Invalid bounds or image dimensions")
    width, height = dimensions
    west, south, east, north = bounds
    scale = 3
    palettes = {
        "light": {
            "town": ((74, 68, 58, 155), 0.95),
            "neighbor": ((85, 69, 62, 130), 1.1),
            "district": ((76, 45, 51, 220), 1.7),
            "city": ((119, 47, 44, 245), 2.35),
        },
        "dark": {
            "town": ((205, 215, 208, 145), 0.95),
            "neighbor": ((216, 208, 187, 140), 1.1),
            "district": ((252, 232, 194, 220), 1.7),
            "city": ((249, 171, 135, 245), 2.35),
        },
    }
    for tone, palette in palettes.items():
        canvas = Image.new("RGBA", (width * scale, height * scale))
        draw = ImageDraw.Draw(canvas)
        for tier, (color, stroke) in palette.items():
            for feature in data["features"]:
                if feature["properties"]["tier"] != tier:
                    continue
                for path in feature["geometry"]["coordinates"]:
                    pixels = [
                        (
                            round((lon - west) * (width - 1) * scale / (east - west)),
                            round(
                                (north - lat) * (height - 1) * scale / (north - south)
                            ),
                        )
                        for lon, lat in path
                    ]
                    draw.line(
                        pixels, fill=color, width=round(stroke * scale), joint="curve"
                    )
        canvas.resize(dimensions, Image.Resampling.LANCZOS).save(
            destination / f"puxian-boundaries-{tone}.png", optimize=True
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    input_mode = parser.add_mutually_exclusive_group(required=True)
    input_mode.add_argument("--pbf", type=Path, help="Geofabrik Fujian extract")
    input_mode.add_argument(
        "--geometry", type=Path, help="Regenerate PNGs from the public GeoJSON"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--relations", type=Path, help="JSON groups of relation IDs and labels"
    )
    parser.add_argument(
        "--bounds", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH")
    )
    parser.add_argument("--size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"))
    args = parser.parse_args()
    if args.pbf and not (args.relations and args.bounds and args.size):
        parser.error(
            "--pbf requires --relations, --bounds and --size matching the terrain"
        )
    data = (
        extract(args.pbf, relation_index(args.relations), args.bounds, args.size)
        if args.pbf
        else json.loads(args.geometry.read_text(encoding="utf-8"))
    )
    args.output.mkdir(parents=True, exist_ok=True)
    if args.pbf:
        (args.output / "atlas-boundaries.geojson").write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    render(data, args.output)
    print(
        f"{len(data['features'])} boundary relations · {data['snapshot']} · {data['image_size']}"
    )


if __name__ == "__main__":
    main()
