"""Contenu du site, calqué sur les collections Astro de src/content.config.ts.

Chaque modèle sait se présenter comme une entrée de collection Astro (to_entry) : un identifiant
identique à celui que donnait le chargeur glob (« lumosfr » pour projects/lumos.fr.md), les données
du frontmatter avec les mêmes clés, et le corps Markdown.
"""
from django.core.validators import FileExtensionValidator
from django.db import models

LOCALES = [("fr", "Français"), ("en", "English")]
IMAGE_EXTENSIONS = ["webp", "avif", "png", "jpg", "jpeg"]


def lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def clean(data):
    """Retire les champs vides : Astro les veut absents, pas nuls."""
    return {key: value for key, value in data.items() if value not in (None, "")}


def image_path(file_field, path):
    """Image téléversée si elle existe, sinon le chemin saisi (fichier de public/)."""
    return file_field.url if file_field else path


class Entry(models.Model):
    slug = models.SlugField(
        "identifiant", max_length=120,
        help_text="Sert à l'adresse de la page (ex. « lumos » → /fr/projects/lumos/).",
    )
    updated = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        abstract = True

    def entry_id(self):
        return self.slug


class LocalizedEntry(Entry):
    locale = models.CharField("langue", max_length=2, choices=LOCALES, default="fr")
    body = models.TextField("texte (Markdown)", blank=True)

    class Meta:
        abstract = True
        ordering = ["slug", "locale"]
        constraints = [models.UniqueConstraint(fields=["slug", "locale"], name="%(class)s_unique_slug_locale")]

    def entry_id(self):
        # Identifiant du chargeur glob : « lumos.fr » passé par github-slugger donne « lumosfr »
        return f"{self.slug}{self.locale}"

    def __str__(self):
        return f"{self.title} ({self.locale})"


class Project(LocalizedEntry):
    title = models.CharField("titre", max_length=200)
    description = models.TextField("résumé")
    start_date = models.CharField("début", max_length=10, blank=True, help_text="AAAA, AAAA-MM ou AAAA-MM-JJ")
    end_date = models.CharField("fin", max_length=10, blank=True, help_text="AAAA, AAAA-MM ou AAAA-MM-JJ")
    tags = models.TextField("étiquettes", blank=True, help_text="Une par ligne.")
    image = models.CharField(
        "image (chemin)", max_length=300, blank=True,
        help_text="Ex. /images/projects/LUMOS.webp. Ignoré si une image est téléversée.",
    )
    image_file = models.FileField(
        "image (téléversée)", upload_to="projects/", blank=True,
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS)],
        help_text="Préfixer le nom du fichier par IA_ pour une image générée par l'IA.",
    )
    url = models.URLField("lien", blank=True)
    featured = models.BooleanField("mis en avant", default=False)

    class Meta(LocalizedEntry.Meta):
        verbose_name = "projet"

    def to_entry(self):
        data = clean({
            "locale": self.locale,
            "title": self.title,
            "description": self.description,
            "start-date": self.start_date,
            "end-date": self.end_date,
            "image": image_path(self.image_file, self.image),
            "url": self.url,
        })
        data["tags"] = lines(self.tags)
        data["featured"] = self.featured
        return {"id": self.entry_id(), "data": data, "body": self.body}


class Service(LocalizedEntry):
    title = models.CharField("titre", max_length=200)
    description = models.TextField("résumé")
    icon = models.CharField("icône", max_length=40, blank=True)
    order = models.IntegerField("ordre", default=999)
    available = models.BooleanField("disponible", default=True)
    status = models.CharField("statut", max_length=200, blank=True)
    reason = models.CharField("raison (si indisponible)", max_length=300, blank=True)

    class Meta(LocalizedEntry.Meta):
        verbose_name = "expertise"
        ordering = ["order", "slug", "locale"]

    def to_entry(self):
        data = clean({
            "locale": self.locale,
            "title": self.title,
            "description": self.description,
            "icon": self.icon,
            "status": self.status,
            "reason": self.reason,
        })
        data["order"] = self.order
        data["available"] = self.available
        return {"id": self.entry_id(), "data": data, "body": self.body}


class Association(LocalizedEntry):
    title = models.CharField("nom", max_length=200)
    role = models.CharField("rôle", max_length=200)
    description = models.TextField("présentation")
    missions = models.TextField("missions", blank=True, help_text="Une par ligne.")
    quote = models.TextField("citation", blank=True)
    logo = models.CharField("logo (chemin)", max_length=300, blank=True, help_text="Ignoré si un logo est téléversé.")
    logo_file = models.FileField(
        "logo (téléversé)", upload_to="associations/", blank=True,
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS)],
    )
    url = models.URLField("site")
    order = models.IntegerField("ordre", default=999)

    class Meta(LocalizedEntry.Meta):
        verbose_name = "association"
        ordering = ["order", "slug", "locale"]

    def to_entry(self):
        data = clean({
            "locale": self.locale,
            "title": self.title,
            "role": self.role,
            "description": self.description,
            "quote": self.quote,
            "logo": image_path(self.logo_file, self.logo),
            "url": self.url,
        })
        data["missions"] = lines(self.missions)
        data["socialLinks"] = [link.to_data() for link in self.social_links.all()]
        data["order"] = self.order
        return {"id": self.entry_id(), "data": data, "body": self.body}


class SocialLink(models.Model):
    TYPES = [(name, name) for name in ("discord", "instagram", "facebook", "twitter", "website")]

    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name="social_links")
    name = models.CharField("nom", max_length=100)
    url = models.URLField("adresse")
    type = models.CharField("type", max_length=20, choices=TYPES, blank=True)
    position = models.PositiveIntegerField("position", default=0)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "réseau social"
        verbose_name_plural = "réseaux sociaux"

    def to_data(self):
        return clean({"name": self.name, "url": self.url, "type": self.type})

    def __str__(self):
        return self.name


class Publication(Entry):
    TYPES = [
        ("article", "Article"), ("proceedings", "Actes"), ("talk", "Présentation"),
        ("poster", "Poster"), ("thesis", "Thèse"),
    ]
    STATUSES = [
        ("published", "Publié"), ("accepted", "Accepté"), ("submitted", "Soumis"),
        ("in-prep", "En préparation"), ("upcoming", "À venir"),
    ]

    type = models.CharField("type", max_length=20, choices=TYPES)
    title = models.CharField("titre", max_length=300, blank=True)
    authors = models.TextField("auteurs", blank=True, help_text="Un par ligne.")
    venue = models.CharField("revue ou conférence", max_length=300)
    location = models.CharField("ville", max_length=200, blank=True)
    date = models.CharField("date", max_length=10, help_text="AAAA, AAAA-MM ou AAAA-MM-JJ")
    status = models.CharField("statut", max_length=20, choices=STATUSES, blank=True)
    doi = models.CharField("DOI", max_length=200, blank=True)
    arxiv = models.CharField("arXiv", max_length=50, blank=True)
    ads = models.URLField("ADS", blank=True)
    url = models.URLField("lien", blank=True)
    bibtex = models.TextField("BibTeX", blank=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = "publication"
        constraints = [models.UniqueConstraint(fields=["slug"], name="publication_unique_slug")]

    def to_entry(self):
        data = clean({
            "type": self.type,
            "title": self.title,
            "venue": self.venue,
            "location": self.location,
            "date": self.date,
            "status": self.status,
            "doi": self.doi,
            "arxiv": self.arxiv,
            "ads": self.ads,
            "url": self.url,
            "bibtex": self.bibtex,
        })
        data["authors"] = lines(self.authors)
        return {"id": self.entry_id(), "data": data, "body": None}

    def __str__(self):
        return self.title or f"{self.venue} ({self.date})"


# Nom de la collection Astro → modèle
COLLECTIONS = {
    "projects": Project,
    "services": Service,
    "associations": Association,
    "publications": Publication,
}
