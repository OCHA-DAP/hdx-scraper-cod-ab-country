# flake8: noqa: S101
"""Tests for the boundary layer download."""

from datetime import date
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import CalledProcessError
from threading import Thread

import pytest
from geopandas import read_parquet

from hdx.scraper.cod_ab_country.config import OBJECTID
from hdx.scraper.cod_ab_country.download.boundaries.download import download_feature

ESRIJSON = """{
    "geometryType": "esriGeometryPoint",
    "spatialReference": {"wkid": 4326},
    "fields": [
        {"name": "name", "type": "esriFieldTypeString", "length": 9},
        {"name": "valid_on", "type": "esriFieldTypeDate"}
    ],
    "features": [{
        "attributes": {"name": "%s", "valid_on": 1700000000000},
        "geometry": {"x": 1, "y": 2}
    }]
}"""


def test_raises_when_layer_download_fails(tmp_path: Path) -> None:
    """A layer that cannot be read raises instead of being left out."""
    response = {
        "name": "xxx_admin0",
        "fields": [{"name": "OBJECTID", "type": OBJECTID}],
    }
    with pytest.raises(CalledProcessError):
        download_feature.__wrapped__(tmp_path, "http://127.0.0.1:9", {}, response)


def test_replaces_file_from_earlier_attempt(tmp_path: Path) -> None:
    """A file left by an earlier attempt is replaced by the new download."""
    response = {
        "name": "xxx_admin0",
        "fields": [{"name": "OBJECTID", "type": OBJECTID}],
    }
    handler = partial(SimpleHTTPRequestHandler, directory=tmp_path)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        for name in ("old", "new"):
            (tmp_path / "query").write_text(ESRIJSON % name)
            download_feature.__wrapped__(tmp_path, url, {}, response)
        server.shutdown()
    layer = read_parquet(tmp_path / "xxx_admin0.parquet")
    assert layer["name"].tolist() == ["new"]
    assert layer["valid_on"].tolist() == [date(2023, 11, 14)]
