"""Pays des visiteurs : base « IP to Country Lite » de DB-IP (licence CC BY 4.0), lue sur place avec maxminddb.

Aucune adresse n'est envoyée à un service extérieur : le fichier .mmdb est téléchargé une fois par mois
(commande `update_geoip`, lancée en arrière-plan à l'ouverture de la page Statistiques) dans GEOIP_PATH.
"""

import ipaddress
import logging
import threading
import time
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

from .models import IpCountry

logger = logging.getLogger(__name__)


def anonymize(ip):
    """Tronque l'adresse avant tout enregistrement : /24 en IPv4 (dernier octet à 0), /48 en IPv6.
    Assez pour retrouver le pays, plus assez pour désigner une personne."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    prefix = 24 if address.version == 4 else 48
    return str(ipaddress.ip_network(f"{address}/{prefix}", strict=False).network_address)


def database_path():
    return Path(settings.GEOIP_PATH)


@lru_cache(maxsize=1)
def _reader(path, mtime):
    import maxminddb

    return maxminddb.open_database(path)


def reader():
    path = database_path()
    if not path.exists():
        return None
    return _reader(str(path), path.stat().st_mtime)  # nouveau lecteur quand le fichier change


def lookup(ip):
    """(code, nom en français) du pays de `ip`, ou ("", "") s'il est inconnu."""
    db = reader()
    if db is None or not ip:
        return "", ""
    try:
        record = db.get(ip) or {}
    except ValueError:
        return "", ""
    country = record.get("country") or {}
    names = country.get("names") or {}
    return country.get("iso_code", "") or "", names.get("fr") or names.get("en") or ""


def remember(ip):
    """Note le pays d'une adresse (une requête SQL par adresse et par jour au plus)."""
    key = f"stats-ip:{ip}"
    if not ip or cache.get(key):
        return
    row = IpCountry.objects.filter(ip=ip).first()
    if row is None:
        code, name = lookup(ip)
        IpCountry.objects.get_or_create(ip=ip, defaults={"code": code, "name": name})
    elif not row.code and reader() is not None:  # notée avant l'installation de la base des pays
        row.code, row.name = lookup(ip)
        if row.code:
            row.save(update_fields=["code", "name"])
    cache.set(key, True, 24 * 3600)


def refresh_all():
    """Après une mise à jour de la base : recalcule le pays de toutes les adresses connues."""
    changed = 0
    for row in IpCountry.objects.all().iterator():
        code, name = lookup(row.ip)
        if (code, name) != (row.code, row.name):
            row.code, row.name = code, name
            row.save(update_fields=["code", "name"])
            changed += 1
    return changed


def status():
    """État de la base des pays pour la page Statistiques : (présente, date du fichier ou None)."""
    path = database_path()
    if not path.exists():
        return False, None
    from datetime import datetime

    from django.utils import timezone

    return True, datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.get_current_timezone())


def ensure_database():
    """Base absente ou de plus de 35 jours (pas de cron) : téléchargement en arrière-plan, une fois par
    heure au plus, sans faire attendre la page. Les pays inconnus sont recalculés une fois la base installée."""
    if not getattr(settings, "STATS_GEOIP_AUTO_DOWNLOAD", True):
        return False
    path = database_path()
    if path.exists() and time.time() - path.stat().st_mtime < 35 * 86400:
        return False
    if not cache.add("stats-geoip-download", True, 3600):
        return False

    def run():
        from django.core.management import call_command
        from django.db import connection

        try:
            call_command("update_geoip", force=True)
        except Exception:  # noqa: BLE001
            logger.exception("Téléchargement de la base des pays impossible")
        finally:
            connection.close()

    threading.Thread(target=run, daemon=True).start()
    return True
