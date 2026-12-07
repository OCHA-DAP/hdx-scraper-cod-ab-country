# flake8: noqa: S101
"""Tests for reading boundaries from a local catalog folder."""

import json
from pathlib import Path
from shutil import make_archive
from subprocess import run

from pyarrow.parquet import read_schema

from hdx.scraper.cod_ab_country.local_catalog import extract_boundaries


def test_extract_boundaries(tmp_path: Path) -> None:
    """Every GDB layer becomes one GeoParquet named after it."""
    square = {
        "type": "Feature",
        "properties": {"adm0_pcode": "AB"},
        "geometry": {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
        },
    }
    catalog_dir = tmp_path / "catalog"
    gdb_dir = catalog_dir / "cod_ab_abc"
    gdb = gdb_dir / "cod_ab_abc.gdb"
    gdb_dir.mkdir(parents=True)
    for layer in ("abc_admin0", "abc_admin1"):
        src = tmp_path / f"{layer}.geojson"
        src.write_text(json.dumps({"type": "FeatureCollection", "features": [square]}))
        run(
            ["gdal", "vector", "convert", src, gdb, "--nln", layer, "--append"],
            check=True,
        )
    make_archive(str(gdb_dir) + ".gdb", "zip", gdb_dir)
    iso3_dir = tmp_path / "abc"
    iso3_dir.mkdir()
    extract_boundaries(catalog_dir, iso3_dir, "ABC")
    assert sorted(p.name for p in iso3_dir.glob("*.parquet")) == [
        "abc_admin0.parquet",
        "abc_admin1.parquet",
    ]
    assert "OBJECTID" not in read_schema(iso3_dir / "abc_admin0.parquet").names
