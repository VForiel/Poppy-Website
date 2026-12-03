from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseNotAllowed
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from . import report, sessions


@csrf_exempt  # appelé par navigator.sendBeacon ; ne fait que noter une page vue ou une durée liée à un jeton
def seen(request):
    """/vu/ : « h » = page restée une seconde à l'écran (on la note), « s » = secondes visibles en la quittant."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    token = request.POST.get("t", "")[:24]
    if request.POST.get("h"):
        status = 404 if request.POST.get("c") == "404" else 200
        sessions.record(request, token, request.POST.get("p", ""), request.POST.get("r", ""), status)
    if request.POST.get("s") is not None:
        sessions.record_time(token, request.POST.get("s"))
    return HttpResponse(status=204)


def statistics(request):
    """/gestion/statistiques/ : page de l'administration (droit « voir page vue »)."""
    if not request.user.has_perm("stats.view_visit"):
        raise PermissionDenied
    if request.GET.get("format") in ("csv", "txt"):
        return report.export_response(request)
    # Sans la barre latérale de l'admin : la page a besoin de toute la largeur
    context = {**admin.site.each_context(request), "is_nav_sidebar_enabled": False, "title": "Statistiques",
               **report.context(request)}
    return render(request, "stats/statistics.html", context)
