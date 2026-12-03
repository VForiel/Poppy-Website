from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Visit

BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


class SeenTests(TestCase):
    def seen(self, agent=BROWSER, ip="203.0.113.57", **fields):
        return self.client.post("/vu/", fields, HTTP_USER_AGENT=agent, HTTP_X_FORWARDED_FOR=f"{ip}, 172.18.0.2")

    def test_page_is_recorded_with_truncated_ip(self):
        response = self.seen(t="abcdefghijkl1234", h="1", p="/fr/portfolio/", r="https://www.google.com/")
        self.assertEqual(response.status_code, 204)
        visit = Visit.objects.get()
        self.assertEqual((visit.path, visit.ip, visit.status), ("/fr/portfolio/", "203.0.113.0", 200))
        self.assertEqual(visit.referer, "https://www.google.com/")

    def test_robots_and_bad_tokens_are_ignored(self):
        self.seen(agent="Googlebot/2.1", t="abcdefghijkl1234", h="1", p="/")
        self.seen(t="court", h="1", p="/")
        self.seen(t="abcdefghijkl9999", h="1", p="https://ailleurs.example/")
        self.assertFalse(Visit.objects.exists())

    def test_same_token_counts_once(self):
        for _ in range(2):
            self.seen(t="abcdefghijkl1234", h="1", p="/")
        self.assertEqual(Visit.objects.count(), 1)

    def test_session_and_duration(self):
        self.seen(t="premierepage0001", h="1", p="/fr/")
        first = Visit.objects.get()
        Visit.objects.filter(pk=first.pk).update(time=timezone.now() - timedelta(seconds=40))
        self.seen(t="deuxiemepage0002", h="1", p="/fr/cv/")
        first.refresh_from_db()
        second = Visit.objects.get(token="deuxiemepage0002")
        self.assertEqual(first.session, second.session)
        self.assertEqual(first.duration, 40)  # estimée d'après la page suivante
        self.seen(t="deuxiemepage0002", s="3")
        second.refresh_from_db()
        self.assertEqual((second.duration, second.measured), (3, True))

    def test_not_found_page(self):
        self.seen(t="introuvable00001", h="1", p="/fr/vieux-lien/", c="404")
        self.assertEqual(Visit.objects.get().status, 404)

    def test_get_is_refused(self):
        self.assertEqual(self.client.get("/vu/").status_code, 405)


# Sans collectstatic (tests, CI) : pas de manifeste des fichiers statiques
@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class StatisticsPageTests(TestCase):
    def test_page_for_superuser(self):
        Visit.objects.create(path="/fr/", ip="203.0.113.0", session="s1", visitor="v1", token="tokentoken0001",
                             duration=12, user_agent=BROWSER)
        self.client.force_login(User.objects.create_superuser("admin", password="x"))
        response = self.client.get("/gestion/statistiques/")
        self.assertContains(response, "Statistiques")
        self.assertContains(response, "/fr/")
        self.assertContains(self.client.get("/gestion/"), "/gestion/statistiques/")
        csv = self.client.get("/gestion/statistiques/?format=csv")
        self.assertIn("/fr/", b"".join(csv.streaming_content).decode())

    def test_page_needs_permission(self):
        self.client.force_login(User.objects.create_user("redac", password="x", is_staff=True))
        self.assertEqual(self.client.get("/gestion/statistiques/").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get("/gestion/statistiques/").status_code, 302)
