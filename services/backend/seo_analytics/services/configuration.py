from io import BytesIO
from contextlib import contextmanager
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from seo_analytics.models import SeoBrandMask, SeoGoal, SeoRefreshRun, SeoBackfillCheckpoint
from context_analytics.models import ContextRefreshRun, ContextBackfillCheckpoint
from seo_analytics.services.accounts import DISPLAY_ACCOUNT_LABELS, account_from_label


HEADER_FILL = PatternFill("solid", fgColor="DDE4D8")
GOAL_HEADERS = ["goal_id", "Наименование для отражения", "Кабинет", "Где отображать"]
CONFIG_GOALS = "goals"
CONFIG_BRANDS = "brand-masks"


@contextmanager
def configuration_guard():
    """Prevent refresh snapshots from racing with uploaded configuration."""
    acquired = []
    token = uuid4().hex
    timeout = max(getattr(settings, "SEO_REFRESH_LOCK_TIMEOUT", 14400),
                  getattr(settings, "CONTEXT_REFRESH_LOCK_TIMEOUT", 14400))
    try:
        for key in ("seo:refresh:lock", "context:refresh:lock"):
            if not cache.add(key, token, timeout=timeout):
                raise ValueError("Дождитесь завершения обновления перед загрузкой настроек.")
            acquired.append(key)
        yield
    finally:
        for key in acquired:
            if cache.get(key) == token:
                cache.delete(key)


def _excel_safe(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _style_sheet(sheet, widths):
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def build_configuration_workbook(kind):
    if kind not in {CONFIG_GOALS, CONFIG_BRANDS}:
        raise ValueError("Неизвестный тип настроек SEO.")
    workbook = Workbook()
    upload = workbook.active
    upload.title = "Загрузка"
    actual = workbook.create_sheet("Актуальные")

    if kind == CONFIG_GOALS:
        headers = GOAL_HEADERS
        upload.append(headers)
        actual.append(headers)
        for goal in SeoGoal.objects.filter(is_active=True).order_by("position", "id"):
            actual.append([goal.external_id, _excel_safe(goal.name), DISPLAY_ACCOUNT_LABELS[goal.account], goal.dashboard])
        widths = {"A": 18, "B": 42, "C": 20, "D": 20}
        account_column = "C"
    else:
        headers = ["Брендовая маска", "Кабинет"]
        upload.append(headers)
        actual.append(headers)
        explanation = (
            "Укажите фрагменты, по которым поисковая фраза считается брендовой. "
            "Регистр букв не учитывается; достаточно совпадения с одной маской. "
            "Фразы без совпадений относятся к небрендовым, пустые — к «Не определено». "
            "При загрузке заменяются только списки кабинетов, указанных на листе «Загрузка»."
        )
        upload["A1"].comment = Comment(explanation, "SEO-аналитика")
        actual["A1"].comment = Comment(explanation, "SEO-аналитика")
        for mask in SeoBrandMask.objects.filter(is_active=True).order_by("mask"):
            actual.append([_excel_safe(mask.mask), DISPLAY_ACCOUNT_LABELS[mask.account]])
        widths = {"A": 46, "B": 20}
        account_column = "B"
    for sheet in (upload, actual):
        validation = DataValidation(type="list", formula1='"Айпласт,Селектмаркет"', allow_blank=False)
        validation.errorTitle = "Неизвестный кабинет"
        validation.error = "Выберите Айпласт или Селектмаркет."
        validation.showErrorMessage = True
        validation.errorStyle = "stop"
        sheet.add_data_validation(validation)
        validation.add(f"{account_column}2:{account_column}1048576")
        if kind == CONFIG_GOALS:
            choices = ",".join(SeoGoal.Dashboard.values)
            dashboard_rule = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=False)
            dashboard_rule.error = "Выберите seo, context или both."
            dashboard_rule.showErrorMessage = True
            dashboard_rule.errorStyle = "stop"
            sheet.add_data_validation(dashboard_rule)
            dashboard_rule.add("D2:D1048576")
    _style_sheet(upload, widths)
    _style_sheet(actual, widths)

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def _read_goals(sheet):
    try:
        header = [str(value or "").strip() for value in next(sheet.iter_rows(values_only=True))]
    except StopIteration:
        raise ValueError("Лист «Загрузка» пуст.")
    while header and not header[-1]:
        header.pop()
    if header not in (GOAL_HEADERS, GOAL_HEADERS[:3]):
        raise ValueError(f"Проверьте заголовки листа «Загрузка»: {', '.join(GOAL_HEADERS)}.")
    has_dashboard = header == GOAL_HEADERS
    values, seen, names = [], set(), set()
    for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        if not any(value not in (None, "") for value in row):
            continue
        try:
            external_id = int(row[0])
            if isinstance(row[0], bool) or float(row[0]) != external_id:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError(f"Строка {row_number}: goal_id должен быть целым числом.")
        name = str(row[1] or "").strip()
        account = account_from_label(row[2] if len(row) > 2 else None)
        if external_id <= 0 or not name or len(name) > 255:
            raise ValueError(f"Строка {row_number}: проверьте goal_id и наименование.")
        if (account, external_id) in seen:
            raise ValueError(f"Строка {row_number}: goal_id {external_id} повторяется.")
        name_key = (account, name.casefold())
        if name_key in names:
            raise ValueError(f"Строка {row_number}: наименование цели повторяется в кабинете.")
        names.add(name_key)
        seen.add((account, external_id))
        dashboard = str(row[3] or "").strip().lower() if has_dashboard else None
        if has_dashboard and dashboard not in SeoGoal.Dashboard.values:
            raise ValueError(f"Строка {row_number}: выберите seo, context или both.")
        values.append((account, external_id, name, dashboard))
    if not values:
        raise ValueError("Лист «Загрузка» не содержит целей.")
    return values, seen


def _read_masks(sheet):
    try:
        header = [str(value or "").strip() for value in next(sheet.iter_rows(values_only=True))]
    except StopIteration:
        raise ValueError("Лист «Загрузка» пуст.")
    if header[:2] not in (["Брендовая маска", "Кабинет"], ["Маска", "Кабинет"]):
        raise ValueError("Первая строка листа «Загрузка» должна быть: Брендовая маска, Кабинет.")
    values, seen = [], set()
    for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        mask = str((row or [None])[0] or "").strip()
        if not any(value not in (None, "") for value in row[:2]):
            continue
        account = account_from_label(row[1] if len(row) > 1 else None)
        if not mask:
            raise ValueError(f"Строка {row_number}: укажите брендовую маску.")
        normalized = mask.lower().replace("ё", "е")
        if len(mask) > 255:
            raise ValueError(f"Строка {row_number}: маска длиннее 255 символов.")
        if (account, normalized) in seen:
            raise ValueError(f"Строка {row_number}: брендовая маска повторяется.")
        seen.add((account, normalized))
        values.append((account, mask))
    if not values:
        raise ValueError("Лист «Загрузка» не содержит брендовых масок.")
    return values


def has_goal_history(account, external_id):
    from analytics.clickhouse.client import get_clickhouse_client
    from context_analytics.services.clickhouse import GOAL_TABLE, CRITERIA_GOAL_TABLE
    from seo_analytics.services.clickhouse import CONVERSION_TABLE

    client = get_clickhouse_client()
    try:
        for table in (CONVERSION_TABLE, GOAL_TABLE, CRITERIA_GOAL_TABLE):
            if client.execute(f"EXISTS TABLE {table}")[0][0] and client.execute(
                f"SELECT 1 FROM {table} WHERE account = %(account)s AND goal_id = %(id)s LIMIT 1",
                {"account": account, "id": external_id},
            ):
                return True
        return False
    finally:
        client.disconnect()


def load_configuration(file_obj, kind):
    if kind not in {CONFIG_GOALS, CONFIG_BRANDS}:
        raise ValueError("Неизвестный тип настроек SEO.")
    if (SeoRefreshRun.objects.filter(status="running").exists()
            or ContextRefreshRun.objects.filter(status="running").exists()
            or SeoBackfillCheckpoint.objects.exists()
            or ContextBackfillCheckpoint.objects.exists()):
        raise ValueError("Завершите текущую загрузку истории перед изменением целей или брендовых масок.")
    workbook = load_workbook(file_obj, read_only=True, data_only=True)
    try:
        if "Загрузка" not in workbook.sheetnames:
            raise ValueError("В файле отсутствует лист «Загрузка».")
        if kind == CONFIG_GOALS:
            goals, seen = _read_goals(workbook["Загрузка"])
            with transaction.atomic():
                for position, (account, external_id, name, dashboard) in enumerate(goals, 1):
                    goal = SeoGoal.objects.filter(account=account, external_id=external_id).first()
                    if goal is None or not goal.is_available:
                        if not has_goal_history(account, external_id):
                            raise ValueError(f"Цель {external_id} не найдена ни в каталоге, ни в истории кабинета {DISPLAY_ACCOUNT_LABELS[account]}.")
                        if goal is None:
                            goal = SeoGoal.objects.create(account=account, external_id=external_id,
                                                         name=name, is_available=False)
                    if dashboard is not None:
                        goal.dashboard = dashboard
                    goal.name = name
                    goal.is_active = True
                    goal.position = position * 10
                    goal.save(update_fields=("name", "is_active", "position", "dashboard", "date_update"))
                accounts = sorted({account for account, _ in seen})
                for account in accounts:
                    ids = [external_id for owner, external_id in seen if owner == account]
                    SeoGoal.objects.filter(account=account).exclude(external_id__in=ids).update(is_active=False)
            return {"goals": len(goals), "active_goals": len(goals), "accounts": accounts}

        masks = _read_masks(workbook["Загрузка"])
        with transaction.atomic():
            accounts = sorted({account for account, _ in masks})
            for account, mask in masks:
                SeoBrandMask.objects.update_or_create(account=account, mask=mask, defaults={"is_active": True})
            for account in accounts:
                values = [mask for owner, mask in masks if owner == account]
                SeoBrandMask.objects.filter(account=account).exclude(mask__in=values).update(is_active=False)
        return {"brand_masks": len(masks), "active_brand_masks": len(masks), "accounts": accounts}
    finally:
        workbook.close()
