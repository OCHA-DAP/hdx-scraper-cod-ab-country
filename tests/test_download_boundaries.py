"""Tests for the boundary layer download."""

from pathlib import Path
from subprocess import CalledProcessError

import pytest

from hdx.scraper.cod_ab_country.config import OBJECTID
from hdx.scraper.cod_ab_country.download.boundaries.download import download_feature


def test_raises_when_layer_download_fails(tmp_path: Path) -> None:
    """A layer that cannot be read raises instead of being left out."""
    response = {
        "name": "xxx_admin0",
        "fields": [{"name": "OBJECTID", "type": OBJECTID}],
    }
    with pytest.raises(CalledProcessError):
        download_feature.__wrapped__(tmp_path, "http://127.0.0.1:9", {}, response)
