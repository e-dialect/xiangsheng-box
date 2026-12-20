"""Build the public relief from operator-supplied numeric elevation grids.

Supply the Mapzen Skadi HGT tiles that cover the requested NE-quadrant extent.
Run with a cartography environment containing numpy, scipy and Pillow.
"""

import argparse
import gzip
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage


def terrain(folder, bounds):
    width = 1400
    west, south, east, north = bounds
    height = round(
        width
        * (north - south)
        / ((east - west) * np.cos(np.radians((north + south) / 2)))
    )
    y = np.linspace(north, south, height)
    x = np.linspace(west, east, width)
    elevations = np.zeros((height, width), dtype=np.float32)
    for lat in range(int(south), int(north) + 1):
        for lon in range(int(west), int(east) + 1):
            with gzip.open(folder / f"N{lat}E{lon}.hgt.gz", "rb") as stream:
                grid = np.frombuffer(stream.read(), dtype=">i2").reshape((3601, 3601))
            iy, ix = (y >= lat) & (y < lat + 1), (x >= lon) & (x < lon + 1)
            positions = np.meshgrid(
                3600 * (lat + 1 - y[iy]), 3600 * (x[ix] - lon), indexing="ij"
            )
            elevations[np.ix_(iy, ix)] = ndimage.map_coordinates(
                grid.astype(np.float32), positions, order=1
            )
    return elevations


def palette(z, dark):
    sea = ndimage.binary_propagation(
        np.pad(np.ones((1, 1), dtype=bool), ((z.shape[0] - 1, 0), (z.shape[1] - 1, 0))),
        mask=z <= 0.15,
    )
    shoreline = ndimage.binary_dilation(sea) & ~sea
    land = ndimage.gaussian_filter(np.maximum(z, 0), 1.6)
    dy, dx = np.gradient(land)
    relief = np.tanh((dy + dx * 0.8) / 34) * (14 if dark else 19)
    heights = np.array([0, 60, 300, 650, 1150, 1700])
    colors = (
        [
            (41, 52, 56),
            (38, 55, 56),
            (38, 62, 61),
            (47, 69, 67),
            (61, 76, 70),
            (72, 83, 74),
        ]
        if dark
        else [
            (248, 246, 232),
            (232, 239, 218),
            (211, 228, 205),
            (193, 211, 188),
            (211, 214, 190),
            (228, 222, 201),
        ]
    )
    pixels = np.stack(
        [np.interp(land, heights, channel) + relief for channel in zip(*colors)],
        axis=-1,
    )
    distance = ndimage.distance_transform_edt(sea)
    depth = np.minimum(distance / 175, 1)[:, :, None]
    shallow, deep = (
        ([26, 48, 62], [18, 32, 49]) if dark else ([195, 226, 235], [171, 211, 225])
    )
    pixels[sea] = (np.array(shallow) + (np.array(deep) - shallow) * depth)[sea]
    pixels[shoreline] = [78, 112, 114] if dark else [131, 181, 182]
    return Image.fromarray(pixels.clip(0, 255).astype(np.uint8)).quantize(
        colors=112,
        dither=Image.Dither.NONE,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("grids", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--bounds", required=True, nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    args = parser.parse_args()
    west, south, east, north = args.bounds
    if not (0 <= west < east <= 180 and 0 <= south < north < 90):
        parser.error("Expected increasing east/north bounds for this tile reader")
    values = terrain(args.grids, args.bounds)
    for tone in ("light", "dark"):
        palette(values, tone == "dark").save(
            args.destination / f"puxian-{tone}.png", optimize=True
        )


if __name__ == "__main__":
    main()
