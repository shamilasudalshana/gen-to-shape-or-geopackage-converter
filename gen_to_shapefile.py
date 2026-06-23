"""
gen_to_shapefile.py
====================
Converts ArcInfo/FEFLOW-style .gen files containing polyline features
into Shapefile (.shp) and/or GeoPackage (.gpkg).

Fixes vs v1:
  - .prj now written as WKT1_ESRI (not WKT2), which QGIS/GDAL reliably reads
  - GeoJSON replaced by GeoPackage: GeoJSON (RFC 7946) mandates EPSG:4326,
    so any projected CRS causes a "No transform available" error in QGIS.
    GeoPackage stores both geometry AND CRS natively — no ambiguity.

Usage (command line):
    python gen_to_shapefile.py input.gen output_folder --crs EPSG:5650
    python gen_to_shapefile.py input.gen output_folder --crs EPSG:5650 --gpkg

Dependencies:
    pip install pyshp pyproj fiona

Author: generated for HG Nord GIS workflows
"""

import re
import sys
import os
import argparse
from pathlib import Path


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def parse_gen(filepath: str) -> list:
    """
    Parse a .gen file and return a list of feature dicts:
        [{"fid": int, "id": int, "coordinates": [(x, y), ...]}, ...]
    """
    features = []
    current_id = None
    current_pts = []
    fid = 0

    id_pattern    = re.compile(r"^-?\d+$")
    coord_pattern = re.compile(
        r"^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$"
    )

    with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue

            if line.upper() == "END":
                if current_pts:
                    features.append({
                        "fid": fid,
                        "id": current_id,
                        "coordinates": current_pts,
                    })
                    fid += 1
                current_pts = []
                current_id = None

            elif id_pattern.match(line):
                if current_pts:
                    features.append({
                        "fid": fid,
                        "id": current_id,
                        "coordinates": current_pts,
                    })
                    fid += 1
                    current_pts = []
                current_id = int(line)

            else:
                m = coord_pattern.match(line)
                if m:
                    current_pts.append((float(m.group(1)), float(m.group(2))))

    return features


# ---------------------------------------------------------------------------
# Shapefile writer — WKT1_ESRI in .prj (QGIS/GDAL compatible)
# ---------------------------------------------------------------------------

def write_shapefile(features: list, output_path: str, epsg: int = None):
    """
    Write polyline features to a Shapefile.
    The .prj is written as WKT1_ESRI so QGIS auto-detects the CRS.

    Parameters
    ----------
    features    : list returned by parse_gen()
    output_path : path WITHOUT extension, e.g. "output/lines"
    epsg        : EPSG integer code, e.g. 5650. Requires pyproj.
    """
    try:
        import shapefile
    except ImportError:
        raise ImportError("Install pyshp:  pip install pyshp")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with shapefile.Writer(str(out), shapeType=shapefile.POLYLINE) as w:
        w.field("fid",     "N", size=10)
        w.field("well_id", "N", size=10)
        w.field("n_pts",   "N", size=10)

        for feat in features:
            parts = [[[x, y] for x, y in feat["coordinates"]]]
            w.line(parts)
            w.record(feat["fid"], feat["id"], len(feat["coordinates"]))

    # Write .prj as WKT1_ESRI — critical for QGIS auto-CRS detection
    if epsg:
        try:
            from pyproj import CRS
            wkt1 = CRS.from_epsg(epsg).to_wkt(version="WKT1_ESRI")
            with open(str(out) + ".prj", "w") as prj:
                prj.write(wkt1)
            print(f"  .prj written (WKT1_ESRI, EPSG:{epsg})")
        except ImportError:
            print("  ⚠ pyproj not installed — .prj skipped (pip install pyproj)")

    print(f"Shapefile written → {out}.shp  ({len(features)} features)")


# ---------------------------------------------------------------------------
# GeoPackage writer — supports any projected CRS, preferred over GeoJSON
# ---------------------------------------------------------------------------

def write_gpkg(features: list, output_path: str, epsg: int = 5650):
    """
    Write polyline features to a GeoPackage (.gpkg).

    GeoJSON (RFC 7946) mandates EPSG:4326, making it unsuitable for
    projected coordinate systems. GeoPackage stores the CRS natively
    and is the recommended modern alternative for QGIS workflows.

    Requires: pip install fiona pyproj
    """
    try:
        import fiona
        from pyproj import CRS as ProjCRS
    except ImportError:
        raise ImportError("Install fiona:  pip install fiona")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    schema = {
        "geometry": "LineString",
        "properties": {
            "fid":     "int",
            "well_id": "int",
            "n_pts":   "int",
        },
    }

    crs = ProjCRS.from_epsg(epsg).to_dict()

    with fiona.open(str(out), "w", driver="GPKG", schema=schema, crs=crs) as dst:
        for feat in features:
            dst.write({
                "geometry": {
                    "type": "LineString",
                    "coordinates": feat["coordinates"],
                },
                "properties": {
                    "fid":     feat["fid"],
                    "well_id": feat["id"],
                    "n_pts":   len(feat["coordinates"]),
                },
            })

    print(f"GeoPackage written → {out}  ({len(features)} features, EPSG:{epsg})")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description=(
            "Convert .gen polyline file → Shapefile and/or GeoPackage.\n\n"
            "NOTE: GeoJSON is intentionally not supported because RFC 7946\n"
            "mandates EPSG:4326, causing CRS errors with projected data in QGIS.\n"
            "Use --gpkg for a CRS-aware single-file output instead."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input",  help="Input .gen file path")
    parser.add_argument("output", help="Output folder")
    parser.add_argument(
        "--crs",
        default="EPSG:5650",
        help="EPSG code, e.g. EPSG:5650 (default). Writes WKT1_ESRI .prj for Shapefile.",
    )
    parser.add_argument(
        "--gpkg",
        action="store_true",
        help="Also write a GeoPackage (.gpkg) — recommended over GeoJSON for projected CRS",
    )
    args = parser.parse_args()

    # Parse EPSG integer
    epsg = None
    if args.crs:
        try:
            epsg = int(args.crs.upper().replace("EPSG:", ""))
        except ValueError:
            print(f"  ⚠ Could not parse EPSG from '{args.crs}' — CRS will be skipped")

    print(f"Parsing {args.input} …")
    features = parse_gen(args.input)
    print(f"  → {len(features)} polyline features found")

    stem    = Path(args.input).stem
    out_shp = os.path.join(args.output, stem)

    write_shapefile(features, out_shp, epsg=epsg)

    if args.gpkg:
        out_gpkg = os.path.join(args.output, stem + ".gpkg")
        write_gpkg(features, out_gpkg, epsg=epsg or 5650)

    print("Done.")


if __name__ == "__main__":
    main()
