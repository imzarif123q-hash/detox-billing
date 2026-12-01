import csv
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LAKH_FORMAT = r"[>=10000000]##\,##\,##\,##0.00;[>=100000]##\,##\,##0.00;##,##0.00"
DATE_FORMAT = "DD/MM/YYYY"
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
INVALID_SHEET_CHARS = '[]:*?/\\'


@dataclass
class Sheet:
    title: str
    headers: list
    rows: list
    money: tuple = ()
    integers: tuple = ()
    dates: tuple = ()
    totals: list | None = None
    meta: list = field(default_factory=list)


def safe_text(value):
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _sheet_title(title):
    cleaned = "".join("-" if ch in INVALID_SHEET_CHARS else ch for ch in title)
    return cleaned[:31] or "Sheet"


def _csv_value(value, column, sheet):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (datetime, date)):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, Decimal):
        return f"{value:.2f}" if column in sheet.money else f"{value:f}"
    return safe_text(value)


def csv_response(filename, sheet):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(sheet.headers)
    for row in sheet.rows:
        writer.writerow(
            [_csv_value(value, index, sheet) for index, value in enumerate(row)]
        )
    if sheet.totals is not None:
        writer.writerow(
            [_csv_value(value, index, sheet) for index, value in enumerate(sheet.totals)]
        )
    return response


def _xlsx_value(value):
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return safe_text(value)


def _style_cell(cell, column, sheet, bold=False):
    if column in sheet.money:
        cell.number_format = LAKH_FORMAT
        cell.alignment = Alignment(horizontal="right")
    elif column in sheet.integers:
        cell.number_format = "0"
        cell.alignment = Alignment(horizontal="right")
    elif column in sheet.dates:
        cell.number_format = DATE_FORMAT
        cell.alignment = Alignment(horizontal="left")
    if bold:
        cell.font = Font(bold=True)


def _write_sheet(workbook, sheet):
    worksheet = workbook.create_sheet(title=_sheet_title(sheet.title))
    row_number = 1
    for line in sheet.meta:
        worksheet.cell(row=row_number, column=1, value=line).font = Font(bold=row_number == 1)
        row_number += 1
    if sheet.meta:
        row_number += 1

    header_row = row_number
    fill = PatternFill("solid", start_color="E2E8F0", end_color="E2E8F0")
    for column, header in enumerate(sheet.headers, start=1):
        cell = worksheet.cell(row=header_row, column=column, value=header)
        cell.font = Font(bold=True)
        cell.fill = fill
        cell.alignment = Alignment(
            horizontal="right" if column - 1 in sheet.money else "left",
            vertical="center",
            wrap_text=True,
        )

    widths = [len(str(header)) for header in sheet.headers]
    body = list(sheet.rows)
    if sheet.totals is not None:
        body.append(sheet.totals)
    for offset, row in enumerate(body, start=1):
        is_total = sheet.totals is not None and offset == len(body)
        for column, value in enumerate(row):
            cell = worksheet.cell(
                row=header_row + offset, column=column + 1, value=_xlsx_value(value)
            )
            _style_cell(cell, column, sheet, bold=is_total)
            if value is not None:
                length = 12 if isinstance(value, (Decimal, int, float, date)) else len(str(value))
                widths[column] = max(widths[column], min(length, 48))

    for column, width in enumerate(widths, start=1):
        worksheet.column_dimensions[get_column_letter(column)].width = width + 2
    worksheet.freeze_panes = worksheet.cell(row=header_row + 1, column=1)


def xlsx_response(filename, sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for sheet in sheets:
        _write_sheet(workbook, sheet)
    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
