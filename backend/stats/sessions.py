"""Enregistrement des pages vues, sessions et temps passé par page (voir stats.models.Visit)."""

import hashlib
import ipaddress
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from . import geo
from .models import MAX_DURATION, SESSION_GAP_MINUTES, Visit

TOKEN = re.compile(r"^[A-Za-z0-9_-]{12,24}$")
BOTS = re.compile(
    r"bot|crawl|spider|slurp|archiver|facebookexternalhit|meta-externalagent|whatsapp|preview|curl|wget|python|httpx|"
    r"go-http|java/|okhttp|headless|lighthouse|monitor|uptime|pingdom|scan|axios|node-fetch|undici|aiohttp|scrapy|"
    r"libwww|httpclient|phantom|selenium|puppeteer|playwright|ia_archiver|perplexity|chatgpt-user|claude-web|"
    r"probe|fetcher|validator|^mozilla/5\.0$|^mozilla/4\.0$",
    re.I,
)
MAX_PER_HOUR = 600  # pages notées par réseau et par heure : au-delà, ce n'est pas quelqu'un qui lit


def client_ip(request):
    """Adresse du visiteur : les deux Caddy (reverse proxy de VPS1, puis celui du site) la transmettent en tête de
    X-Forwarded-For ; Django n'est joignable que par eux."""
    ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return ""


def fingerprint(ip, agent):
    """Empreinte non réversible du réseau (IP tronquée) et du navigateur : relie les pages d'une même visite."""
    raw = f"{settings.SECRET_KEY}|{ip}|{agent or ''}".encode()
    return hashlib.sha256(raw).hexdigest()[:20]


def clean_path(path):
    path = (path or "").strip()[:500]
    return path if path.startswith("/") and not path.startswith("//") else ""


def record(request, token, path, referer="", status=200):
    """Note une page vue annoncée par le navigateur. Renvoie la Visit, ou None si elle n'est pas comptée."""
    path = clean_path(path)
    agent = request.META.get("HTTP_USER_AGENT", "")[:400]
    if not TOKEN.match(token or "") or not path or not agent or BOTS.search(agent):
        return None
    ip = geo.anonymize(client_ip(request)) or "0.0.0.0"
    key = f"stats-rate:{ip}"
    cache.add(key, 0, 3600)
    if cache.incr(key) > MAX_PER_HOUR:
        return None
    if Visit.objects.filter(token=token).exists():
        return None
    referer = (referer or "")[:500]
    if not referer.startswith(("http://", "https://")):
        referer = ""  # android-app://… : sans intérêt ici
    now = timezone.now()
    visitor = fingerprint(ip, agent)
    previous = None
    if status == 200:
        previous = (Visit.objects.filter(visitor=visitor, status=200,
                                         time__gte=now - timedelta(minutes=SESSION_GAP_MINUTES))
                    .order_by("-time").first())
    if previous:
        session = previous.session
        if previous.duration is None:
            previous.duration = int(min((now - previous.time).total_seconds(), MAX_DURATION))
            previous.save(update_fields=["duration"])
    else:
        session = secrets.token_hex(6)
    visit = Visit.objects.create(
        time=now, path=path, status=status, referer=referer, user_agent=agent,
        language=request.META.get("HTTP_ACCEPT_LANGUAGE", "")[:100], ip=ip, session=session, visitor=visitor,
        token=token)
    geo.remember(ip)
    return visit


def record_time(token, seconds):
    """Temps visible envoyé par le navigateur en quittant la page (plusieurs envois possibles : on garde le dernier,
    sans dépasser le temps réellement écoulé depuis l'affichage)."""
    if not TOKEN.match(token or ""):
        return False
    visit = Visit.objects.filter(token=token).first()
    if not visit:
        return False
    elapsed = (timezone.now() - visit.time).total_seconds()
    if elapsed > 6 * 3600:
        return False
    try:
        seconds = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        return False
    # La page a été annoncée après une seconde à l'écran : cette seconde compte aussi
    visit.duration = int(min(seconds, elapsed + 5, MAX_DURATION))
    visit.measured = True
    visit.save(update_fields=["duration", "measured"])
    return True
