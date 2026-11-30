from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path

from sitepages.health import healthz
from sitepages.sitemaps import (
    FragmentSitemap,
    PageSitemap,
    PostSitemap,
    StaticSitemap,
)
from sitepages.views import robots_txt

sitemaps = {
    "posts": PostSitemap,
    "fragments": FragmentSitemap,
    "pages": PageSitemap,
    "static": StaticSitemap,
}

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
    path("django-admin/", admin.site.urls),
    path("admin/", include("crm.urls")),
    path("", include("sitepages.urls")),
]

if settings.FEATURE_GOOGLE_LOGIN:
    urlpatterns.insert(0, path("accounts/", include("allauth.urls")))
