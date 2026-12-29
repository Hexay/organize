import os
from pathlib import Path

import pytest
from conftest import make_files, read_files

from organize import Config
from organize.filters.duplicate import is_same_file

CONTENT_SMALL = "COPY CONTENT"
CONTENT_LARGE = "XYZ" * 300000

CONFIG_DEEP_DUP_DELETE = """
rules:
  - locations: "."
    subfolders: true
    filters:
      - duplicate:
          detect_original_by: name
    actions:
      - delete
"""


def test_duplicate_smallfiles(fs):
    files = {
        "unique.txt": "I'm unique.",
        "unique_too.txt": "I'm unique: too.",
        "a.txt": CONTENT_SMALL,
        "copy2.txt": CONTENT_SMALL,
        "other": {
            "copy.txt": CONTENT_SMALL,
            "copy.jpg": CONTENT_SMALL,
            "large.txt": CONTENT_LARGE,
        },
        "large_unique.txt": CONTENT_LARGE,
    }

    make_files(files, "test")
    Config.from_string(CONFIG_DEEP_DUP_DELETE).execute(simulate=False)
    result = read_files("test")
    assert result == {
        "unique.txt": "I'm unique.",
        "unique_too.txt": "I'm unique: too.",
        "a.txt": CONTENT_SMALL,
        "other": {
            "large.txt": CONTENT_LARGE,
        },
    }


def test_duplicate_largefiles(fs):
    files = {
        "unique.txt": CONTENT_LARGE + "1",
        "unique_too.txt": CONTENT_LARGE + "2",
        "a.txt": CONTENT_LARGE,
        "copy2.txt": CONTENT_LARGE,
        "other": {
            "copy.txt": CONTENT_LARGE,
            "copy.jpg": CONTENT_LARGE,
            "large.txt": CONTENT_LARGE,
        },
    }

    make_files(files, "test")
    Config.from_string(CONFIG_DEEP_DUP_DELETE).execute(simulate=False)
    result = read_files("test")
    assert result == {
        "unique.txt": CONTENT_LARGE + "1",
        "unique_too.txt": CONTENT_LARGE + "2",
        "a.txt": CONTENT_LARGE,
        "other": {},
    }


# TODO detect_original_by: first_seen
# TODO detect_original_by: created
# TODO detect_original_by: lastmodified


def test_duplicate_after_same_first_chunk(fs):
    # all three share size and first chunk; only 2 and 3 are equal
    files = {
        "1_other.txt": CONTENT_LARGE + "1",
        "2_photo.txt": CONTENT_LARGE + "2",
        "3_photo_copy.txt": CONTENT_LARGE + "2",
    }

    make_files(files, "test")
    Config.from_string(CONFIG_DEEP_DUP_DELETE).execute(simulate=False)
    result = read_files("test")
    assert result == {
        "1_other.txt": CONTENT_LARGE + "1",
        "2_photo.txt": CONTENT_LARGE + "2",
    }


@pytest.mark.parametrize("prefix", ["", "-"])
@pytest.mark.parametrize("method", ["first_seen", "last_seen", "name", "lastmodified"])
def test_duplicate_linked_location(fs, method, prefix):
    make_files({"1.txt": CONTENT_SMALL, "2.txt": CONTENT_LARGE}, "/data")
    make_files({"1.txt": CONTENT_SMALL, "copy.txt": CONTENT_SMALL}, "/copies")
    Path("/link").symlink_to("/data", target_is_directory=True)
    Path("/copies_link").symlink_to("/copies", target_is_directory=True)
    config = f"""
    rules:
      - locations: ["/data", "/link"]
        filters:
          - duplicate:
              detect_original_by: "{prefix}{method}"
        actions:
          - delete
      - locations: ["/copies", "/copies_link"]
        filters:
          - duplicate:
              detect_original_by: "{prefix}{method}"
        actions:
          - delete
    """
    Config.from_string(config).execute(simulate=False)
    assert read_files("/data") == {"1.txt": CONTENT_SMALL, "2.txt": CONTENT_LARGE}
    assert list(read_files("/copies").values()) == [CONTENT_SMALL]


def test_duplicate_hard_link(fs):
    make_files({"1.txt": CONTENT_SMALL}, "test")
    os.link("test/1.txt", "test/2.txt")
    Config.from_string(CONFIG_DEEP_DUP_DELETE).execute(simulate=False)
    assert read_files("test") == {"1.txt": CONTENT_SMALL}


@pytest.fixture
def mount(fs, monkeypatch):
    """/mount shows the files of /data, and resolving its path does not reveal it."""
    make_files({"a": {"1.txt": CONTENT_SMALL}, "b": {}}, "/data")
    Path("/mount").symlink_to("/data", target_is_directory=True)
    monkeypatch.setattr(type(Path()), "resolve", lambda self, strict=False: self)
    assert Path("/mount").resolve() != Path("/data")


def test_is_same_file(mount):
    file, hard_link = Path("/data/a/1.txt"), Path("/data/b/2.txt")
    make_files({"1.txt": CONTENT_SMALL}, "/copy")
    assert is_same_file(file, Path("/mount/a/1.txt"))
    assert not is_same_file(file, Path("/copy/1.txt"))
    assert not is_same_file(Path("/missing/1.txt"), file)

    os.link(file, hard_link)
    assert is_same_file(file, Path("/mount/a/1.txt"))
    assert not is_same_file(file, hard_link)
    assert not is_same_file(file, Path("/mount/b/2.txt"))

    # the same name in another folder
    os.link(file, "/data/b/1.txt")
    assert not is_same_file(file, Path("/mount/b/1.txt"))


def test_duplicate_hard_link_in_mounted_location(mount):
    os.link("/data/a/1.txt", "/data/b/2.txt")
    config = """
    rules:
      - locations: ["/data/a", "/mount"]
        subfolders: true
        filters:
          - duplicate
        actions:
          - delete
    """
    Config.from_string(config).execute(simulate=False)
    assert read_files("/data") == {"a": {"1.txt": CONTENT_SMALL}, "b": {}}
