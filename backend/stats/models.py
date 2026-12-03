"""Pages vues du site public.

Le site est statique (servi par Caddy) : une page n'est notée que quand le navigateur l'annonce lui-même
(src/scripts/visit.ts → /vu/), après une seconde à l'écran. Les robots qui ne lancent pas de JavaScript ne sont donc
jamais comptés. Aucun cookie : la session se déduit côté serveur (même réseau et même navigateur).
"""

from django.db import models
from django.utils import timezone

SESSION_GAP_MINUTES = 30  # au-delà de 30 min sans nouvelle page, la visite suivante ouvre une nouvelle session
MAX_DURATION = 30 * 60  # temps plafonné sur une page (onglet oublié ouvert)


class IpCountry(models.Model):
    ip = models.GenericIPAddressField("adresse IP (tronquée)", unique=True)
    code = models.CharField("code pays", max_length=2, blank=True)  # vide : pays inconnu (réseau local, base absente)
    name = models.CharField("pays", max_length=80, blank=True)

    class Meta:
        verbose_name = "pays d'une adresse IP"
        verbose_name_plural = "pays des adresses IP"

    def __str__(self):
        return f"{self.ip} → {self.name or '?'}"


class Visit(models.Model):
    """Une page vue. La durée vient du navigateur (temps où l'onglet était visible, envoyé en quittant la page :
    `measured`) ou, à défaut, de l'écart avec la page suivante de la même session."""

    time = models.DateTimeField("date", default=timezone.now, db_index=True)
    path = models.CharField("page", max_length=500, db_index=True)
    status = models.PositiveSmallIntegerField("réponse", default=200)
    referer = models.CharField("page d'origine", max_length=500, blank=True)
    user_agent = models.CharField("navigateur", max_length=400, blank=True)
    language = models.CharField("langues", max_length=100, blank=True)
    ip = models.GenericIPAddressField("réseau (IP tronquée)", db_index=True)
    session = models.CharField("session", max_length=16, db_index=True)
    visitor = models.CharField("empreinte réseau + navigateur", max_length=20, db_index=True)
    token = models.CharField(max_length=24, unique=True)
    duration = models.PositiveIntegerField("temps passé (s)", null=True, blank=True)
    measured = models.BooleanField("mesuré par le navigateur", default=False)

    class Meta:
        verbose_name = "page vue"
        verbose_name_plural = "pages vues"
        ordering = ["-time"]

    def __str__(self):
        return f"{self.time:%d/%m/%Y %H:%M} · {self.path}"
