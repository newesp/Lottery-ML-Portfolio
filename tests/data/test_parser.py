from pathlib import Path

import pytest

from lottery_ml.data.parser import (
    ParseError,
    SourceCorrection,
    parse_year_page,
    parse_year_page_report,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "nfd"


@pytest.mark.parametrize(
    ("year", "first_expected", "last_expected"),
    [
        (
            2023,
            {
                "draw_id": "2023-01-02",
                "draw_date": "2023-01-02",
                "area1": [3, 4, 5, 27, 28, 35],
                "area2": 8,
            },
            {
                "draw_id": "2023-12-28",
                "draw_date": "2023-12-28",
                "area1": [7, 8, 18, 20, 23, 31],
                "area2": 8,
            },
        ),
        (
            2026,
            {
                "draw_id": "2026-01-01",
                "draw_date": "2026-01-01",
                "area1": [7, 14, 22, 23, 31, 35],
                "area2": 1,
            },
            {
                "draw_id": "2026-07-13",
                "draw_date": "2026-07-13",
                "area1": [11, 24, 29, 32, 35, 38],
                "area2": 6,
            },
        ),
    ],
)
def test_parse_year_page_maps_real_nfd_columns(
    year: int,
    first_expected: dict[str, object],
    last_expected: dict[str, object],
) -> None:
    html = (FIXTURES / f"power-38-{year}.html").read_bytes()

    draws = parse_year_page(html, expected_year=year)

    assert len(draws) == 4
    assert draws[0].to_dict() == first_expected
    assert draws[-1].to_dict() == last_expected


def test_parse_year_page_rejects_missing_results_table() -> None:
    with pytest.raises(ParseError, match="results table"):
        parse_year_page(b"<html><body>changed</body></html>", expected_year=2026)


def test_parse_year_page_applies_exact_versioned_source_correction() -> None:
    html = (FIXTURES / "power-38-2025-anomaly.html").read_bytes()
    correction = SourceCorrection(
        correction_id="nfd-2025-10-09-area2",
        draw_id="2025-10-09",
        field="area2",
        old=28,
        new=8,
        reason="NFD source typo verified against independent reports.",
        sources=("https://news.tvbs.com.tw/life/3011821",),
    )

    report = parse_year_page_report(
        html,
        expected_year=2025,
        source_corrections=[correction],
    )

    assert report.draws[0].area2 == 8
    assert report.corrections_applied == ("nfd-2025-10-09-area2",)


def _nfd_page(rows: list[tuple[str, ...]]) -> bytes:
    header = (
        "<tr><td>年份</td><td>日期</td><td>期數</td>"
        "<td>球號 1</td><td>球號 2</td><td>球號 3</td>"
        "<td>球號 4</td><td>球號 5</td><td>球號 6</td>"
        "<td>特號</td><td>總期數</td></tr>"
    )
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    html = (
        '<html><head><meta http-equiv="Content-Type" content="text/html; charset=big5"></head>'
        f"<body><table>{header}{body}</table></body></html>"
    )
    return html.encode("big5")


def test_parse_year_page_accepts_only_unplayed_placeholder_rows() -> None:
    html = _nfd_page(
        [
            ("2027", "01/<br>04", "1", "00", "00", "00", "00", "00", "00", "00", "0000"),
            ("2027", "01/<br>07", "2", "00", "00", "00", "00", "00", "00", "00", "0000"),
        ]
    )

    assert parse_year_page(html, expected_year=2027) == []


def test_parse_year_page_skips_trailing_unplayed_placeholder_row() -> None:
    html = _nfd_page(
        [
            ("2027", "01/<br>04", "1", "03", "08", "15", "22", "31", "38", "05", "1977"),
            ("2027", "01/<br>07", "2", "00", "00", "00", "00", "00", "00", "00", "0000"),
        ]
    )

    draws = parse_year_page(html, expected_year=2027)

    assert [draw.draw_id for draw in draws] == ["2027-01-04"]


def test_parse_year_page_rejects_placeholder_before_completed_draw() -> None:
    html = _nfd_page(
        [
            ("2027", "01/<br>04", "1", "00", "00", "00", "00", "00", "00", "00", "0000"),
            ("2027", "01/<br>07", "2", "03", "08", "15", "22", "31", "38", "05", "1978"),
        ]
    )

    with pytest.raises(ParseError, match="placeholder"):
        parse_year_page(html, expected_year=2027)


@pytest.mark.parametrize(
    "balls",
    [
        ("00", "08", "15", "22", "31", "38", "05"),
        ("00", "00", "00", "00", "00", "00", "05"),
        ("03", "08", "15", "22", "31", "38", "00"),
    ],
)
def test_parse_year_page_rejects_partially_zero_row(balls: tuple[str, ...]) -> None:
    html = _nfd_page([("2027", "01/<br>04", "1", *balls, "0000")])

    with pytest.raises(ParseError, match="invalid values"):
        parse_year_page(html, expected_year=2027)


def test_parse_year_page_rejects_header_only_table() -> None:
    html = _nfd_page([])

    with pytest.raises(ParseError, match="no complete draw rows"):
        parse_year_page(html, expected_year=2027)


@pytest.mark.parametrize(
    "rows",
    [
        [
            ("2027", "01/<br>04", "1", "00", "00", "00", "00", "00", "00", "00", "0000"),
            ("2027", "01/<br>04", "2", "00", "00", "00", "00", "00", "00", "00", "0000"),
        ],
        [
            ("2027", "01/<br>04", "1", "03", "08", "15", "22", "31", "38", "05", "1977"),
            ("2027", "01/<br>04", "2", "00", "00", "00", "00", "00", "00", "00", "0000"),
        ],
    ],
)
def test_parse_year_page_rejects_duplicate_dates_with_placeholders(
    rows: list[tuple[str, ...]],
) -> None:
    html = _nfd_page(rows)

    with pytest.raises(ParseError, match="duplicate draw dates"):
        parse_year_page(html, expected_year=2027)
