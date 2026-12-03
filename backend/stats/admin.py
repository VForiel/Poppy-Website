from django.contrib import admin

from .models import Visit


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    """Lecture seule : les pages vues ne se lisent vraiment que sur la page Statistiques."""

    list_display = ("time", "path", "status", "duration", "session", "ip")
    list_filter = ("status",)
    search_fields = ("path", "session", "ip")
    date_hierarchy = "time"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
