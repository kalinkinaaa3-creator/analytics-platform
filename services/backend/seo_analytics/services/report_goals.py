from seo_analytics.models import SeoGoal
from seo_analytics.services.accounts import GOAL_NAMES, selected_accounts


def report_goals(filters, *, context=False):
    names = GOAL_NAMES[:3] if context else GOAL_NAMES
    goals = list(SeoGoal.objects.filter(
        account__in=selected_accounts(filters.get("account", "all")),
        is_active=True, is_available=True, name__in=names,
    ).order_by("position", "id"))
    if context:
        selected = filters.get("goal") or next((name for name in names if any(g.name == name for g in goals)), names[0])
        goals = [goal for goal in goals if goal.name == selected]
    return goals


def goal_options(filters):
    available = {goal.name for goal in report_goals(filters)}
    return [{"id": name, "name": name} for name in GOAL_NAMES[:3] if name in available]


def selected_goal(filters):
    return filters.get("goal") or next((item["id"] for item in goal_options(filters)), GOAL_NAMES[0])
