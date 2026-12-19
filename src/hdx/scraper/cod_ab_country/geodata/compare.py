"""GeoPackage comparison against existing HDX resources."""

from filecmp import cmpfiles, dircmp
from json import loads
from pathlib import Path
from subprocess import PIPE, run

from hdx.data.dataset import Dataset
from tenacity import retry, stop_after_attempt, wait_fixed

from hdx.scraper.cod_ab_country.config import ATTEMPT, WAIT


@retry(stop=stop_after_attempt(ATTEMPT), wait=wait_fixed(WAIT))
def _download_geodata_from_hdx(
    resource_name: str,
    dataset_name: str,
    download_dir: Path,
) -> Path | None:
    """Download existing zipped geodata from HDX dataset."""
    dataset = Dataset.read_from_hdx(dataset_name)
    if not dataset:
        return None
    for resource in dataset.get_resources():
        if resource["name"] == resource_name:
            _, local_path = resource.download(download_dir)
            return local_path.rename(local_path.with_suffix(""))
    return None


def _list_layers(input_path: Path) -> list[str]:
    """List layers in a GeoPackage."""
    result = run(
        # ["gdal", "vector", "info", "--summary", "--format=json", input_path], ADD THIS BACK IN GDAL 3.12  # noqa: E501
        ["ogrinfo", "-al", "-so", "-json", input_path],
        check=False,
        stdout=PIPE,
    )
    return [x["name"] for x in loads(result.stdout)["layers"]]


def _convert_geodata(input_path: Path, output_dir: Path, var: str) -> Path:
    """Convert Geodata to GeoPackage using GDAL."""
    layers = _list_layers(input_path)
    var_path = output_dir / f"{input_path.stem}_{var}"
    var_path.mkdir(exist_ok=True, parents=True)
    for layer in layers:
        run(
            [
                *["gdal", "vector", "convert"],
                *[input_path, var_path / f"{layer}.geojson"],
                *["--layer", layer],
                # "--quiet", ADD THIS BACK IN GDAL 3.12
                "--overwrite",
            ],
            check=False,
        )
    return var_path


def _is_file_same(a: Path, b: Path) -> bool:
    """Compare two files."""
    tmp_dir = b.parent
    a = _convert_geodata(a, tmp_dir, "a")
    b = _convert_geodata(b, tmp_dir, "b")
    layers = dircmp(a, b)
    if layers.left_only or layers.right_only:
        return False
    _, mismatch, errors = cmpfiles(a, b, layers.common_files, shallow=False)
    return mismatch == [] and errors == []


def compare_geodata(local_path: Path, dataset_name: str) -> Path:
    """Compare local and remote geodata.

    Return local path if files are different,
    otherwise return remote path if they are the same.
    """
    tmp_dir = local_path.parent / "tmp"
    tmp_dir.mkdir(exist_ok=True)
    remote_path = _download_geodata_from_hdx(local_path.name, dataset_name, tmp_dir)
    if not remote_path:
        return local_path
    return remote_path if _is_file_same(local_path, remote_path) else local_path
