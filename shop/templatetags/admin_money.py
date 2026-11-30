from django import template

from ..admin_helpers import taka as format_taka

register = template.Library()


@register.filter
def taka(value):
    """৳86,500 · ৳1,450.50 · — for empty values (see shop.admin_helpers.taka)."""
    return format_taka(value)
