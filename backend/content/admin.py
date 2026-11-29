from django.conf import settings
from django.contrib import admin, messages

from .models import COLLECTIONS, Association, Project, Publication, Service, SocialLink
from .signals import dispatch_rebuild


@admin.action(description="Reconstruire le site maintenant")
def rebuild(modeladmin, request, queryset):
    if dispatch_rebuild():
        messages.success(request, "Reconstruction demandée : le site sera à jour dans quelques minutes.")
    else:
        messages.warning(request, "Pas de reconstruction immédiate : le site se mettra à jour tout seul dans la demi-heure.")


class EntryAdmin(admin.ModelAdmin):
    actions = [rebuild]
    search_fields = ["slug", "title"]
    readonly_fields = ["updated"]


class LocalizedAdmin(EntryAdmin):
    list_filter = ["locale"]


class ProjectAdmin(LocalizedAdmin):
    list_display = ["title", "locale", "start_date", "end_date", "featured", "updated"]
    list_filter = ["locale", "featured"]
    fieldsets = [
        (None, {"fields": ["slug", "locale", "title", "description", "body"]}),
        ("Dates et étiquettes", {"fields": ["start_date", "end_date", "tags", "featured"]}),
        ("Image et lien", {"fields": ["image_file", "image", "url"]}),
        (None, {"fields": ["updated"]}),
    ]


class ServiceAdmin(LocalizedAdmin):
    list_display = ["title", "locale", "order", "available", "updated"]
    list_editable = ["order", "available"]


class SocialLinkInline(admin.TabularInline):
    model = SocialLink
    extra = 0


class AssociationAdmin(LocalizedAdmin):
    list_display = ["title", "locale", "role", "order", "updated"]
    inlines = [SocialLinkInline]


class PublicationAdmin(EntryAdmin):
    list_display = ["__str__", "type", "date", "status", "updated"]
    list_filter = ["type", "status"]
    search_fields = ["slug", "title", "venue", "authors"]


ADMINS = {Project: ProjectAdmin, Service: ServiceAdmin, Association: AssociationAdmin, Publication: PublicationAdmin}

# Seules les collections du site sont proposées dans l'admin
for name in settings.CONTENT_COLLECTIONS:
    model = COLLECTIONS[name]
    admin.site.register(model, ADMINS[model])
