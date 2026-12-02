from seo_analytics.models import SeoGoal
from seo_analytics.services.accounts import DISPLAY_ACCOUNT_LABELS, selected_accounts


def goal_label(goal):
    return f"{goal.name} · {DISPLAY_ACCOUNT_LABELS[goal.account]}"


def configured_goals(filters, *, context=False):
    dashboard = SeoGoal.Dashboard.CONTEXT if context else SeoGoal.Dashboard.SEO
    return SeoGoal.objects.filter(
        account__in=selected_accounts(filters.get("account", "all")),
        is_active=True,
        dashboard__in=(dashboard, SeoGoal.Dashboard.BOTH),
    ).order_by("position", "id")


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
