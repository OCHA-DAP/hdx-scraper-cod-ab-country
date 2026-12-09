"""COD-AB country scraper pipeline."""

import logging
from pathlib import Path
from shutil import rmtree

from hdx.api.configuration import Configuration
from hdx.data.dataset import Dataset
from hdx.facades.infer_arguments import facade
from hdx.utilities.path import wheretostart_tempdir_batch
from tqdm import tqdm

from .arcgis import ServiceNotFoundError, generate_token, get_layer_list, get_metadata
from .config import (
    TEMP_DIR,
    iso3_exclude_cfg,
    iso3_include_cfg,
)
from .dataset import (
    FORMAT_TYPES,
    add_boundary_resource,
    generate_dataset,
    metadata_differs,
)
from .download.boundaries import download_boundaries
from .download.metadata import download_metadata
from .geodata import formats
from .local_catalog import extract_boundaries, load_metadata

cwd = Path(__file__).parent
logger = logging.getLogger(__name__)

_USER_AGENT_LOOKUP = "hdx-scraper-cod-ab"
_SAVED_DATA_DIR = f"{TEMP_DIR}/saved_data"
_UPDATED_BY_SCRIPT = "HDX Scraper: COD-AB Country"


def _create_country_dataset(  # noqa: C901, PLR0912, PLR0913
    info: dict,
    data_dir: Path,
    token: str,
    iso3: str,
    version: str,
    force_download: bool = False,  # noqa: FBT001, FBT002
    force_upload: bool = False,  # noqa: FBT001, FBT002
    metadata_only: bool = False,  # noqa: FBT001, FBT002
    test: bool = False,  # noqa: FBT001, FBT002
    catalog_dir: Path | None = None,
) -> None:
    """Create a dataset for a country."""
    iso3_dir = data_dir / "boundaries" / iso3.lower()
    rmtree(iso3_dir, ignore_errors=True)
    iso3_dir.mkdir(parents=True)
    try:
        if catalog_dir:
            if not metadata_only:
                extract_boundaries(catalog_dir, iso3_dir, iso3)
        else:
            download_boundaries(iso3_dir, token, iso3, version, force=force_download)
    except ServiceNotFoundError:
        logger.warning("%s %s: no ArcGIS service, skipped", iso3, version)
        rmtree(iso3_dir)
        return
    has_downloads = any(iso3_dir.glob("*.parquet"))
    if not has_downloads:
        rmtree(iso3_dir)
    else:
        formats.main(iso3_dir, iso3)
    metadata = get_metadata(data_dir, iso3, version)
    if not has_downloads:
        remote = Dataset.read_from_hdx(f"cod-ab-{iso3.lower()}")
        if remote is None:
            logger.warning("%s %s: not on HDX and nothing downloaded", iso3, version)
            return
        dataset = generate_dataset(iso3_dir, iso3, metadata, with_resources=False)
        if dataset:
            dataset.update_from_yaml(path=str(cwd / "config/hdx_dataset_static.yaml"))
            if not (metadata_only or metadata_differs(dataset, remote)):
                logger.info("%s %s: HDX metadata is up to date", iso3, version)
            elif test:
                logger.info("Test mode: skipping HDX upload for %s", iso3)
            else:
                dataset.create_in_hdx(
                    remove_additional_resources=False,
                    match_resource_order=False,
                    updated_by_script=_UPDATED_BY_SCRIPT,
                    batch=info["batch"],
                )
        return
    for i, (ext, format_type) in enumerate(FORMAT_TYPES):
        dataset = generate_dataset(iso3_dir, iso3, metadata, with_resources=False)
        if not dataset:
            break
        dataset.update_from_yaml(path=str(cwd / "config/hdx_dataset_static.yaml"))
        add_boundary_resource(
            dataset, iso3_dir, iso3, metadata, ext, format_type, force_upload
        )
        if i == 0:
            dataset.preview_resource()
        if test:
            logger.info("Test mode: skipping HDX upload for %s (%s)", iso3, format_type)
        else:
            dataset.create_in_hdx(
                remove_additional_resources=(i == 0),
                match_resource_order=False,
                updated_by_script=_UPDATED_BY_SCRIPT,
                batch=info["batch"],
            )
    if not test:
        rmtree(iso3_dir)


def main(  # noqa: PLR0913
    iso3_include: str = "",
    iso3_exclude: str = "",
    save: bool = True,  # noqa: FBT001, FBT002
    use_saved: bool = False,  # noqa: FBT001, FBT002
    force_download: bool = False,  # noqa: FBT001, FBT002
    force_upload: bool = False,  # noqa: FBT001, FBT002
    metadata_only: bool = False,  # noqa: FBT001, FBT002
    test: bool = False,  # noqa: FBT001, FBT002
    local_catalog: str = "",
) -> None:
    """Generate datasets and create them in HDX."""
    Configuration.read()
    if iso3_include:
        iso3_include_cfg.clear()
        iso3_include_cfg.extend(
            [x.strip() for x in iso3_include.upper().split(",") if x.strip()],
        )
    if iso3_exclude:
        iso3_exclude_cfg.clear()
        iso3_exclude_cfg.extend(
            [x.strip() for x in iso3_exclude.upper().split(",") if x.strip()],
        )
    with wheretostart_tempdir_batch(folder=_USER_AGENT_LOOKUP) as info:
        temp_dir = info["folder"]
        data_dir = Path(_SAVED_DATA_DIR if save or use_saved else temp_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        catalog_dir = Path(local_catalog) if local_catalog else None
        if catalog_dir:
            token = ""
            load_metadata(catalog_dir, data_dir)
        else:
            token = generate_token()
            download_metadata(data_dir, token)
        layer_list = get_layer_list(data_dir)
        failed = []
        pbar = tqdm(layer_list)
        for iso3, version in pbar:
            pbar.set_postfix_str(iso3)
            try:
                _create_country_dataset(
                    info,
                    data_dir,
                    token,
                    iso3,
                    version,
                    force_download=force_download or test,
                    force_upload=force_upload,
                    metadata_only=metadata_only,
                    test=test,
                    catalog_dir=catalog_dir,
                )
            except Exception:
                logger.exception("%s %s failed", iso3, version)
                failed.append(f"{iso3} {version}")
        if not test and not (save or use_saved):
            rmtree(data_dir)
    if failed:
        msg = f"Failed countries: {', '.join(failed)}"
        raise RuntimeError(msg)


if __name__ == "__main__":
    facade(
        main,
        user_agent_config_yaml=str(Path("~").expanduser() / ".useragents.yaml"),
        user_agent_lookup=_USER_AGENT_LOOKUP,
    )
