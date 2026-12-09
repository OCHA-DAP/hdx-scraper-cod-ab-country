# flake8: noqa: S101, SLF001
# ruff: noqa: D102
"""Tests for comparing ArcGIS state with HDX."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from hdx.data.dataset import Dataset

from hdx.scraper.cod_ab_country import __main__ as pipeline
from hdx.scraper.cod_ab_country.arcgis import ServiceNotFoundError, is_service_missing
from hdx.scraper.cod_ab_country.dataset import metadata_differs
from hdx.scraper.cod_ab_country.download.boundaries import download_boundaries

MISSING_SERVICE = {
    "error": {
        "code": 403,
        "subcode": 2,
        "message": "User does not have permissions to access "
        "'hosted/cod_ab_irn_v02.mapserver'.",
        "details": [],
    },
}


class TestIsServiceMissing:
    """Tests for is_service_missing."""

    def test_missing_service_response(self) -> None:
        assert is_service_missing(MISSING_SERVICE)

    def test_service_response(self) -> None:
        assert not is_service_missing({"layers": []})

    def test_other_error(self) -> None:
        assert not is_service_missing({"error": {"code": 500}})


@pytest.mark.usefixtures("configuration")
class TestMetadataDiffers:
    """Tests for metadata_differs."""

    def _local(self) -> Dataset:
        return Dataset(
            {
                "notes": "a",
                "tags": [{"name": "geodata"}],
                "groups": [{"name": "afg"}],
            }
        )

    def test_same(self) -> None:
        assert not metadata_differs(self._local(), self._local())

    def test_changed_notes(self) -> None:
        remote = self._local()
        remote["notes"] = "b"
        assert metadata_differs(self._local(), remote)

    def test_extra_crisis_tag_on_hdx(self) -> None:
        remote = self._local()
        remote["tags"] = [{"name": "geodata"}, {"name": "crisis-x"}]
        assert not metadata_differs(self._local(), remote)

    def test_missing_pipeline_tag_on_hdx(self) -> None:
        remote = self._local()
        remote["tags"] = []
        assert metadata_differs(self._local(), remote)


class TestMissingService:
    """Tests for the missing-service skip."""

    def test_raises_without_retry(self, tmp_path: Path) -> None:
        response = MagicMock()
        response.json.return_value = MISSING_SERVICE
        target = "hdx.scraper.cod_ab_country.download.boundaries.client_get"
        with (
            patch(target, return_value=response) as client_get,
            pytest.raises(ServiceNotFoundError),
        ):
            download_boundaries(tmp_path, "t", "IRN", "v02")
        assert client_get.call_count == 1

    def test_country_skipped_without_hdx_write(self, tmp_path: Path) -> None:
        with (
            patch.object(pipeline.Dataset, "read_from_hdx", return_value=None),
            patch.object(
                pipeline,
                "download_boundaries",
                side_effect=ServiceNotFoundError("x"),
            ),
            patch.object(pipeline, "generate_dataset") as generate,
        ):
            pipeline._create_country_dataset({}, tmp_path, "t", "IRN", "v02")
        generate.assert_not_called()


class TestCountryIsolation:
    """Tests for per-country error isolation."""

    def test_failure_does_not_stop_loop(self, tmp_path: Path) -> None:
        calls = []

        def create(*args: object, **kwargs: object) -> None:  # noqa: ARG001
            iso3 = args[3]
            calls.append(iso3)
            if iso3 == "AFG":
                msg = "boom"
                raise ValueError(msg)

        batch = MagicMock()
        batch.__enter__.return_value = {"folder": str(tmp_path), "batch": "b"}
        with (
            patch.object(pipeline.Configuration, "read"),
            patch.object(pipeline, "wheretostart_tempdir_batch", return_value=batch),
            patch.object(pipeline, "_SAVED_DATA_DIR", str(tmp_path)),
            patch.object(pipeline, "generate_token", return_value="t"),
            patch.object(pipeline, "download_metadata"),
            patch.object(
                pipeline,
                "get_layer_list",
                return_value=[("AFG", "v01"), ("BFA", "v01")],
            ),
            patch.object(pipeline, "_create_country_dataset", side_effect=create),
            pytest.raises(RuntimeError, match="AFG v01"),
        ):
            pipeline.main()
        assert calls == ["AFG", "BFA"]


class TestNotOnHdx:
    """Tests for a country missing from HDX with nothing downloaded."""

    def test_skipped_without_create(self, tmp_path: Path) -> None:
        with (
            patch.object(pipeline.Dataset, "read_from_hdx", return_value=None),
            patch.object(pipeline, "download_boundaries"),
            patch.object(pipeline, "get_metadata", return_value={}),
            patch.object(pipeline, "generate_dataset") as generate,
        ):
            pipeline._create_country_dataset({}, tmp_path, "t", "AFG", "v01")
        generate.assert_not_called()


class TestLocalCatalogMetadataOnly:
    """Tests for a metadata-only run from a local catalog."""

    def test_skips_extract_and_pushes_metadata(self, tmp_path: Path) -> None:
        dataset = MagicMock()
        with (
            patch.object(pipeline.Dataset, "read_from_hdx", return_value=MagicMock()),
            patch.object(pipeline, "extract_boundaries") as extract,
            patch.object(pipeline, "get_metadata", return_value={}),
            patch.object(
                pipeline, "generate_dataset", return_value=dataset
            ) as generate,
        ):
            pipeline._create_country_dataset(
                {"batch": "b"},
                tmp_path,
                "",
                "AFG",
                "v01",
                metadata_only=True,
                catalog_dir=tmp_path,
            )
        extract.assert_not_called()
        assert generate.call_args.kwargs["with_resources"] is False
        dataset.create_in_hdx.assert_called_once()
        assert (
            dataset.create_in_hdx.call_args.kwargs["remove_additional_resources"]
            is False
        )
