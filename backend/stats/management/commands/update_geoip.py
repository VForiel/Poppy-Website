"""Télécharge la base de pays de DB-IP (IP to Country Lite, CC BY 4.0, mise à jour mensuelle) dans GEOIP_PATH.

    python manage.py update_geoip            # si la base manque ou a plus de 30 jours
    python manage.py update_geoip --force    # dans tous les cas
"""

import gzip
import shutil
import tempfile
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from stats import geo

URL = "https://download.db-ip.com/free/dbip-country-lite-{month}.mmdb.gz"
MAX_AGE_DAYS = 30


def months():
    today = date.today()
    yield today.strftime("%Y-%m")
    yield (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")  # début de mois : pas encore publiée


class Command(BaseCommand):
    help = "Télécharge ou met à jour la base de pays des adresses IP (DB-IP Lite)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true")

    def handle(self, *args, **options):
        target = geo.database_path()
        if (not options["force"] and target.exists()
                and time.time() - target.stat().st_mtime < MAX_AGE_DAYS * 86400):
            self.stdout.write("Base de pays à jour.")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        errors = []
        for month in months():
            url = URL.format(month=month)
            tmp_path = None
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "site-stats"})
                with urllib.request.urlopen(request, timeout=60) as response, \
                        tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as tmp:
                    tmp_path = Path(tmp.name)
                    with gzip.GzipFile(fileobj=response) as unzipped:
                        shutil.copyfileobj(unzipped, tmp)
                import maxminddb

                maxminddb.open_database(str(tmp_path)).close()  # fichier lisible avant de remplacer l'ancien
                tmp_path.replace(target)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{month} : {exc}")
                if tmp_path and tmp_path.exists():
                    tmp_path.unlink()
                continue
            changed = geo.refresh_all()
            self.stdout.write(f"Base de pays {month} installée ({changed} adresse(s) mises à jour).")
            return
        raise CommandError("Téléchargement impossible : " + " ; ".join(errors))
