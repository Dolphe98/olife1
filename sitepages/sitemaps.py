from django.contrib.sitemaps import Sitemap

from .models import Fragment, Page, Post


class PostSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return Post.objects.filter(is_published=True)

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return f"/blog/{obj.pk}/"


class FragmentSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.6

    def items(self):
        return Fragment.objects.filter(is_published=True)

    def lastmod(self, obj):
        return obj.created_at

    def location(self, obj):
        return f"/fragments/{obj.slug}/"


class PageSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.5

    def items(self):
        return Page.objects.filter(is_published=True)

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return f"/{obj.slug}/"


class StaticSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        return [
            "/",
            "/fragments/",
            "/blog/",
            "/about/",
            "/contact/",
            "/privacy/",
            "/copyright/",
        ]

    def location(self, obj):
        return obj
