"""Unit tests for scripts/check_runtime_drift.py. No network: the SBOMs are built here."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_runtime_drift as drift  # noqa: E402

ISSUE = "chaithubk/medtech-device-os#135"
ALLOW = f"""
[[allow]]
package = "python"
device = "3.12"
service = "3.14"
services = ["edge-analytics"]
issue = "{ISSUE}"
reason = "device moves to 3.14"
"""


def service_sbom(python="3.14.2", numpy=None):
    packages = [{"name": "python", "externalRefs": [{"referenceType": "purl", "referenceLocator": f"pkg:generic/python@{python}"}]}]
    if numpy:
        packages.append(
            {"name": "numpy", "externalRefs": [{"referenceType": "purl", "referenceLocator": f"pkg:pypi/numpy@{numpy}"}]}
        )
    return {"packages": packages}


def device_docs(python="3.12.16", numpy="1.26.4", contains=("python3-core", "python3-numpy")):
    image = {
        "packages": [{"SPDXID": "SPDXRef-Image-core-image-medtech-qemuarm64.rootfs", "name": "core-image-medtech"}],
        "relationships": [
            {
                "relationshipType": "CONTAINS",
                "spdxElementId": "SPDXRef-Image-core-image-medtech-qemuarm64.rootfs",
                "relatedSpdxElement": f"DocumentRef-{name}:SPDXRef-Package-{name}",
            }
            for name in contains
        ],
    }
    return {
        "core-image-medtech-qemuarm64.rootfs-1.spdx.json": image,
        "python3-core.spdx.json": {"packages": [{"SPDXID": "SPDXRef-Package-python3-core", "name": "python3-core", "versionInfo": python}]},
        "python3-numpy.spdx.json": {"packages": [{"SPDXID": "SPDXRef-Package-python3-numpy", "name": "python3-numpy", "versionInfo": numpy}]},
        # A recipe document carries the same version but is not what the image contains.
        "recipe-python3.spdx.json": {"packages": [{"SPDXID": "SPDXRef-Recipe-python3", "name": "python3", "versionInfo": "9.9"}]},
    }


DEVICE = {"python": "3.12.16", "numpy": "1.26.4"}


def test_managed_images_reads_only_cd_managed_lines():
    compose = """
    vitals-publisher:
      image: ghcr.io/chaithubk/medtech-vitals-publisher:v2.5.4  # cd-managed
    broker:
      image: eclipse-mosquitto:2.0.20
    edge-analytics:
      image: ghcr.io/chaithubk/medtech-edge-analytics:v2.12.1  # cd-managed
    """
    assert drift.managed_images(compose) == [
        ("medtech-vitals-publisher", "v2.5.4"),
        ("medtech-edge-analytics", "v2.12.1"),
    ]


def test_managed_images_rejects_another_owner():
    with pytest.raises(ValueError, match="not an image of chaithubk"):
        drift.managed_images("image: ghcr.io/someone/medtech-edge-analytics:v1  # cd-managed")


def test_service_versions_from_syft_purls():
    assert drift.service_versions(service_sbom("3.11.18", "1.26.4")) == {"python": "3.11.18", "numpy": "1.26.4"}
    assert drift.service_versions(service_sbom("3.14.2")) == {"python": "3.14.2", "numpy": None}


def test_service_without_python_is_an_error():
    with pytest.raises(ValueError, match="no Python"):
        drift.service_versions({"packages": []})


def test_device_versions_come_from_the_packages_the_image_contains():
    assert drift.device_versions(device_docs()) == DEVICE


def test_device_image_without_numpy_is_an_error():
    with pytest.raises(ValueError, match="does not contain python3-numpy"):
        drift.device_versions(device_docs(contains=("python3-core",)))


@pytest.mark.parametrize(
    "package,version,expected", [("python", "3.12.16", "3.12"), ("python", "3.14.0rc1", "3.14"), ("numpy", "2.3.5", "2")]
)
def test_level(package, version, expected):
    assert drift.level(package, version) == expected


def test_same_runtime_passes_without_entries():
    errors, _ = drift.compare({"edge-analytics": {"python": "3.12.3", "numpy": "1.26.2"}}, DEVICE, [], {})
    assert errors == []


def test_drift_without_an_entry_fails():
    errors, _ = drift.compare({"edge-analytics": {"python": "3.14.2", "numpy": None}}, DEVICE, [], {})
    assert errors == ["edge-analytics: python 3.14.2 on the image, 3.12.16 on the device; not allowed in runtime-drift.toml"]


def test_drift_with_an_entry_and_an_open_issue_passes():
    allowed = drift.load_allowed(ALLOW)
    errors, notes = drift.compare({"edge-analytics": {"python": "3.14.2", "numpy": None}}, DEVICE, allowed, {ISSUE: True})
    assert errors == []
    assert any("allowed until chaithubk/medtech-device-os#135 closes" in n for n in notes)


def test_a_closed_issue_no_longer_allows_the_drift():
    allowed = drift.load_allowed(ALLOW)
    errors, _ = drift.compare({"edge-analytics": {"python": "3.14.2", "numpy": None}}, DEVICE, allowed, {ISSUE: False})
    assert errors and "which is closed" in errors[0]


@pytest.mark.parametrize(
    "service,versions",
    [
        ("clinician-ui", {"python": "3.14.2", "numpy": None}),  # service not listed
        ("edge-analytics", {"python": "3.15.0", "numpy": None}),  # the gap grew
        ("edge-analytics", {"python": "3.14.2", "numpy": "2.3.5"}),  # numpy not allowed
    ],
)
def test_entry_allows_only_the_exact_pair(service, versions):
    allowed = drift.load_allowed(ALLOW)
    errors, _ = drift.compare({service: versions}, DEVICE, allowed, {ISSUE: True})
    assert len(errors) == 1


def test_unused_entry_is_reported():
    allowed = drift.load_allowed(ALLOW)
    errors, notes = drift.compare({"edge-analytics": {"python": "3.12.1", "numpy": None}}, DEVICE, allowed, {ISSUE: True})
    assert errors == []
    assert any("matches no image now" in n for n in notes)


@pytest.mark.parametrize(
    "text,message",
    [
        (ALLOW.replace(f'issue = "{ISSUE}"', 'issue = "#135"'), "issue must be"),
        (ALLOW.replace('package = "python"', 'package = "scipy"'), "unknown package"),
        (ALLOW.replace('reason = "device moves to 3.14"', ""), "missing reason"),
    ],
)
def test_allow_file_is_validated(text, message):
    with pytest.raises(ValueError, match=message):
        drift.load_allowed(text)


def test_repository_allow_file_is_valid():
    text = (Path(__file__).resolve().parents[1] / "runtime-drift.toml").read_text(encoding="utf-8")
    assert all(entry["issue"] == ISSUE for entry in drift.load_allowed(text))
