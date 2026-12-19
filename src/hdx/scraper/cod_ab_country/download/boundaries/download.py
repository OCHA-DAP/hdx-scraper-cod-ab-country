"""Feature-layer download from ArcGIS REST API."""

from pathlib import Path
from subprocess import run
from urllib.parse import urlencode

from tenacity import retry, stop_after_attempt, wait_fixed

from hdx.scraper.cod_ab_country.config import ATTEMPT, GLOBALID, OBJECTID, WAIT


def _parse_fields(fields: list) -> tuple[str, str]:
    objectid = next(x["name"] for x in fields if x["type"] == OBJECTID)
    field_names = ",".join(
        [
            x["name"]
            for x in fields
            if x["type"] not in (OBJECTID, GLOBALID)
            and not x.get("virtual")
            and not x["name"].lower().startswith("objectid")
        ],
    )
    return objectid, field_names


@retry(stop=stop_after_attempt(ATTEMPT), wait=wait_fixed(WAIT))
def download_feature(data_dir: Path, url: str, params: dict, response: dict) -> None:
    """Download a ESRIJSON from a Feature Layer."""
    layer_name = response["name"]
    fields = response["fields"]
    objectid, field_names = _parse_fields(fields)
    query = {
        **params,
        "orderByFields": objectid,
        "outFields": field_names,
        "where": "1=1",
    }
    query_url = f"{url}/query?{urlencode(query)}"
    output_file = data_dir / f"{layer_name}.parquet"
    run(
        [
            *["gdal", "vector", "set-field-type"],
            *["ESRIJSON:" + query_url, output_file],
            *["--input-field-type=DateTime", "--output-field-type=Date"],
            "--overwrite",
            "--lco=COMPRESSION=ZSTD",
        ],
        check=True,
    )
