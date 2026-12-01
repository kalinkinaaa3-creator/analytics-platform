"""Shared account identities for SEO and Direct analytics."""
from datetime import date

from django.conf import settings


IPLAST = "iplast"
MARKET = "market"
ALL = "all"
ACCOUNT_CHOICES = ((IPLAST, "Айпласт"), (MARKET, "Маркет"))
ACCOUNT_LABELS = dict(ACCOUNT_CHOICES)
DISPLAY_ACCOUNT_LABELS = {IPLAST: "Айпласт", MARKET: "Селектмаркет"}
GOAL_NAMES = ("Формы с сайта", "MQL Calltouch", "SQL Calltouch", "Все цели (Old)")


def validate_account(value, *, allow_all=False):
    if value not in ACCOUNT_LABELS and not (allow_all and value == ALL):
        raise ValueError("Неизвестный кабинет.")
    return value


def account_from_label(value):
    normalized = str(value or "").strip().casefold()
    if normalized == "маркет":
        return MARKET
    for key, label in DISPLAY_ACCOUNT_LABELS.items():
        if normalized in {key, label.casefold()}:
            return key
    raise ValueError("В столбце «Кабинет» выберите «Айпласт» или «Селектмаркет».")


def account_setting(account, suffix, default=""):
    validate_account(account)
    prefix = "YANDEX_MARKET_" if account == MARKET else "YANDEX_"
    return getattr(settings, prefix + suffix, default)


def metrika_token(account):
    return account_setting(account, "METRIKA_TOKEN") or settings.YANDEX_METRIKA_TOKEN


def history_start(account, *, seo=False):
    validate_account(account)
    return date(2026, 9, 1) if account == MARKET else date(2022 if seo else 2024, 1, 1)


def selected_accounts(account):
    validate_account(account, allow_all=True)
    return tuple(ACCOUNT_LABELS) if account == ALL else (account,)


def refresh_accounts(requested, checkpoint_model, prefix, setting_suffix):
    """Resume an unfinished snapshot before another account can change live data."""
    validate_account(requested, allow_all=True)
    if checkpoint_model.objects.filter(status="publishing").exists():
        raise ValueError(
            "Предыдущая загрузка прервана при публикации таблиц. "
            "Проверьте состояние ClickHouse перед повторным запуском; промежуточные данные сохранены."
        )
    pending = list(checkpoint_model.objects.values_list("key", flat=True))
    allowed_keys = {prefix: IPLAST, f"{prefix}:market": MARKET}
    if any(key not in allowed_keys for key in pending) or len(pending) > 1:
        raise ValueError("Обнаружено несколько незавершённых загрузок. Требуется проверить их состояние перед обновлением.")
    pending_account = allowed_keys[pending[0]] if pending else None
    if requested != ALL:
        if pending_account and pending_account != requested:
            raise ValueError("Сначала завершите загрузку другого кабинета, чтобы сохранить его историю.")
        return [requested]
    accounts = [key for key in ACCOUNT_LABELS if key == IPLAST or account_setting(key, setting_suffix)]
    if pending_account:
        if pending_account not in accounts:
            raise ValueError("Для продолжения незавершённой загрузки восстановите настройки кабинета.")
        accounts.remove(pending_account)
        accounts.insert(0, pending_account)
    return accounts
