from django.contrib import admin
from django.urls import include, path

admin.site.site_header = admin.site.site_title = "Gestion du site"
admin.site.index_title = "Contenu"

urlpatterns = [
    path("gestion/", admin.site.urls),
    path("api/content/", include("content.urls")),
]
