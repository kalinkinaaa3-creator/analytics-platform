from django.db.models import Q

from seo_analytics.models import SeoGoal
from seo_analytics.services.accounts import GOAL_NAMES, selected_accounts


def configured_goals(filters, *, context=False):
    goals = SeoGoal.objects.filter(
        account__in=selected_accounts(filters.get("account", "all")), is_active=True,
    )
    legacy = Q(name=GOAL_NAMES[-1]) | Q(account="iplast", external_id=234432026)
    return goals.exclude(legacy if context else legacy & ~Q(account="iplast")).order_by("position", "id")


def report_goals(filters, *, context=False):
    goals = list(configured_goals(filters, context=context))
    if context and goals:
        name = filters.get("goal") or goals[0].name
        return [goal for goal in goals if goal.name == name]
    return goals


def goal_options(filters):
    names = configured_goals(filters, context=True).values_list("name", flat=True)
    return [{"id": name, "name": name} for name in dict.fromkeys(names)]


def selected_goal(filters):
    return filters.get("goal") or next((item["id"] for item in goal_options(filters)), "")
