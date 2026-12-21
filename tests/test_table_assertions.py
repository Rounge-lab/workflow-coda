"""Regression tests for table-content assertion helpers."""

from table_assertions import table_rows


def test_svg_contents_are_ignored_without_trimming_cell_text() -> None:
    markup = (
        "<table><tbody><tr><td>"
        '<span aria-hidden="true"><svg>\n'
        "  <title>Decorative check</title>\n"
        '  <path d="M0 0"></path>\n'
        "</svg></span>"
        '<span class="coda-table__value"> Pass </span>'
        "</td><td>   </td></tr></tbody></table>"
    )

    assert table_rows(markup) == [(" Pass ", "   ")]


def test_self_closing_svg_does_not_hide_following_text() -> None:
    markup = "<table><tbody><tr><td><svg/>Pass</td><td>Next</td></tr></tbody></table>"

    assert table_rows(markup) == [("Pass", "Next")]
