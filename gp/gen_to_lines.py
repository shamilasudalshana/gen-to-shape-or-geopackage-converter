#!/usr/bin/env python3
"""
Convert an ArcInfo-style .gen line file to a GeoPackage or Shapefile.

Format expected:
  <integer/string id>
  x, y
  x, y
  END
  <integer/string id>
  ...
  END
  END

Usage:
  python gen_to_lines.py input.gen output.gpkg --crs EPSG:31467
  python gen_to_lines.py input.gen output.shp --crs EPSG:25832
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable

import geopandas as gpd
from shapely.geometry import LineString


def parse_gen(path: str | Path) -> list[dict]:
    """Parse .gen file and return line records with id, line number, points and geometry."""
    path = Path(path)
    records: list[dict] = []
    current_id: str | None = None
    points: list[tuple[float, float]] = []
    line_no = 0

    def finish_current() -> None:
        nonlocal current_id, points, line_no
        if current_id is None:
            return
        if len(points) >= 2:
            line_no += 1
            records.append(
                {
                    "line_id": line_no,
                    "well_no": current_id,
                    "n_points": len(points),
                    "geometry": LineString(points),
                }
            )
        elif points:
            print(f"Warning: skipped feature {current_id!r}; only {len(points)} point found.")
        current_id = None
        points = []

    with path.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line_number, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue

            if line.upper() == "END":
                # First END closes a feature; second END closes the whole file.
                if current_id is None:
                    break
                finish_current()
                continue

            if current_id is None:
                # Identifier line. Keep as text because repeated IDs are allowed.
                current_id = line
                points = []
                continue

            # Coordinate line: accepts "x,y" or "x, y".
            try:
                x_txt, y_txt = line.split(",", 1)
                points.append((float(x_txt.strip()), float(y_txt.strip())))
            except Exception as exc:
                raise ValueError(
                    f"Cannot parse coordinate at line {raw_line_number}: {line!r}"
                ) from exc

    # Gracefully handle a file missing the final feature END.
    finish_current()
    return records


def convert_gen_to_vector(input_gen: str | Path, output_vector: str | Path, crs: str | None = None) -> Path:
    records = parse_gen(input_gen)
    if not records:
        raise ValueError("No valid line features were found in the .gen file.")

    gdf = gpd.GeoDataFrame(records, geometry="geometry", crs=crs)
    output_vector = Path(output_vector)

    if output_vector.suffix.lower() == ".shp":
        driver = "ESRI Shapefile"
    else:
        driver = "GPKG"
        if output_vector.suffix.lower() != ".gpkg":
            output_vector = output_vector.with_suffix(".gpkg")

    gdf.to_file(output_vector, driver=driver, layer="gen_lines")
    return output_vector


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert .gen line file to GeoPackage/Shapefile.")
    parser.add_argument("input_gen", help="Input .gen file")
    parser.add_argument("output_vector", help="Output .gpkg or .shp file")
    parser.add_argument("--crs", default=None, help="CRS, for example EPSG:31467 or EPSG:25832")
    args = parser.parse_args()

    out = convert_gen_to_vector(args.input_gen, args.output_vector, args.crs)
    print(f"Wrote: {out}")


if __name__ == "__main__":
    main()
