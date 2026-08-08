from __future__ import annotations

from pathlib import Path

import pytest

from .helpers import sample_spec, write_synthetic_ens


@pytest.fixture()
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture()
def spec(project_root):
    return sample_spec(project_root)


@pytest.fixture()
def seed_path(tmp_path):
    return write_synthetic_ens(tmp_path / "synthetic-seed.ens")
