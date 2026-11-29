"""Export public et en lecture seule du contenu, lu par le chargeur Astro pendant le build.

Rien de privé ici : c'est exactement ce que publie le site statique.
"""
import hashlib
import json

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .models import COLLECTIONS


def enabled_model(name):
    if name not in settings.CONTENT_COLLECTIONS or name not in COLLECTIONS:
        raise Http404
    return COLLECTIONS[name]


def entries(model):
    queryset = model.objects.all()
    if hasattr(model, "social_links"):
        queryset = queryset.prefetch_related("social_links")
    return [item.to_entry() for item in queryset]


@require_GET
def collection(request, collection):
    return JsonResponse(entries(enabled_model(collection)), safe=False, json_dumps_params={"ensure_ascii": False})


def content_version():
    """Empreinte de tout le contenu : elle change dès qu'une entrée est ajoutée, modifiée ou supprimée."""
    content = {name: entries(COLLECTIONS[name]) for name in settings.CONTENT_COLLECTIONS if name in COLLECTIONS}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:16]


@require_GET
def version(request):
    return HttpResponse(content_version(), content_type="text/plain")


@require_GET
def health(request):
    return HttpResponse("ok", content_type="text/plain")
