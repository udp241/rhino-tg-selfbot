from __future__ import annotations

import pytest

from utils.db import close_db, set_db_path


@pytest.fixture
def tmp_db(tmp_path):
    path = tmp_path / "selfbot.db"
    set_db_path(path)
    yield path
    close_db()
