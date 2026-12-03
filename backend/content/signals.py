"""Après chaque modification du contenu, demande à GitHub Actions de reconstruire le site.

Sans jeton (GITHUB_DISPATCH_TOKEN), rien n'est envoyé : le workflow vérifie de lui-même, toutes les
30 minutes, si l'empreinte du contenu (/api/content/version/) a changé.
"""
import json
import logging
import threading
import time
import urllib.request

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save

from .models import COLLECTIONS, SocialLink

logger = logging.getLogger(__name__)
DEBOUNCE_SECONDS = 20
_lock = threading.Lock()
_last_dispatch = float("-inf")


def dispatch_rebuild():
    if not (settings.GITHUB_REPOSITORY and settings.GITHUB_DISPATCH_TOKEN):
        return False
    request = urllib.request.Request(
        # workflow_dispatch : le jeton n'a besoin que du droit « Actions », pas d'écrire dans le dépôt
        f"https://api.github.com/repos/{settings.GITHUB_REPOSITORY}/actions/workflows/deploy-vps.yml/dispatches",
        data=json.dumps({"ref": "main", "inputs": {"reason": "content-changed"}}).encode(),
        headers={
            "Authorization": f"Bearer {settings.GITHUB_DISPATCH_TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10):
            pass
    except Exception as error:  # la vérification périodique du workflow prendra le relais
        logger.warning("échec de la demande de reconstruction : %s", error)
        return False
    logger.info("reconstruction du site demandée")
    return True


def run_after_commit():
    # Un enregistrement dans l'admin touche souvent plusieurs lignes : une seule demande par rafale
    global _last_dispatch
    now = time.monotonic()
    with _lock:
        if now - _last_dispatch < DEBOUNCE_SECONDS:
            return
        _last_dispatch = now
    threading.Thread(target=dispatch_rebuild, daemon=True).start()


def schedule_rebuild(**kwargs):
    if not kwargs.get("raw"):
        transaction.on_commit(run_after_commit)


for model in [*COLLECTIONS.values(), SocialLink]:
    post_save.connect(schedule_rebuild, sender=model, dispatch_uid=f"rebuild-save-{model.__name__}")
    post_delete.connect(schedule_rebuild, sender=model, dispatch_uid=f"rebuild-delete-{model.__name__}")
