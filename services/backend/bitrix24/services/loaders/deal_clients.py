from collections import defaultdict

from django.db import transaction

from bitrix24.models import BitrixDeal


def batches(values, size=50):
    for start in range(0, len(values), size):
        yield values[start:start + size]


def resolve_inn(requisites, selected):
    if selected:
        return requisites.get(selected, "")
    known = {value for value in requisites.values() if value}
    return known.pop() if len(known) == 1 else ""


def refresh_deal_clients(client, *, deal_ids=None):
    queryset = BitrixDeal.objects.filter(is_deleted=False)
    if deal_ids is not None:
        queryset = queryset.filter(deal_id__in=deal_ids)
    deals = list(queryset.only(
        "pk", "deal_id", "company_id", "client_name", "client_inn"
    ))
    companies = sorted({deal.company_id for deal in deals if deal.company_id})
    names = {}
    requisites = defaultdict(dict)
    for ids in batches(companies):
        for row in client.iter_items("crm.company.list", {
            "filter": {"@ID": ids}, "select": ["ID", "TITLE"],
        }):
            names[int(row["ID"])] = row["TITLE"] or ""
        for row in client.iter_items("crm.requisite.list", {
            "filter": {"ENTITY_TYPE_ID": 4, "@ENTITY_ID": ids},
            "select": ["ID", "ENTITY_ID", "RQ_INN"],
        }):
            requisites[int(row["ENTITY_ID"])][str(row["ID"])] = str(row.get("RQ_INN") or "").strip()

    ambiguous = [deal.deal_id for deal in deals
                 if len(set(requisites.get(deal.company_id, {}).values())) > 1]
    selected = {}
    for ids in batches(ambiguous):
        for row in client.iter_items("crm.requisite.link.list", {
            "filter": {"ENTITY_TYPE_ID": 2, "@ENTITY_ID": ids},
        }):
            if row.get("REQUISITE_ID") not in (None, "", 0, "0"):
                selected[int(row["ENTITY_ID"])] = str(row["REQUISITE_ID"])

    changed = []
    for deal in deals:
        name = names.get(deal.company_id, "")
        inn = resolve_inn(requisites.get(deal.company_id, {}), selected.get(deal.deal_id))
        if (deal.client_name, deal.client_inn) != (name, inn):
            deal.client_name, deal.client_inn = name, inn
            changed.append(deal)
    with transaction.atomic():
        for part in batches(changed, 500):
            BitrixDeal.objects.bulk_update(part, ["client_name", "client_inn"])

