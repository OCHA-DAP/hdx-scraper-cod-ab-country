"""Read COD-AB boundaries and metadata from a local ArcGIS catalog folder."""

from json import loads
from pathlib import Path
from shutil import copyfile
from subprocess import run

from .download.metadata.process import refactor


def load_metadata(catalog_dir: Path, data_dir: Path) -> None:
    """Write the metadata tables from the catalog's COD_Global_Metadata.parquet."""
    output_file = data_dir / "metadata/metadata_raw.parquet"
    output_file.parent.mkdir(parents=True, exist_ok=True)
    copyfile(catalog_dir / "COD_Global_Metadata.parquet", output_file)
    refactor(output_file)


def extract_boundaries(catalog_dir: Path, iso3_dir: Path, iso3: str) -> None:
    """Convert each layer of the catalog's country GDB to GeoParquet."""
    name = f"cod_ab_{iso3.lower()}"
    gdb = f"/vsizip/{catalog_dir.resolve()}/{name}.gdb.zip/{name}.gdb"
    info = run(
        ["gdal", "vector", "info", "--format=json", "--summary", gdb],
        check=True,
        capture_output=True,
    )
    for layer in loads(info.stdout)["layers"]:
        run(
            [
                *["gdal", "vector", "convert"],
                *[gdb, iso3_dir / f"{layer['name']}.parquet"],
                *["--layer", layer["name"], "--overwrite", "--quiet"],
                *["--lco=COMPRESSION=ZSTD", "--lco=FID="],
            ],
            check=True,
        )
