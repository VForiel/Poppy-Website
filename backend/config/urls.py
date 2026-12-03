from django.contrib import admin
from django.urls import include, path

from stats import views as stats_views

admin.site.site_header = admin.site.site_title = "Gestion du site"
admin.site.index_title = "Contenu"

urlpatterns = [
    path("gestion/statistiques/", admin.site.admin_view(stats_views.statistics), name="stats"),
    path("gestion/", admin.site.urls),
    path("vu/", stats_views.seen),  # pages vues annoncées par src/scripts/visit.ts
    path("api/content/", include("content.urls")),
]
