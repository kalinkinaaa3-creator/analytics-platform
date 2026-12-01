from django.db.models import Q

from seo_analytics.models import SeoGoal
from seo_analytics.services.accounts import DISPLAY_ACCOUNT_LABELS, GOAL_NAMES, selected_accounts


def goal_label(goal):
    return f"{goal.name} · {DISPLAY_ACCOUNT_LABELS[goal.account]}"


def configured_goals(filters, *, context=False):
    goals = SeoGoal.objects.filter(
        account__in=selected_accounts(filters.get("account", "all")), is_active=True,
    )
    legacy = Q(name=GOAL_NAMES[-1]) | Q(account="iplast", external_id=234432026)
    return goals.exclude(legacy if context else legacy & ~Q(account="iplast")).order_by("position", "id")


def report_goals(filters, *, context=False):
    goals = list(configured_goals(filters, context=context))
    if context:
        names = filters.get("goals") or ([filters["goal"]] if filters.get("goal") else [])
        if names:
            return [goal for goal in goals if goal_label(goal) in names or goal.name in names]
    return goals


def goal_options(filters):
    names = (goal_label(goal) for goal in configured_goals(filters, context=True))
    return [{"id": name, "name": name} for name in dict.fromkeys(names)]
