from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from bs4 import BeautifulSoup, Tag

from lottery_ml.data.contracts import DrawRecord

REQUIRED_HEADERS = (
    "年份",
    "日期",
    "球號1",
    "球號2",
    "球號3",
    "球號4",
    "球號5",
    "球號6",
    "特號",
)


class ParseError(ValueError):
    """Raised when an NFD page does not satisfy the expected table contract."""


@dataclass(frozen=True, slots=True)
class SourceCorrection:
    correction_id: str
    draw_id: str
    field: Literal["area2"]
    old: int
    new: int
    reason: str
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ParsedYear:
    draws: tuple[DrawRecord, ...]
    corrections_applied: tuple[str, ...]
    placeholder_dates: tuple[date, ...] = ()


@dataclass(frozen=True, slots=True)
class _ParsedRow:
    draw_date: date
    draw: DrawRecord | None
    correction_id: str | None


def parse_year_page(html: bytes, expected_year: int) -> list[DrawRecord]:
    return list(parse_year_page_report(html, expected_year=expected_year).draws)


def parse_year_page_report(
    html: bytes,
    *,
    expected_year: int,
    source_corrections: Sequence[SourceCorrection] = (),
) -> ParsedYear:
    soup = BeautifulSoup(html, "html.parser")
    table, header_row, columns = _find_results_table(soup)
    rows = table.select("tr")
    header_index = rows.index(header_row)
    parsed_rows = [
        _parse_row(row, columns, expected_year, source_corrections)
        for row in rows[header_index + 1 :]
        if row.select("th,td")
    ]
    if not parsed_rows:
        raise ParseError("results table contains no complete draw rows")

    all_dates = [parsed.draw_date for parsed in parsed_rows]
    if len(set(all_dates)) != len(all_dates):
        raise ParseError("results table contains duplicate draw dates")

    draws = [parsed.draw for parsed in parsed_rows if parsed.draw is not None]
    placeholder_dates = [parsed.draw_date for parsed in parsed_rows if parsed.draw is None]
    if draws and placeholder_dates:
        latest_draw_date = max(draw.draw_date for draw in draws)
        if any(placeholder_date <= latest_draw_date for placeholder_date in placeholder_dates):
            raise ParseError(
                "results table contains unplayed placeholder row before a completed draw"
            )

    ordered_draws = tuple(sorted(draws, key=lambda draw: draw.draw_date))
    ordered_placeholders = tuple(sorted(placeholder_dates))
    applied = tuple(
        sorted(parsed.correction_id for parsed in parsed_rows if parsed.correction_id is not None)
    )
    return ParsedYear(ordered_draws, applied, ordered_placeholders)


def _find_results_table(soup: BeautifulSoup) -> tuple[Tag, Tag, dict[str, int]]:
    for table in soup.select("table"):
        for row in table.select("tr"):
            headers = [_normalize(cell.get_text(" ", strip=True)) for cell in row.select("th,td")]
            columns = {header: index for index, header in enumerate(headers)}
            if all(header in columns for header in REQUIRED_HEADERS):
                return table, row, columns
    raise ParseError("results table not found")


def _parse_row(
    row: Tag,
    columns: dict[str, int],
    expected_year: int,
    source_corrections: Sequence[SourceCorrection],
) -> _ParsedRow:
    cells = row.select("th,td")
    required_index = max(columns[header] for header in REQUIRED_HEADERS)
    if len(cells) <= required_index:
        raise ParseError("results table contains an incomplete draw row")

    year_text = _cell(cells, columns, "年份")
    try:
        source_year = int(year_text)
    except ValueError as error:
        raise ParseError(f"invalid year in draw row: {year_text}") from error
    if source_year != expected_year:
        raise ParseError(f"unexpected year in draw row: {source_year}")

    date_text = _cell(cells, columns, "日期")
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})", date_text)
    if match is None:
        raise ParseError(f"unsupported draw date: {date_text}")
    month, day = (int(part) for part in match.groups())

    try:
        draw_date = date(expected_year, month, day)
        raw_area1 = tuple(int(_cell(cells, columns, f"球號{number}")) for number in range(1, 7))
        raw_area2 = int(_cell(cells, columns, "特號"))
        if raw_area1 == (0, 0, 0, 0, 0, 0) and raw_area2 == 0:
            return _ParsedRow(draw_date, None, None)
        area1 = tuple(sorted(raw_area1))
        area2, correction_id = _apply_area2_correction(
            draw_date.isoformat(),
            raw_area2,
            source_corrections,
        )
        return _ParsedRow(
            draw_date,
            DrawRecord(draw_date.isoformat(), draw_date, area1, area2),
            correction_id,
        )
    except ValueError as error:
        raise ParseError(f"invalid values in draw row for {date_text}: {error}") from error


def _apply_area2_correction(
    draw_id: str,
    raw_area2: int,
    source_corrections: Sequence[SourceCorrection],
) -> tuple[int, str | None]:
    matches = [
        correction
        for correction in source_corrections
        if correction.draw_id == draw_id
        and correction.field == "area2"
        and correction.old == raw_area2
    ]
    if len(matches) > 1:
        raise ParseError(f"multiple source corrections match: {draw_id}")
    if not matches:
        return raw_area2, None
    correction = matches[0]
    return correction.new, correction.correction_id


def _cell(cells: list[Tag], columns: dict[str, int], header: str) -> str:
    return _normalize(cells[columns[header]].get_text(" ", strip=True))


def _normalize(value: str) -> str:
    return "".join(value.split())
