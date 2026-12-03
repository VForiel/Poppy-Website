from django import template

from stats.report import duration_label

register = template.Library()


@register.filter
def duration(seconds):
    """{{ secondes|duration }} : « 45 s », « 3 min 05 s », « 1 h 12 min »."""
    return duration_label(seconds)
