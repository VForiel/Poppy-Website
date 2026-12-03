"""Calculs de la page Statistiques de l'administration (/gestion/statistiques/).

Le serveur calcule les chiffres et les tableaux (lisibles sans JavaScript) ; les graphiques sont dessinés dans le
navigateur par stats/static/stats/stats.js à partir des mêmes données (`data`, passé avec json_script).
"""

import csv
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Max, Min, OuterRef, Q, Subquery, Sum
from django.db.models.functions import ExtractHour, ExtractIsoWeekDay, TruncDate, TruncMonth, TruncWeek
from django.http import StreamingHttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date

from . import geo
from .models import IpCountry, Visit

PERIODS = [("1", "Aujourd'hui"), ("7", "7 jours"), ("30", "30 jours"), ("90", "3 mois"), ("365", "1 an")]
DIRECT = "direct"
FILTERS = ("periode", "du", "au", "page", "q", "pays", "source", "ip", "session")

# Noms lisibles des provenances les plus courantes (les autres gardent leur nom de domaine).
SOURCES = [
    (r"(^|\.)google\.", "Google"), (r"(^|\.)bing\.com$", "Bing"), (r"(^|\.)duckduckgo\.com$", "DuckDuckGo"),
    (r"(^|\.)qwant\.com$", "Qwant"), (r"(^|\.)ecosia\.org$", "Ecosia"), (r"(^|\.)yahoo\.", "Yahoo"),
    (r"(^|\.)instagram\.com$", "Instagram"), (r"(^|\.)facebook\.com$|^fb\.me$", "Facebook"),
    (r"(^|\.)linkedin\.com$|^lnkd\.in$", "LinkedIn"), (r"^t\.co$|(^|\.)x\.com$|(^|\.)twitter\.com$", "X (Twitter)"),
    (r"(^|\.)whatsapp\.com$", "WhatsApp"), (r"(^|\.)github\.com$", "GitHub"),
    (r"(^|\.)scholar\.google\.", "Google Scholar"), (r"(^|\.)researchgate\.net$", "ResearchGate"),
    (r"(^|\.)chatgpt\.com$|(^|\.)openai\.com$", "ChatGPT"), (r"(^|\.)perplexity\.ai$", "Perplexity"),
]
SOURCES = [(re.compile(pattern), label) for pattern, label in SOURCES]

# Ordre important : Edge et Opera se déclarent aussi « Chrome », Chrome se déclare aussi « Safari ».
BROWSERS = [("Edg", "Edge"), ("OPR", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Instagram", "Instagram (appli)"),
            ("FBAN", "Facebook (appli)"), ("FBAV", "Facebook (appli)"), ("Firefox", "Firefox"), ("FxiOS", "Firefox"),
            ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("Safari", "Safari")]
LANGUAGES = {"fr": "Français", "en": "Anglais", "fa": "Persan"}

WEEKDAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
SESSION_BUCKETS = [(10, "< 10 s"), (30, "10-30 s"), (60, "30 s-1 min"), (180, "1-3 min"), (600, "3-10 min"),
                   (1800, "10-30 min"), (None, "> 30 min")]
PAGE_BUCKETS = [(1, "1 page"), (2, "2 pages"), (3, "3 pages"), (5, "4-5 pages"), (10, "6-10 pages"), (None, "> 10 pages")]


# Libellés ---------------------------------------------------------------------------


def own_hosts(request):
    hosts = {h.lstrip(".").lower() for h in settings.ALLOWED_HOSTS if h and h != "*"}
    hosts.add(request.get_host().split(":")[0].lower())
    return hosts | {f"www.{h}" for h in hosts}


def domain(referer):
    host = (urlsplit(referer or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def source_label(host):
    if host == DIRECT:
        return "Accès direct ou appli"
    for pattern, label in SOURCES:
        if pattern.search(host):
            return label
    return host


def source_of(referer, hosts):
    host = domain(referer)
    return DIRECT if not host or host in hosts else host


def device(agent):
    agent = agent or ""
    if re.search(r"iPad|Tablet|Android(?!.*Mobile)", agent):
        return "Tablette"
    if re.search(r"Mobi|iPhone|Android", agent):
        return "Téléphone"
    return "Ordinateur"


def browser(agent):
    for token, label in BROWSERS:
        if token in (agent or ""):
            return label
    return "Autre"


def language(path):
    return LANGUAGES.get(path.strip("/").split("/")[0], "Accueil (choix de la langue)")


def duration_label(seconds):
    """« 45 s », « 3 min 05 s », « 1 h 12 min » ; tiret si inconnu."""
    if seconds is None or seconds == "":
        return "–"
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min {seconds % 60:02d} s"
    return f"{seconds // 3600} h {seconds % 3600 // 60:02d} min"


def _day(value, end=False):
    day = parse_date(value or "")
    if not day:
        return None
    return timezone.make_aware(datetime.combine(day + timedelta(days=1) if end else day, time.min))


# Filtres ----------------------------------------------------------------------------


def filtered(request):
    """Pages vues correspondant aux filtres de la page : (requête, valeurs des filtres, début, fin, hôtes du site)."""
    values = {key: request.GET.get(key, "").strip() for key in FILTERS}
    start, end = _day(values["du"]), _day(values["au"], end=True)
    if values["session"] or values["ip"]:
        values["periode"] = values["periode"] if values["periode"] in dict(PERIODS) else ""
    if start or end:
        values["periode"] = ""
    elif values["periode"] or not (values["session"] or values["ip"]):
        # une session ou une adresse s'affichent en entier par défaut, le reste sur 30 jours
        values["periode"] = values["periode"] if values["periode"] in dict(PERIODS) else "30"
        today = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        start = today - timedelta(days=int(values["periode"]) - 1)

    visits = Visit.objects.filter(status=200)
    if start:
        visits = visits.filter(time__gte=start)
    if end:
        visits = visits.filter(time__lt=end)
    if values["page"]:
        visits = visits.filter(path=values["page"])
    if values["q"]:
        visits = visits.filter(path__icontains=values["q"])
    if values["ip"]:
        visits = visits.filter(ip=values["ip"])
    if values["session"]:
        visits = visits.filter(session=values["session"])
    if values["pays"] == "--":
        visits = visits.exclude(ip__in=IpCountry.objects.exclude(code="").values("ip"))
    elif values["pays"]:
        visits = visits.filter(ip__in=IpCountry.objects.filter(code=values["pays"]).values("ip"))
    hosts = own_hosts(request)
    if values["source"] == DIRECT:
        internal = Q(referer="")
        for host in hosts:
            internal |= Q(referer__istartswith=f"https://{host}/") | Q(referer__istartswith=f"http://{host}/")
        visits = visits.filter(internal)
    elif values["source"]:
        visits = visits.filter(referer__icontains=values["source"])
    return visits, values, start, end, hosts


# Séries dans le temps ---------------------------------------------------------------


def _series(visits, trunc, first, last, step, label):
    rows = {row["k"].date() if isinstance(row["k"], datetime) else row["k"]: row
            for row in visits.annotate(k=trunc("time")).order_by().values("k").annotate(
                views=Count("id"), visitors=Count("ip", distinct=True), sessions=Count("session", distinct=True),
                time=Avg("duration"))}
    out, current = [], first
    while current <= last:
        row = rows.get(current, {})
        out.append({"key": current.isoformat(), "label": label(current), "views": row.get("views", 0),
                    "visitors": row.get("visitors", 0), "sessions": row.get("sessions", 0),
                    "time": round(row["time"]) if row.get("time") is not None else None})
        current = step(current)
    return out


def _next_month(day):
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def series(visits, start, end):
    days = visits.aggregate(first=Min("time"), last=Max("time"))
    first = timezone.localtime(start).date() if start else (
        timezone.localtime(days["first"]).date() if days["first"] else timezone.localdate())
    if end:
        last = timezone.localtime(end).date() - timedelta(days=1)
    elif start or not days["last"]:
        last = timezone.localdate()
    else:  # session ou réseau affichés en entier : jusqu'à leur dernière visite
        last = timezone.localtime(days["last"]).date()
    first = max(first, last - timedelta(days=400))
    monday = first - timedelta(days=first.weekday())
    return {
        "day": _series(visits, TruncDate, first, last, lambda d: d + timedelta(days=1),
                       lambda d: f"{WEEKDAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"),
        "week": _series(visits, TruncWeek, monday, last, lambda d: d + timedelta(days=7),
                        lambda d: f"sem. du {d.day} {MONTHS[d.month - 1]}"),
        "month": _series(visits, TruncMonth, first.replace(day=1), last, _next_month,
                         lambda d: f"{MONTHS[d.month - 1]} {d.year}"),
    }


def heatmap(visits):
    grid = [[0] * 24 for _ in range(7)]
    for row in (visits.annotate(wd=ExtractIsoWeekDay("time"), h=ExtractHour("time")).order_by()
                .values("wd", "h").annotate(n=Count("id"))):
        grid[row["wd"] - 1][row["h"]] = row["n"]
    return {"days": WEEKDAYS, "grid": grid}


# Classements ------------------------------------------------------------------------


def _avg(total, count):
    return round(total / count) if count else None


def ranks(visits, hosts, query, names):
    """Lignes des classements : libellé, lien de filtre, vues, visiteurs, temps moyen par page (secondes)."""
    def link(key, value):
        return f"?{query}&{urlencode({key: value})}" if query else f"?{urlencode({key: value})}"

    timed = dict(t=Sum("duration"), tn=Count("duration"))
    pages = [{"label": r["path"], "href": link("page", r["path"]), "open": r["path"], "views": r["n"],
              "visitors": r["v"], "time": _avg(r["t"] or 0, r["tn"])}
             for r in visits.order_by().values("path").annotate(n=Count("id"), v=Count("ip", distinct=True), **timed)
             .order_by("-n")[:30]]

    def grouped(field, key_of):
        views, people, total, counted = Counter(), defaultdict(set), Counter(), Counter()
        for value, ip, n, t, tn in (visits.order_by().values(field, "ip").annotate(n=Count("id"), **timed)
                                    .values_list(field, "ip", "n", "t", "tn")):
            key = key_of(value)
            views[key] += n
            people[key].add(ip)
            total[key] += t or 0
            counted[key] += tn
        return [(key, n, len(people[key]), _avg(total[key], counted[key])) for key, n in views.most_common()]

    sources = [{"label": source_label(k), "detail": k if source_label(k) != k and k != DIRECT else "",
                "href": link("source", k), "views": n, "visitors": v, "time": t}
               for k, n, v, t in grouped("referer", lambda r: source_of(r, hosts))[:25]]
    devices = [{"label": k, "views": n, "visitors": v, "time": t} for k, n, v, t in grouped("user_agent", device)]
    browsers = [{"label": k, "views": n, "visitors": v, "time": t} for k, n, v, t in grouped("user_agent", browser)]
    languages = [{"label": k, "views": n, "visitors": v, "time": t} for k, n, v, t in grouped("path", language)]

    country = Subquery(IpCountry.objects.filter(ip=OuterRef("ip")).values("code")[:1])
    countries = [{"label": names.get(r["c"]) or "Inconnu", "href": link("pays", r["c"] or "--"), "views": r["n"],
                  "visitors": r["v"], "time": _avg(r["t"] or 0, r["tn"])}
                 for r in visits.annotate(c=country).order_by().values("c")
                 .annotate(n=Count("id"), v=Count("ip", distinct=True), **timed).order_by("-n")[:25]]
    return {"pages": pages, "sources": sources, "countries": countries, "devices": devices,
            "browsers": browsers, "languages": languages}


# Sessions ---------------------------------------------------------------------------


def _bucket(value, buckets, inclusive=False):
    for limit, label in buckets:
        if limit is None or (value <= limit if inclusive else value < limit):
            return label
    return buckets[-1][1]


def sessions(visits, hosts, names, page_number):
    groups = (visits.order_by().values("session")
              .annotate(start=Min("time"), end=Max("time"), pages=Count("id"), total=Sum("duration"))
              .order_by("-start"))
    count, durations, pages_total, bounces = 0, Counter(), 0, 0
    lengths, totals = Counter(), []
    for pages, total in groups.values_list("pages", "total"):
        count += 1
        pages_total += pages
        bounces += pages == 1
        lengths[_bucket(pages, PAGE_BUCKETS, inclusive=True)] += 1
        if total is not None:
            totals.append(total)
            durations[_bucket(total, SESSION_BUCKETS)] += 1
    summary = {
        "count": count,
        "pages": round(pages_total / count, 1) if count else None,
        "bounce": round(bounces * 100 / count) if count else None,
        "duration": round(sum(totals) / len(totals)) if totals else None,
    }
    charts = {
        "duration": [{"label": label, "views": durations[label]} for _, label in SESSION_BUCKETS],
        "length": [{"label": label, "views": lengths[label]} for _, label in PAGE_BUCKETS],
    }

    paginator = Paginator(groups, 20)
    page = paginator.get_page(page_number)
    keys = [row["session"] for row in page]
    first, last = {}, {}
    for visit in Visit.objects.filter(session__in=keys, status=200).order_by("time"):
        first.setdefault(visit.session, visit)
        last[visit.session] = visit
    rows = []
    for row in page:
        key = row["session"]
        entry, exit_ = first.get(key), last.get(key)
        if entry is None:
            continue
        source = source_of(entry.referer, hosts)
        rows.append({
            "key": key, "href": f"?{urlencode({'session': key})}", "start": row["start"], "pages": row["pages"],
            "duration": row["total"], "entry": entry.path, "exit": exit_.path,
            "ip": entry.ip, "country": names.get(entry.ip, ""), "source": "" if source == DIRECT else source,
            "source_label": "" if source == DIRECT else source_label(source),
            "device": device(entry.user_agent), "browser": browser(entry.user_agent),
        })
    return summary, charts, page, rows


def journey(visits, names, hosts):
    """Parcours d'une session : ses pages dans l'ordre, avec le temps passé sur chacune."""
    steps = list(visits.order_by("time"))
    if not steps:
        return None
    entry = steps[0]
    source = source_of(entry.referer, hosts)
    return {
        "steps": steps, "start": entry.time, "end": steps[-1].time, "total": sum(s.duration or 0 for s in steps),
        "ip": entry.ip, "country": names.get(entry.ip, ""), "referer": entry.referer if source != DIRECT else "",
        "source_label": source_label(source), "device": device(entry.user_agent), "browser": browser(entry.user_agent),
        "agent": entry.user_agent,
    }


# Page -------------------------------------------------------------------------------


def context(request):
    if cache.add("stats-purge", True, 24 * 3600):
        purge()
    visits, values, start, end, hosts = filtered(request)
    ip_names = dict(IpCountry.objects.exclude(code="").values_list("ip", "name"))
    code_names = dict(IpCountry.objects.exclude(code="").values_list("code", "name"))
    query = urlencode({k: v for k, v in values.items() if v})

    totals = visits.aggregate(views=Count("id"), visitors=Count("ip", distinct=True), time=Avg("duration"))
    session_summary, session_charts, session_page, session_rows = sessions(
        visits, hosts, ip_names, request.GET.get("sp"))
    ranked = ranks(visits, hosts, query, code_names)
    external = sum(row["views"] for row in ranked["sources"] if row["label"] != source_label(DIRECT))

    not_found = (Visit.objects.filter(status=404, time__gte=start or timezone.now() - timedelta(days=30))
                 .order_by().values("path").annotate(n=Count("id")).order_by("-n")[:10])

    paginator = Paginator(visits.order_by("-time"), 50)
    page = paginator.get_page(request.GET.get("p"))
    for visit in page:
        visit.country_name = ip_names.get(visit.ip, "")
        source = source_of(visit.referer, hosts)
        visit.source = "" if source == DIRECT else source
        visit.source_label = source_label(source) if visit.source else ""
        visit.device, visit.browser_name = device(visit.user_agent), browser(visit.user_agent)

    geo_ready, geo_date = geo.status()
    downloading = geo.ensure_database()
    data = {
        "series": series(visits, start, end),
        "heat": heatmap(visits),
        "ranks": ranked,
        "sessions": session_charts,
    }
    return {
        "values": values,
        "periods": PERIODS,
        "query": query,
        "filtering": any(values[k] for k in ("page", "q", "pays", "source", "ip", "session", "du", "au")),
        "country_name": code_names.get(values["pays"], "Inconnu" if values["pays"] == "--" else values["pays"]),
        "ip_country": ip_names.get(values["ip"], ""),
        "source_name": source_label(values["source"]) if values["source"] else "",
        "totals": totals,
        "external": external,
        "session_summary": session_summary,
        "session_page": session_page,
        "session_rows": session_rows,
        "journey": journey(visits, ip_names, hosts) if values["session"] else None,
        "ranks": ranked,
        "not_found": not_found,
        "page": page,
        "data": data,
        "geo_ready": geo_ready,
        "geo_date": geo_date,
        "geo_downloading": downloading,
        "geo_unknown": IpCountry.objects.filter(code="").count(),
        "retention": retention_days(),
    }


# Export -----------------------------------------------------------------------------


EXPORT_COLUMNS = ["Date", "Page", "Temps passé (s)", "Temps mesuré", "Session", "Pays", "Provenance",
                  "Page d'origine", "Appareil", "Navigateur", "Navigateur (complet)", "Langues",
                  "Réseau (IP tronquée)"]


class _Echo:
    def write(self, value):
        return value


def _export_rows(request):
    visits, _, _, _, hosts = filtered(request)
    names = dict(IpCountry.objects.values_list("ip", "name"))
    for v in visits.order_by("-time").iterator(chunk_size=2000):
        source = source_of(v.referer, hosts)
        yield [timezone.localtime(v.time).strftime("%d/%m/%Y %H:%M:%S"), v.path,
               "" if v.duration is None else v.duration, "oui" if v.measured else "non", v.session,
               names.get(v.ip, ""), "direct" if source == DIRECT else source_label(source), v.referer,
               device(v.user_agent), browser(v.user_agent), v.user_agent, v.language, v.ip]


def export_response(request):
    """Toutes les pages vues filtrées (sans limite), en CSV (`;`, UTF-8 pour Excel) ou en texte."""
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    fmt = "csv" if request.GET.get("format") == "csv" else "txt"
    if fmt == "csv":
        writer = csv.writer(_Echo(), delimiter=";")

        def lines():
            yield chr(0xFEFF)  # BOM : Excel reconnaît l'UTF-8
            yield writer.writerow(EXPORT_COLUMNS)
            for row in _export_rows(request):
                yield writer.writerow(row)

        response = StreamingHttpResponse(lines(), content_type="text/csv; charset=utf-8")
    else:
        def lines():
            for row in _export_rows(request):
                date_, path, seconds, _, session, country, source, _, dev, nav, _, _, ip = row
                parts = [date_, path, duration_label(seconds if seconds != "" else None), country or "pays inconnu",
                         source, f"{dev} · {nav}", ip, f"session {session}"]
                yield " | ".join(str(p) for p in parts if p) + "\n"

        response = StreamingHttpResponse(lines(), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="statistiques-{stamp}.{fmt}"'
    return response


# Ménage -----------------------------------------------------------------------------


def retention_days():
    return getattr(settings, "STATS_RETENTION_DAYS", 365)


def purge():
    """Efface les pages vues plus vieilles que STATS_RETENTION_DAYS (un an) et le pays des adresses oubliées."""
    limit = timezone.now() - timedelta(days=retention_days())
    removed = Visit.objects.filter(time__lt=limit).delete()[0]
    IpCountry.objects.exclude(ip__in=Visit.objects.values("ip")).delete()
    return removed
