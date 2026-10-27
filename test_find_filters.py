from unittest.mock import patch

from commands import find_command
from parser import parse_command


def test_find_parser_target_filters():
    cases = {
        "find folder 99": {"target_type": "folder", "query": "99"},
        "find file report": {"target_type": "file", "query": "report"},
        "find app chrome": {"target_type": "app", "query": "chrome"},
    }

    for raw, expected_args in cases.items():
        parsed = parse_command(raw)
        assert parsed["command"] == "find"
        assert parsed["args"] == expected_args


def test_find_parser_file_type_filters_still_work():
    parsed = parse_command("find photo sunset")

    assert parsed["command"] == "find"
    assert parsed["args"]["target_type"] == "file"
    assert parsed["args"]["query"] == "sunset"
    assert ".png" in parsed["args"]["allowed_extensions"]

    parsed = parse_command("find pdf assignment")

    assert parsed["command"] == "find"
    assert parsed["args"]["target_type"] == "file"
    assert parsed["args"]["query"] == "assignment"
    assert parsed["args"]["allowed_extensions"] == [".pdf"]


def test_find_parser_unfiltered_search_still_works():
    parsed = parse_command("find report")

    assert parsed == {
        "command": "find",
        "args": {"target_type": "any", "query": "report"},
    }


def test_find_command_folder_filter_uses_smart_search_only():
    with patch("commands.search_applications") as app_search, \
            patch("commands.search_all", return_value=[]) as smart_search:
        find_command({"target_type": "folder", "query": "99"})

    app_search.assert_not_called()
    smart_search.assert_called_once_with("99", filter_type="folder", allowed_extensions=None)


def test_find_command_file_filter_uses_smart_search_only():
    with patch("commands.search_applications") as app_search, \
            patch("commands.search_all", return_value=[]) as smart_search:
        find_command({"target_type": "file", "query": "report"})

    app_search.assert_not_called()
    smart_search.assert_called_once_with("report", filter_type="file", allowed_extensions=None)


def test_find_command_app_filter_uses_app_search_only():
    with patch("commands.search_applications", return_value=[]) as app_search, \
            patch("commands.search_all") as smart_search:
        find_command({"target_type": "app", "query": "chrome"})

    app_search.assert_called_once_with("chrome")
    smart_search.assert_not_called()


def test_find_command_unfiltered_search_keeps_existing_behavior():
    with patch("commands.search_applications", return_value=[]) as app_search, \
            patch("commands.search_all", return_value=[]) as smart_search:
        find_command({"target_type": "any", "query": "report"})

    app_search.assert_called_once_with("report")
    smart_search.assert_called_once_with("report", filter_type="any", allowed_extensions=None)


def test_find_command_file_type_filter_uses_allowed_extensions():
    allowed_extensions = [".pdf"]

    with patch("commands.search_applications") as app_search, \
            patch("commands.search_all", return_value=[]) as smart_search:
        find_command({
            "target_type": "file",
            "query": "assignment",
            "allowed_extensions": allowed_extensions,
        })

    app_search.assert_not_called()
    smart_search.assert_called_once_with(
        "assignment",
        filter_type="file",
        allowed_extensions=allowed_extensions,
    )


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
    print("All find filter tests passed.")
