from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.utils import get_column_letter


def export_table(data, seo):
    book = Workbook()
    sheet = book.active
    sheet.title = "Страницы входа" if seo else "Кампании и группы"
    dimensions = ["Страница входа"] if seo else ["Кампания", "Группа объявлений"]
    sheet.append(dimensions + ["Звонки", "Сделки", "Выручка по сделкам", "Отгрузки", "Выручка по отгрузкам"])
    if seo:
        rows = (([row["name"]], row) for row in data["dimensions"].get("landing", []))
    else:
        rows = (([campaign["name"], group["name"]], group)
                for campaign in data["dimensions"].get("campaign", [])
                for group in data["groups"].get(campaign["name"], []))
    for row_index, (labels, row) in enumerate(rows, 2):
        sheet.append(labels + [row[key] for key in ("calls", "orders", "revenue", "shipped", "ship_revenue")])
        for column in range(1, len(labels) + 1):
            sheet.cell(row_index, column).data_type = "s"
        for offset in (3, 5):
            sheet.cell(row_index, len(labels) + offset).number_format = '#,##0.00'
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for idx, heading in enumerate(sheet[1], 1):
        sheet.column_dimensions[get_column_letter(idx)].width = 45 if idx <= len(dimensions) else len(heading.value) + 5
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="calltouch.xlsx"'
    book.save(response)
    return response
