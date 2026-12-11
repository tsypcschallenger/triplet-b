"""How many people live in the window: the JRC's GHSL population grid (GHS-POP R2023A, 2020, 100 m cells).

The grid is one global GeoTIFF on the JRC's public S3 bucket (about 5.6 GB, tiled), read by window over HTTP,
so only the few cells under the city's window are fetched. Its cells are in World Mollweide (an equal-area
projection) and hold persons per cell, so a cell's share of the window is the share of its people. The sum
is residents by night, not who is on the streets by day, and 100 m cells are rough at a window's edge.

Data: Schiavina M., Freire S., Carioli A., MacManus K. (2023), GHS-POP R2023A, European Commission, Joint
Research Centre (JRC), doi:10.2905/2FF68A52-5B5B-4A22-8F40-C41DA8332CFE. CC BY 4.0.
"""
from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import transform

from twin.citygen.fetch.common import FetchError
from twin.citygen.types import Area, RawPopulation

URL = "https://jrc-ghsl.s3.amazonaws.com/ghs-pop/r2023a/54009/100m/2020/GHS_POP_E2020_GLOBE_R2023A_54009_100_V1_0.tif"
GRID_CRS = "ESRI:54009"
YEAR = 2020
SOURCE = "GHS-POP R2023A"
ATTRIBUTION = "European Commission, Joint Research Centre, GHS-POP R2023A (CC BY 4.0)"
DENSIFY_M = 20.0                # window edges get a point this often, so the projection bends them as it should


def window_total(values: np.ndarray, origin: tuple[float, float], cell: float, window: Polygon) -> tuple[float, int]:
    """The people of a grid block that lie inside `window` (grid coordinates), and how many cells touch it.

    `values` is the block in rows from the top: its top-left corner is `origin` and every cell is `cell` square.
    A cell cut by the window's edge counts for the share of it inside. Cells with no data (negative) count zero."""
    rows, cols = values.shape
    total = 0.0
    touched = 0
    for r in range(rows):
        for c in range(cols):
            x0 = origin[0] + c * cell
            y1 = origin[1] - r * cell
            square = shapely.box(x0, y1 - cell, x0 + cell, y1)
            share = window.intersection(square).area / (cell * cell)
            if share <= 0:
                continue
            touched += 1
            if values[r, c] > 0:
                total += float(values[r, c]) * share
    return total, touched


def window_in_grid(area: Area) -> Polygon:
    """The area's window in the grid's projection."""
    from pyproj import Transformer  # noqa: PLC0415

    ring = shapely.segmentize(Polygon(area.window), DENSIFY_M)
    lonlat = transform(lambda x, y: tuple(zip(*(area.to_lonlat(a, b) for a, b in zip(x, y)))), ring)
    to_grid = Transformer.from_crs(4326, GRID_CRS, always_xy=True).transform
    return transform(to_grid, lonlat)


def population(area: Area) -> RawPopulation:
    """The residents of the area's window. Raises FetchError when the grid cannot be read."""
    import rasterio  # noqa: PLC0415 (the `city` group: only the city builder needs it)
    from rasterio.windows import from_bounds  # noqa: PLC0415

    window = window_in_grid(area)
    minx, miny, maxx, maxy = window.bounds
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                          GDAL_HTTP_CONNECTTIMEOUT="8", GDAL_HTTP_TIMEOUT="60", GDAL_HTTP_MAX_RETRY="2"):
            with rasterio.open("/vsicurl/" + URL) as grid:
                cell = grid.res[0]
                left, bottom, right, top = grid.bounds
                # whole cells around the window
                x0 = left + np.floor((minx - left) / cell) * cell
                y1 = top - np.floor((top - maxy) / cell) * cell
                x1 = left + np.ceil((maxx - left) / cell) * cell
                y0 = top - np.ceil((top - miny) / cell) * cell
                block = grid.read(1, window=from_bounds(x0, y0, x1, y1, grid.transform), boundless=False)
    except Exception as err:  # noqa: BLE001  network, format or GDAL errors all mean "no population"
        raise FetchError(f"population grid unavailable: {err}") from err
    total, cells = window_total(block, (x0, y1), cell, window)
    return RawPopulation(total=round(total), year=YEAR, source=SOURCE, cells=cells)
