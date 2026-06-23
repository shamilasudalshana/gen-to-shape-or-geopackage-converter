"""
gen_importer_qgis.py
=====================
QGIS Python Console / Plugin script.
Reads a .gen polyline file and loads it directly as a vector layer in QGIS
with a simple Qt dialog for file selection and CRS input.

Fixes vs v1:
  - .prj written as WKT1_ESRI (not WKT2) — QGIS now auto-detects CRS on load
  - GeoJSON output removed: RFC 7946 mandates EPSG:4326, causing
    "No transform available" errors for projected CRS data.
    Replaced with GeoPackage (.gpkg) which stores any CRS natively.

HOW TO USE
----------
Option A – QGIS Python Console (quickest):
    1. Open QGIS → Plugins → Python Console
    2. Click "Show editor" (script pad icon)
    3. Open or paste this file → press ▶ Run
    4. A dialog appears → pick your .gen file, set CRS → Import

Option B – Save as QGIS Processing script:
    Place in:
        ~/.local/share/QGIS/QGIS3/profiles/default/processing/scripts/
    Then run from Processing Toolbox → Scripts → gen_importer_qgis

Dependencies (within QGIS Python environment):
    pip install pyshp pyproj fiona
    (run in OSGeo4W Shell or: QGIS → Python Console → import subprocess;
     subprocess.run(['pip', 'install', 'pyshp', 'pyproj', 'fiona']))
"""

import re
import os
from pathlib import Path

from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QFileDialog, QCheckBox, QMessageBox, QGroupBox,
    QComboBox, QProgressBar, QApplication,
)
from qgis.core import (
    QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY,
    QgsProject, QgsCoordinateReferenceSystem,
)


# ---------------------------------------------------------------------------
# Core parser
# ---------------------------------------------------------------------------

def parse_gen(filepath: str) -> list:
    """Return list of {"fid": int, "id": int, "coordinates": [(x,y),...]}"""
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
                        "fid": fid, "id": current_id,
                        "coordinates": current_pts,
                    })
                    fid += 1
                current_pts = []
                current_id = None
            elif id_pattern.match(line):
                if current_pts:
                    features.append({
                        "fid": fid, "id": current_id,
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
# QGIS memory layer builder
# ---------------------------------------------------------------------------

def features_to_qgis_layer(features: list, layer_name: str,
                            crs_string: str = "EPSG:5650") -> QgsVectorLayer:
    uri = (
        f"LineString?crs={crs_string}"
        "&field=fid:integer&field=well_id:integer&field=n_pts:integer&index=yes"
    )
    layer = QgsVectorLayer(uri, layer_name, "memory")
    if not layer.isValid():
        raise RuntimeError(f"Could not create memory layer with CRS: {crs_string}")

    provider = layer.dataProvider()
    qgs_features = []
    for feat in features:
        pts  = [QgsPointXY(x, y) for x, y in feat["coordinates"]]
        geom = QgsGeometry.fromPolylineXY(pts)
        qf   = QgsFeature()
        qf.setGeometry(geom)
        qf.setAttributes([feat["fid"], feat["id"], len(feat["coordinates"])])
        qgs_features.append(qf)

    provider.addFeatures(qgs_features)
    layer.updateExtents()
    return layer


# ---------------------------------------------------------------------------
# Shapefile writer — WKT1_ESRI .prj for reliable QGIS CRS detection
# ---------------------------------------------------------------------------

def write_shapefile_from_features(features: list, output_path: str,
                                   epsg: int = None):
    try:
        import shapefile
    except ImportError:
        raise ImportError(
            "pyshp not found.\n"
            "Install: pip install pyshp  (run in OSGeo4W Shell)"
        )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with shapefile.Writer(str(out), shapeType=shapefile.POLYLINE) as w:
        w.field("fid",     "N", size=10)
        w.field("well_id", "N", size=10)
        w.field("n_pts",   "N", size=10)
        for feat in features:
            w.line([[[x, y] for x, y in feat["coordinates"]]])
            w.record(feat["fid"], feat["id"], len(feat["coordinates"]))

    # Write WKT1_ESRI .prj — critical for auto CRS detection in QGIS
    if epsg:
        try:
            from pyproj import CRS
            wkt1 = CRS.from_epsg(epsg).to_wkt(version="WKT1_ESRI")
            with open(str(out) + ".prj", "w") as prj:
                prj.write(wkt1)
        except ImportError:
            pass  # .prj optional; user can assign CRS in QGIS


# ---------------------------------------------------------------------------
# GeoPackage writer — CRS-aware, replaces GeoJSON for projected data
# ---------------------------------------------------------------------------

def write_gpkg_from_features(features: list, output_path: str,
                              epsg: int = 5650):
    """
    GeoJSON is NOT used here because RFC 7946 mandates EPSG:4326,
    which causes QGIS to show "No transform available" for projected data.
    GeoPackage (.gpkg) natively stores the CRS — no such issue.
    """
    try:
        import fiona
        from pyproj import CRS as ProjCRS
    except ImportError:
        raise ImportError(
            "fiona not found.\n"
            "Install: pip install fiona  (run in OSGeo4W Shell)"
        )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    schema = {
        "geometry": "LineString",
        "properties": {"fid": "int", "well_id": "int", "n_pts": "int"},
    }

    with fiona.open(
        str(out), "w", driver="GPKG", schema=schema, crs=ProjCRS.from_epsg(epsg).to_dict()
    ) as dst:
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


# ---------------------------------------------------------------------------
# Qt Dialog
# ---------------------------------------------------------------------------

class GenImporterDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import .gen Polyline File  –  HG Nord")
        self.setMinimumWidth(540)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # --- Input ---
        grp_in = QGroupBox("Input")
        lay_in = QVBoxLayout(grp_in)
        row1 = QHBoxLayout()
        row1.addWidget(QLabel(".gen file:"))
        self.le_input = QLineEdit()
        self.le_input.setPlaceholderText("Select input .gen file …")
        row1.addWidget(self.le_input)
        btn_browse_in = QPushButton("Browse")
        btn_browse_in.clicked.connect(self._browse_input)
        row1.addWidget(btn_browse_in)
        lay_in.addLayout(row1)
        layout.addWidget(grp_in)

        # --- CRS ---
        grp_crs = QGroupBox("Coordinate Reference System")
        lay_crs = QVBoxLayout(grp_crs)
        row_crs = QHBoxLayout()
        row_crs.addWidget(QLabel("EPSG:"))
        self.le_crs = QLineEdit("5650")
        self.le_crs.setFixedWidth(80)
        self.le_crs.setToolTip("Enter EPSG integer code only, e.g. 5650")
        row_crs.addWidget(self.le_crs)

        self.cb_crs_preset = QComboBox()
        self.cb_crs_preset.addItems([
            "5650 – ETRS89/UTM 33N zE-N  (GK5-style prefix, MV models)",
            "25833 – ETRS89/UTM 33N",
            "25832 – ETRS89/UTM 32N",
            "31469 – DHDN/GK zone 5 (legacy DDR)",
            "4326  – WGS 84 geographic",
        ])
        self.cb_crs_preset.currentIndexChanged.connect(self._apply_preset)
        row_crs.addWidget(self.cb_crs_preset)
        lay_crs.addLayout(row_crs)
        layout.addWidget(grp_crs)

        # --- Output ---
        grp_out = QGroupBox("Output")
        lay_out = QVBoxLayout(grp_out)

        self.chk_memory = QCheckBox(
            "Load as temporary memory layer in QGIS  (no file written)"
        )
        self.chk_memory.setChecked(True)
        lay_out.addWidget(self.chk_memory)

        self.chk_shp = QCheckBox("Save as Shapefile  (.shp + .prj in WKT1_ESRI)")
        lay_out.addWidget(self.chk_shp)

        self.chk_gpkg = QCheckBox(
            "Save as GeoPackage  (.gpkg)  ← recommended: CRS stored natively"
        )
        lay_out.addWidget(self.chk_gpkg)

        row_out = QHBoxLayout()
        row_out.addWidget(QLabel("Output folder:"))
        self.le_output = QLineEdit()
        self.le_output.setPlaceholderText("(required when saving files)")
        row_out.addWidget(self.le_output)
        btn_browse_out = QPushButton("Browse")
        btn_browse_out.clicked.connect(self._browse_output)
        row_out.addWidget(btn_browse_out)
        lay_out.addLayout(row_out)
        layout.addWidget(grp_out)

        # Note about GeoJSON
        note = QLabel(
            "ℹ  GeoJSON is not offered: RFC 7946 mandates EPSG:4326, "
            "causing QGIS CRS errors with projected data. Use GeoPackage instead."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: gray; font-size: 10px;")
        layout.addWidget(note)

        # --- Progress ---
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        # --- Buttons ---
        btn_row = QHBoxLayout()
        self.btn_ok = QPushButton("Import")
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self._run)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_ok)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def _browse_input(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open .gen file", "", "GEN files (*.gen);;All files (*)"
        )
        if path:
            self.le_input.setText(path)
            if not self.le_output.text():
                self.le_output.setText(str(Path(path).parent))

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Select output folder")
        if folder:
            self.le_output.setText(folder)

    def _apply_preset(self, idx):
        codes = ["5650", "25833", "25832", "31469", "4326"]
        self.le_crs.setText(codes[idx])

    def _run(self):
        gen_path = self.le_input.text().strip()
        out_dir  = self.le_output.text().strip()

        try:
            epsg = int(self.le_crs.text().strip())
        except ValueError:
            QMessageBox.warning(self, "Error", "Enter a valid EPSG integer (e.g. 5650).")
            return

        crs_str = f"EPSG:{epsg}"

        if not gen_path or not os.path.isfile(gen_path):
            QMessageBox.warning(self, "Error", "Please select a valid .gen file.")
            return

        need_folder = self.chk_shp.isChecked() or self.chk_gpkg.isChecked()
        if need_folder and not out_dir:
            QMessageBox.warning(self, "Error",
                "Please specify an output folder for file export.")
            return

        self.btn_ok.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        QApplication.processEvents()

        try:
            features   = parse_gen(gen_path)
            layer_name = Path(gen_path).stem

            if self.chk_memory.isChecked():
                layer = features_to_qgis_layer(features, layer_name, crs_str)
                QgsProject.instance().addMapLayer(layer)

            if self.chk_shp.isChecked():
                shp_out = os.path.join(out_dir, layer_name)
                write_shapefile_from_features(features, shp_out, epsg=epsg)
                if not self.chk_memory.isChecked():
                    sl = QgsVectorLayer(shp_out + ".shp", layer_name, "ogr")
                    if sl.isValid():
                        QgsProject.instance().addMapLayer(sl)

            if self.chk_gpkg.isChecked():
                gpkg_out = os.path.join(out_dir, layer_name + ".gpkg")
                write_gpkg_from_features(features, gpkg_out, epsg=epsg)
                if not self.chk_memory.isChecked() and not self.chk_shp.isChecked():
                    gl = QgsVectorLayer(gpkg_out + f"|layername={layer_name}",
                                        layer_name, "ogr")
                    if gl.isValid():
                        QgsProject.instance().addMapLayer(gl)

            self.progress.setRange(0, 1)
            self.progress.setValue(1)

            QMessageBox.information(
                self, "Done",
                f"✓  {len(features)} polyline features imported\n"
                f"   Layer : {layer_name}\n"
                f"   CRS   : {crs_str}",
            )
            self.accept()

        except Exception as exc:
            QMessageBox.critical(self, "Import error", str(exc))
            self.progress.setVisible(False)
            self.btn_ok.setEnabled(True)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run_gen_importer():
    dlg = GenImporterDialog(iface.mainWindow())
    dlg.exec_()


if __name__ == "__main__":
    run_gen_importer()
else:
    try:
        run_gen_importer()
    except NameError:
        pass
