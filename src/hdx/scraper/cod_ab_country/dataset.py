# flake8: noqa: E501
"""HDX dataset generation for COD-AB country data."""

import logging
from pathlib import Path

from hdx.data.dataset import Dataset
from hdx.data.organization import Organization
from hdx.data.resource import Resource
from hdx.location.country import Country
from pandas import isna

from .config import OCHA_ORG_NAME
from .geodata.compare import compare_geodata

logger = logging.getLogger(__name__)

FORMAT_TYPES = [
    ("gdb.zip", "Geodatabase"),
    ("shp.zip", "SHP"),
    ("geojson.zip", "GeoJSON"),
    ("xlsx", "XLSX"),
]

_COMPARED_FIELDS = [
    "title",
    "dataset_date",
    "data_update_frequency",
    "dataset_source",
    "owner_org",
    "methodology",
    "methodology_other",
    "caveats",
    "notes",
    "cod_level",
    "license_id",
    "subnational",
]


def _normalize(value: object) -> str | None:
    """Treat empty values as equal and compare everything else as text."""
    if value is None or value == "":
        return None
    return str(value).strip()


def metadata_differs(local: Dataset, remote: Dataset) -> bool:
    """Return True if HDX lacks any metadata value this pipeline sets."""
    for field in _COMPARED_FIELDS:
        if _normalize(local.get(field)) != _normalize(remote.get(field)):
            return True
    local_groups = {g["name"] for g in local.get("groups", [])}
    remote_groups = {g["name"] for g in remote.get("groups", [])}
    local_tags = {t["name"] for t in local.get("tags", [])}
    remote_tags = {t["name"] for t in remote.get("tags", [])}
    return local_groups != remote_groups or not local_tags <= remote_tags


def _initialize_dataset(iso3: str) -> Dataset | None:
    """Initialize a dataset."""
    country_name = Country.get_country_name_from_iso3(iso3)
    if not country_name:
        logger.error("Country not found for %s", iso3)
        return None
    dataset_title = f"{country_name} - Subnational Administrative Boundaries"
    return Dataset({"name": f"cod-ab-{iso3.lower()}", "title": dataset_title})


def _add_metadata(iso3: str, metadata: dict, dataset: Dataset) -> Dataset | None:
    """Add metadata to a dataset."""
    dataset_time_start = metadata["date_valid_on"]
    dataset_time_end = metadata["date_reviewed"] or dataset_time_start
    if not dataset_time_start or not dataset_time_end:
        logger.error("Dates not present for %s", iso3)
        return None
    dataset_time_end = max(dataset_time_end, dataset_time_start)
    dataset.set_time_period(
        dataset_time_start.isoformat(),
        dataset_time_end.isoformat(),
    )
    dataset["data_update_frequency"] = int(metadata["update_frequency"]) * 365
    dataset.add_country_location(iso3)
    dataset["dataset_source"] = metadata["source"]
    org = Organization.autocomplete(OCHA_ORG_NAME)
    dataset.set_organization(org[0])
    methodology_dataset = metadata["methodology_dataset"]
    methodology_pcodes = metadata["methodology_pcodes"]
    methodology = [
        f"Dataset: {methodology_dataset}"
        if methodology_dataset and not isna(methodology_dataset)
        else None,
        f"P-codes: {methodology_pcodes}"
        if methodology_pcodes and not isna(methodology_pcodes)
        else None,
    ]
    methodology = [x for x in methodology if x]
    dataset["methodology_other"] = "  \n  \n".join(methodology)
    caveats = metadata["caveats"]
    dataset["caveats"] = caveats if caveats and not isna(caveats) else None
    dataset.add_tags(["administrative boundaries-divisions", "gazetteer", "geodata"])
    return dataset


def _get_notes(iso3: str, metadata: dict) -> str:
    """Compile notes for a dataset."""
    country_name = Country.get_country_name_from_iso3(iso3)
    admin_levels = metadata["admin_level_max"]
    admin_level_range = "0" if admin_levels == 0 else f"0-{admin_levels}"
    levels_plural = "s" if admin_levels != 1 else ""
    org_name_raw = metadata["contributor"]
    org = Organization.autocomplete(org_name_raw)
    org_cfg = None
    if len(org) in (1, 2):
        org_cfg = org[0]
    lines = [
        f"{country_name} administrative level {admin_level_range} boundaries (COD-AB) dataset version {metadata['version'][1:]}.",
    ]
    if admin_levels == 0:
        lines.extend(
            ["", "This dataset contains the national boundary only (admin level 0)."]
        )
    else:
        lines.extend(
            [
                "",
                f"This dataset is structured into {admin_levels} level{levels_plural}:",
            ],
        )
        for level in range(1, admin_levels + 1):
            admin_units = (
                ""
                if isna(metadata[f"admin_{level}_count"])
                else metadata[f"admin_{level}_count"]
            )
            admin_type = (
                ""
                if isna(metadata[f"admin_{level}_name"])
                else metadata[f"admin_{level}_name"]
            )
            admin_partial = level > metadata["admin_level_full"]
            partial_text = ", partial coverage" if admin_partial else ""
            lines.append(
                f"- Admin {level}: {admin_units} {admin_type}{partial_text}",
            )
    admin_notes = metadata["admin_notes"]
    if admin_notes and not isna(admin_notes):
        lines.extend(["", "", f"Note: {admin_notes}"])
    lines.extend(["", "", "Dates associated with this dataset:"])
    date_format = "%d %B %Y"
    dates = [
        f"- {metadata['date_reviewed'].strftime(date_format)}: dataset reviewed for accuracy and completeness"
        if metadata["date_reviewed"]
        else None,
        f"- {metadata['date_valid_on'].strftime(date_format)}: valid for use by the humanitarian community"
        if metadata["date_valid_on"]
        else None,
        f"- {metadata['date_updated'].strftime(date_format)}: last edit to the dataset before publishing"
        if metadata["date_updated"]
        else None,
        f"- {metadata['date_source'].strftime(date_format)}: boundaries created by the source"
        if metadata["date_source"]
        else None,
    ]
    dates = [x for x in dates if x]
    lines.extend(dates)
    lines.append("")
    if org_cfg and org_cfg["title"] != OCHA_ORG_NAME:
        lines.extend(
            [
                f"Contributed by [{org_cfg['title']}](https://data.humdata.org/organization/{org_cfg['name']}).",
            ],
        )
    vetting = [
        "Quality assured, configured, and published by [OCHA Field Information Services (FIS)](https://data.humdata.org/organization/ocha-fiss) and [HDX](https://data.humdata.org/organization/hdx).",
        "",
        "Part of the dataset: [Global Subnational Administrative Boundaries](https://data.humdata.org/dataset/cod-ab-global)",
    ]
    lines.extend(vetting)
    return "  \n".join(lines)


def add_boundary_resource(  # noqa: PLR0913
    dataset: Dataset,
    iso3_dir: Path,
    iso3: str,
    metadata: dict,
    ext: str,
    format_type: str,
    force_upload: bool = False,  # noqa: FBT001, FBT002
) -> None:
    """Add a single boundary format resource to a dataset."""
    admin_level = metadata["admin_level_max"]
    country_name = Country.get_country_name_from_iso3(iso3)
    admin_level_range = "0" if admin_level == 0 else f"0-{admin_level}"
    resource_name = f"{iso3.lower()}_admin_boundaries.{ext}"
    resource_desc = f"{country_name} administrative level {admin_level_range} boundaries (COD-AB), {format_type}"
    resource_data = {"name": resource_name, "description": resource_desc}
    if admin_level > 0:
        resource_data["p_coded"] = "True"
    resource = Resource(resource_data)
    local_path = iso3_dir / resource_name
    file_to_upload = local_path
    if ext in ("gdb.zip", "shp.zip") and not force_upload:
        file_to_upload = compare_geodata(local_path, dataset.get_name_or_id())
        if file_to_upload == local_path:
            logger.info("%s (%s) differs from HDX", iso3, format_type)
        else:
            logger.info("%s (%s) unchanged on HDX", iso3, format_type)
    resource.set_file_to_upload(file_to_upload)
    resource.set_format(format_type)
    dataset.add_update_resource(resource)


def generate_dataset(
    iso3_dir: Path,
    iso3: str,
    metadata: dict,
    with_resources: bool = True,  # noqa: FBT001, FBT002
    force_upload: bool = False,  # noqa: FBT001, FBT002
) -> Dataset | None:
    """Generate a dataset for a country."""
    dataset = _initialize_dataset(iso3)
    if not dataset:
        return None
    dataset = _add_metadata(iso3, metadata, dataset)
    if not dataset:
        return None
    dataset["notes"] = _get_notes(iso3, metadata)
    if not with_resources:
        return dataset
    for ext, format_type in FORMAT_TYPES:
        add_boundary_resource(
            dataset, iso3_dir, iso3, metadata, ext, format_type, force_upload
        )
    dataset.preview_resource()
    return dataset
