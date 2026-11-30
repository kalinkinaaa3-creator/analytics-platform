from uuid import uuid4
from contextlib import contextmanager
import logging

from analytics.clickhouse.client import get_clickhouse_client


TRAFFIC_TABLE = "default.seo_traffic_monthly"
PHRASE_TABLE = "default.seo_phrase_monthly"
CONVERSION_TABLE = "default.seo_conversion_monthly"
LANDING_TABLE = "default.seo_landing_monthly"
_tables_ready = False
logger = logging.getLogger("seo_analytics.clickhouse")
SEO_LIVE_TABLES = (TRAFFIC_TABLE, PHRASE_TABLE, CONVERSION_TABLE, LANDING_TABLE)


DDL = (
    f"""
    CREATE TABLE IF NOT EXISTS {TRAFFIC_TABLE}
    (
        month Date, device LowCardinality(String), search_engine LowCardinality(String),
        region String, robotness LowCardinality(String),
        age_interval LowCardinality(String), gender LowCardinality(String),
        visits UInt64, pageviews UInt64, users UInt64, new_users UInt64,
        new_visits UInt64, new_pageviews UInt64,
        returned_visits UInt64, returned_pageviews UInt64,
        loaded_at DateTime64(3, 'Europe/Moscow')
    ) ENGINE = MergeTree PARTITION BY toYYYYMM(month)
    ORDER BY (month, device, search_engine, robotness, age_interval, gender, region)
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {PHRASE_TABLE}
    (
        month Date, search_engine LowCardinality(String), robotness LowCardinality(String),
        search_phrase String, phrase_type LowCardinality(String), visits UInt64,
        pageviews UInt64, users UInt64, new_users UInt64,
        loaded_at DateTime64(3, 'Europe/Moscow')
    ) ENGINE = MergeTree PARTITION BY toYYYYMM(month)
    ORDER BY (month, phrase_type, search_engine, robotness, search_phrase)
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CONVERSION_TABLE}
    (
        month Date, device LowCardinality(String), search_engine LowCardinality(String),
        region String, search_phrase String, phrase_type LowCardinality(String),
        age_interval LowCardinality(String), gender LowCardinality(String),
        goal_id UInt64, goal_name String, goal_reaches UInt64, goal_users UInt64,
        visits UInt64, users UInt64, loaded_at DateTime64(3, 'Europe/Moscow')
    ) ENGINE = MergeTree PARTITION BY toYYYYMM(month)
    ORDER BY (month, goal_id, phrase_type, device, search_engine, region, age_interval, gender, search_phrase)
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {LANDING_TABLE}
    (
        month Date, device LowCardinality(String), search_engine LowCardinality(String),
        region String, landing_url String, visits UInt64, pageviews UInt64,
        users UInt64, new_users UInt64, loaded_at DateTime64(3, 'Europe/Moscow')
    ) ENGINE = MergeTree PARTITION BY toYYYYMM(month)
    ORDER BY (month, device, search_engine, region, landing_url)
    """,
)


def ensure_seo_tables():
    global _tables_ready
    client = get_clickhouse_client()
    if _tables_ready:
        return client
    for statement in DDL:
        client.execute(statement)
    for name, after in (
        ("new_visits", "new_users"),
        ("new_pageviews", "new_visits"),
        ("returned_visits", "new_pageviews"),
        ("returned_pageviews", "returned_visits"),
    ):
        client.execute(
            f"ALTER TABLE {TRAFFIC_TABLE} ADD COLUMN IF NOT EXISTS {name} UInt64 AFTER {after}"
        )
    client.execute(
        f"ALTER TABLE {PHRASE_TABLE} ADD COLUMN IF NOT EXISTS pageviews UInt64 AFTER visits"
    )
    client.execute(
        f"ALTER TABLE {LANDING_TABLE} DROP COLUMN IF EXISTS page_title"
    )
    client.execute(
        f"ALTER TABLE {CONVERSION_TABLE} ADD COLUMN IF NOT EXISTS age_interval LowCardinality(String) AFTER phrase_type"
    )
    client.execute(
        f"ALTER TABLE {CONVERSION_TABLE} ADD COLUMN IF NOT EXISTS gender LowCardinality(String) AFTER age_interval"
    )
    for table in SEO_LIVE_TABLES:
        client.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS account LowCardinality(String) DEFAULT 'iplast'")
    _tables_ready = True
    return client


def drop_legacy_report_mart():
    get_clickhouse_client().execute("DROP TABLE IF EXISTS default.seo_report_mart")


def replace_month(table, month, rows, columns, *, account="iplast"):
    client = ensure_seo_tables()
    client.execute(
        f"ALTER TABLE {table} DELETE WHERE month = %(month)s AND account = %(account)s SETTINGS mutations_sync = 1",
        {"month": month, "account": account},
    )
    if rows:
        client.execute(f"INSERT INTO {table} ({', '.join((*columns, 'account'))}) VALUES", [(*row, account) for row in rows])


def _validate_seo_staged_tables(tables):
    if set(tables) != set(SEO_LIVE_TABLES):
        raise ValueError("Некорректный набор staging-таблиц SEO-аналитики.")
    for live, staged in tables.items():
        prefix = f"{live}__refresh_"
        suffix = staged.removeprefix(prefix)
        if not staged.startswith(prefix) or not suffix.isalnum():
            raise ValueError("Некорректное имя staging-таблицы SEO-аналитики.")
    return tables


def create_seo_staged_tables():
    client = ensure_seo_tables()
    suffix = uuid4().hex
    shadows = {table: f"{table}__refresh_{suffix}" for table in SEO_LIVE_TABLES}
    try:
        for table, shadow in shadows.items():
            client.execute(f"CREATE TABLE {shadow} AS {table}")
            client.execute(f"INSERT INTO {shadow} SELECT * FROM {table}")
    except Exception:
        for shadow in shadows.values():
            client.execute(f"DROP TABLE IF EXISTS {shadow}")
        raise
    return shadows


def seo_staged_tables_exist(tables):
    try:
        tables = _validate_seo_staged_tables(tables)
    except (TypeError, ValueError):
        return False
    client = ensure_seo_tables()
    existing = {
        f"{database}.{table}"
        for database, table in client.execute(
            "SELECT database,name FROM system.tables WHERE database = 'default'"
        )
    }
    present = all(staged in existing for staged in tables.values())
    if present:
        for staged in tables.values():
            client.execute(f"ALTER TABLE {staged} ADD COLUMN IF NOT EXISTS account LowCardinality(String) DEFAULT 'iplast'")
    return present


def discard_seo_staged_tables(tables):
    tables = _validate_seo_staged_tables(tables)
    client = ensure_seo_tables()
    for staged in tables.values():
        client.execute(f"DROP TABLE IF EXISTS {staged}")


def publish_seo_staged_tables(tables):
    tables = _validate_seo_staged_tables(tables)
    client = ensure_seo_tables()
    suffix = uuid4().hex
    backups = {table: f"{table}__backup_{suffix}" for table in SEO_LIVE_TABLES}
    renames = []
    for table in SEO_LIVE_TABLES:
        renames.extend((f"{table} TO {backups[table]}", f"{tables[table]} TO {table}"))
    client.execute(f"RENAME TABLE {', '.join(renames)}")
    for backup in backups.values():
        try:
            client.execute(f"DROP TABLE {backup}")
        except Exception:
            logger.exception("Failed to drop published SEO backup %s", backup)


@contextmanager
def staged_seo_tables():
    """Build a full refresh in ClickHouse and expose it only after success."""
    shadows = create_seo_staged_tables()
    try:
        yield shadows
    except Exception:
        discard_seo_staged_tables(shadows)
        raise
    # A failed multi-table RENAME may already have moved some tables. Preserve
    # every remaining snapshot for diagnosis instead of deleting it on error.
    publish_seo_staged_tables(shadows)


def reclassify_phrase_types(masks, *, account="iplast"):
    """Prepare both classification tables before publishing; retain failed snapshots."""
    from seo_analytics.services.accounts import validate_account
    by_account = masks if isinstance(masks, dict) else {account: masks}
    client = ensure_seo_tables()
    params = {}
    expression = "phrase_type"
    for owner_index, (owner, owner_masks) in enumerate(by_account.items()):
        validate_account(owner)
        params[f"owner_{owner_index}"] = owner
        conditions = []
        for mask_index, mask in enumerate(owner_masks):
            normalized = str(mask).strip().lower().replace("ё", "е")
            if not normalized:
                continue
            key = f"mask_{owner_index}_{mask_index}"
            params[key] = normalized
            conditions.append(f"positionCaseInsensitiveUTF8(replaceAll(search_phrase, 'ё', 'е'), %({key})s) > 0")
        brand = " OR ".join(conditions) or "0"
        classification = (
            "multiIf(empty(trimBoth(search_phrase)) OR lowerUTF8(search_phrase) IN "
            "('не определено', 'not defined', 'undefined'), 'Не определено', "
            f"({brand}), 'Брендовые', 'Небрендовые')"
        )
        expression = f"if(account = %(owner_{owner_index})s, {classification}, {expression})"
    table_columns = {
        PHRASE_TABLE: "month,search_engine,robotness,search_phrase,phrase_type,visits,pageviews,users,new_users,loaded_at,account",
        CONVERSION_TABLE: "month,device,search_engine,region,search_phrase,phrase_type,age_interval,gender,goal_id,goal_name,goal_reaches,goal_users,visits,users,loaded_at,account",
    }
    suffix = uuid4().hex
    shadows = {table: f"{table}__reclass_{suffix}" for table in table_columns}
    backups = {table: f"{table}__backup_{suffix}" for table in table_columns}
    publication_started = False
    try:
        for table, columns in table_columns.items():
            shadow = shadows[table]
            select_columns = columns.replace("phrase_type", f"{expression} AS phrase_type")
            client.execute(f"CREATE TABLE {shadow} AS {table}")
            client.execute(f"INSERT INTO {shadow} ({columns}) SELECT {select_columns} FROM {table}", params)
        renames = []
        for table in table_columns:
            renames.extend((f"{table} TO {backups[table]}", f"{shadows[table]} TO {table}"))
        publication_started = True
        client.execute(f"RENAME TABLE {', '.join(renames)}")
    except Exception:
        if not publication_started:
            for shadow in shadows.values():
                client.execute(f"DROP TABLE IF EXISTS {shadow}")
        else:
            logger.exception("Classification publication requires inspection; snapshots=%s backups=%s", shadows, backups)
        raise
    for backup in backups.values():
        try:
            client.execute(f"DROP TABLE {backup}")
        except Exception:
            logger.exception("Failed to drop published classification backup %s", backup)


def seo_warehouse_is_empty():
    client = ensure_seo_tables()
    return any(
        not int(client.execute(f"SELECT count() FROM {table}")[0][0])
        for table in (TRAFFIC_TABLE, PHRASE_TABLE, CONVERSION_TABLE, LANDING_TABLE)
    )


def traffic_audience_needs_backfill(account="iplast"):
    """Old traffic rows have no segmented visits/pageviews for audience depth."""
    client = ensure_seo_tables()
    return bool(client.execute(
        f"SELECT 1 FROM {TRAFFIC_TABLE} "
        "WHERE account = %(account)s AND visits > 0 AND new_visits + returned_visits = 0 LIMIT 1", {"account": account}
    ))


def seo_warehouse_max_month(account="iplast"):
    """Return the loading watermark from the primary SEO traffic table."""
    client = ensure_seo_tables()
    # ClickHouse returns the Date epoch (1970-01-01) for max(Date) over an
    # empty table. maxOrNull is required so the refresh can distinguish an
    # empty warehouse from a real loading watermark.
    return client.execute(f"SELECT maxOrNull(month) FROM {TRAFFIC_TABLE} WHERE account = %(account)s", {"account": account})[0][0]
