"""Helpers for asserting rendered table content independently of markup."""

from html.parser import HTMLParser


class _TableRowsParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[str, ...]] = []
        self._in_body = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag == "tbody":
            self._in_body = True
        elif tag == "tr" and self._in_body:
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._cell is not None:
            if self._row is not None:
                self._row.append("".join(self._cell))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(tuple(self._row))
            self._row = None
        elif tag == "tbody":
            self._in_body = False


def table_rows(markup: str) -> list[tuple[str, ...]]:
    """Return displayed body-cell text in document order.

    Multiple tables are flattened into one row list. Header cells,
    attributes, and markup surrounding cell values are ignored.
    Cell whitespace is preserved.
    """
    parser = _TableRowsParser()
    parser.feed(markup)
    parser.close()
    return parser.rows
