# gen-to-qgis

Convert ArcInfo/FEFLOW-style `.gen` polyline files into GIS formats (Shapefile, GeoPackage) for use in QGIS and other GIS software.

Developed for hydrogeological groundwater modelling workflows at **HG Nord**, Mecklenburg-Vorpommern, Germany.

---

## What is a `.gen` file?

A `.gen` file is a plain-text polyline format used by modelling tools such as FEFLOW and ArcInfo. Each feature block starts with an integer ID (e.g. a groundwater well number), followed by `x, y` coordinate pairs, and ends with `END`. The file itself ends with a double `END`.

```
6
33291375.0, 5972725.0
33291364.0, 5972720.0
...
END
6
33291225.0, 5972675.0
...
END
END
```

---

## Files

| File | Purpose |
|------|---------|
| `gen_to_shapefile.py` | Standalone command-line converter (no QGIS needed) |
| `gen_importer_qgis.py` | QGIS Python Console script with a simple dialog UI |

---

## Quick start

### Option A — Command line (standalone)

```bash
# Install dependencies
pip install pyshp pyproj fiona

# Convert to Shapefile only
python gen_to_shapefile.py input.gen ./output --crs EPSG:5650

# Convert to Shapefile + GeoPackage
python gen_to_shapefile.py input.gen ./output --crs EPSG:5650 --gpkg
```

Output files written to `./output/`:

```
input.shp   ← geometry
input.shx   ← spatial index
input.dbf   ← attributes (fid, well_id, n_pts)
input.prj   ← CRS in WKT1_ESRI format (auto-detected by QGIS)
input.gpkg  ← GeoPackage with CRS embedded (optional, --gpkg flag)
```

### Option B — QGIS Python Console (with dialog UI)

1. Open QGIS → **Plugins → Python Console**
2. Click **Show Editor** (script pad icon)
3. Open `gen_importer_qgis.py` → press **▶ Run**
4. A dialog opens — browse to your `.gen` file, select CRS, choose output format, click **Import**

The layer loads directly onto the QGIS canvas.

---

## Choosing a CRS

The EPSG code must match the coordinate system of your model. Common codes used in German hydrogeological practice:

| EPSG | Name | When to use |
|------|------|-------------|
| **5650** | ETRS89 / UTM zone 33N (zE-N) | FEFLOW models in MV — coordinates start with `332…`–`334…` |
| 25833 | ETRS89 / UTM zone 33N | Standard modern UTM 33N |
| 25832 | ETRS89 / UTM zone 32N | Western Germany |
| 31469 | DHDN / GK zone 5 | Legacy DDR Gauss-Krüger maps |
| 4326  | WGS 84 | Geographic (degrees) |

> **Tip:** If your X coordinates start with `33…` followed by 6 digits (e.g. `33291375`), you are likely in **EPSG:5650** — the `33` prefix is the UTM zone number embedded in the false easting.

---

## Why GeoPackage instead of GeoJSON?

[RFC 7946](https://datatracker.ietf.org/doc/html/rfc7946) (the GeoJSON standard) **requires all coordinates to be in EPSG:4326 (WGS 84 geographic)**. QGIS enforces this: opening a GeoJSON file with projected coordinates triggers:

```
No transform is available between unnamed and EPSG:4326 - WGS 84.
```

**GeoPackage** (`.gpkg`) stores the CRS natively alongside the geometry — no ambiguity, no transform errors. It is the recommended modern format for projected data.

---

## Why WKT1_ESRI in the `.prj` file?

Shapefile `.prj` files must use the older **WKT1_ESRI** dialect. Writing **WKT2** (the newer ISO standard) causes QGIS and GDAL to fail CRS recognition, showing "Unknown CRS" or prompting the user to assign a CRS manually. This tool always writes WKT1_ESRI.

---

## Attributes

Each output feature contains three attribute fields:

| Field | Type | Description |
|-------|------|-------------|
| `fid` | Integer | Sequential 0-based feature index |
| `well_id` | Integer | ID from the `.gen` file header (e.g. well number) |
| `n_pts` | Integer | Number of vertices in the polyline |

---

## Dependencies

| Package | Used for | Install |
|---------|----------|---------|
| `pyshp` | Shapefile read/write | `pip install pyshp` |
| `pyproj` | CRS / WKT1_ESRI `.prj` | `pip install pyproj` |
| `fiona` | GeoPackage write | `pip install fiona` |

In a QGIS environment, run these in the **OSGeo4W Shell** (Windows) or your system terminal with the QGIS Python environment activated.

---

## Contributing

Bug reports and pull requests are welcome. Please open an issue first for larger changes.

---

## License

MIT License — see `LICENSE` for details.
