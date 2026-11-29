"""Importe dans la base le contenu Markdown/YAML de src/content (le contenu d'avant Django).

    python manage.py import_content            # ajoute ou met à jour chaque entrée
    python manage.py import_content --if-empty # seulement si la base est vide (au démarrage du conteneur)

Une fois la base remplie, c'est elle qui fait foi : les fichiers de src/content ne servent plus qu'en
développement sans backend (chargeur glob de secours) et à remplir une base neuve.
"""
import datetime
from pathlib import Path

import yaml
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from content.models import COLLECTIONS, SocialLink


def as_text(value):
    """Les dates du frontmatter peuvent être lues par YAML comme dates ou nombres."""
    if value is None:
        return ""
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()[:10]
    return str(value)


def read(path):
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    if path.suffix in (".yaml", ".yml"):
        return yaml.safe_load(text) or {}, ""
    if not text.startswith("---\n"):
        return {}, text
    _, front, body = text.split("---\n", 2)
    return yaml.safe_load(front) or {}, body.lstrip("\n")


def split_name(path):
    """« lumos.fr.md » → (« lumos », « fr ») ; « 2025-witso-leiden.yaml » → (« 2025-witso-leiden », None)."""
    stem = path.name.split(".")
    if len(stem) >= 3 and stem[-2] in ("fr", "en"):
        return ".".join(stem[:-2]), stem[-2]
    return ".".join(stem[:-1]), None


def lines(values):
    return "\n".join(str(value) for value in values or [])


def fields_for(name, data, body):
    if name == "projects":
        return {
            "title": data["title"], "description": data["description"],
            "start_date": as_text(data.get("start-date")), "end_date": as_text(data.get("end-date")),
            "tags": lines(data.get("tags")), "image": data.get("image", ""), "url": data.get("url", ""),
            "featured": data.get("featured", False), "body": body,
        }
    if name == "services":
        return {
            "title": data["title"], "description": data["description"], "icon": data.get("icon", ""),
            "order": data.get("order", 999), "available": data.get("available", True),
            "status": data.get("status", ""), "reason": data.get("reason", ""), "body": body,
        }
    if name == "associations":
        return {
            "title": data["title"], "role": data["role"], "description": data["description"],
            "missions": lines(data.get("missions")), "quote": data.get("quote", ""), "logo": data.get("logo", ""),
            "url": data["url"], "order": data.get("order", 999), "body": body,
        }
    if name == "publications":
        return {
            "type": data["type"], "title": data.get("title", ""), "authors": lines(data.get("authors")),
            "venue": data["venue"], "location": data.get("location", ""), "date": as_text(data["date"]),
            "status": data.get("status", ""), "doi": data.get("doi", ""), "arxiv": as_text(data.get("arxiv")),
            "ads": data.get("ads", ""), "url": data.get("url", ""), "bibtex": data.get("bibtex", ""),
        }
    raise ValueError(name)


class Command(BaseCommand):
    help = "Importe le contenu de src/content dans la base"

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true", help="ne rien faire si la base contient déjà du contenu")
        parser.add_argument("--source", type=Path, default=settings.CONTENT_SEED_DIR)

    @transaction.atomic
    def handle(self, *args, if_empty=False, source=None, **options):
        models = {name: COLLECTIONS[name] for name in settings.CONTENT_COLLECTIONS}
        if if_empty and any(model.objects.exists() for model in models.values()):
            self.stdout.write("contenu déjà présent : import ignoré")
            return
        for name, model in models.items():
            folder = source / name
            count = 0
            for path in sorted(folder.glob("*")) if folder.is_dir() else []:
                if path.suffix not in (".md", ".yaml", ".yml"):
                    continue
                data, body = read(path)
                slug, locale = split_name(path)
                keys = {"slug": slug}
                if name != "publications":
                    keys["locale"] = data.get("locale") or locale or "fr"
                item, _ = model.objects.update_or_create(**keys, defaults=fields_for(name, data, body))
                if name == "associations":
                    item.social_links.all().delete()
                    for position, link in enumerate(data.get("socialLinks") or []):
                        SocialLink.objects.create(
                            association=item, position=position, name=link["name"], url=link["url"],
                            type=link.get("type", ""),
                        )
                count += 1
            self.stdout.write(f"{name} : {count} entrées importées")
