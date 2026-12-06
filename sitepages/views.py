import os
import time

from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .models import ContactMessage, Fragment, Post, Subscriber


def _published_posts():
    return Post.objects.filter(is_published=True)


def _published_fragments():
    return Fragment.objects.filter(is_published=True)


@require_GET
def ping(request):
    sha = os.environ.get("RAILWAY_GIT_COMMIT_SHA", "dev")[:7]
    return JsonResponse({"pong": sha, "ts": int(time.time())})


@require_GET
def robots_txt(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /django-admin/",
        "Disallow: /api/",
        "",
        f"Sitemap: {request.build_absolute_uri('/sitemap.xml')}",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


@require_GET
def home(request):
    return render(
        request,
        "sitepages/home.html",
        {
            "latest_fragments": _published_fragments()[:3],
            "latest_posts": _published_posts()[:6],
        },
    )


FRAGMENTS_PAGE_SIZE = 30
FRAGMENTS_BATCH_SIZE = 6
BLOG_PAGE_SIZE = 30
BLOG_BATCH_SIZE = 6

# Atmospheric stills already in static/images (site assets / free-to-use mood plates).
FRAGMENTS_HERO_STILLS = (
    {
        "image": "hero-misty-road.jpg",
        "alt": "A wet road disappearing into fog",
        "date_display": "18 April 2017",
    },
    {
        "image": "hero-moonlit-sea.jpg",
        "alt": "Moonlight on a dark sea",
        "date_display": "12 August 2016",
    },
    {
        "image": "hero-fog-woods.jpg",
        "alt": "Bare trees standing in heavy fog",
        "date_display": "13 November 2017",
    },
    {
        "image": "olife1.comsection1image2.jpg",
        "alt": "Hands held up toward the light",
        "date_display": "3 February 2025",
    },
    {
        "image": "join-path-light.jpg",
        "alt": "A path opening toward light",
        "date_display": "9 January 2024",
    },
    {
        "image": "join-hands-rise.jpg",
        "alt": "Hands rising together",
        "date_display": "22 June 2023",
    },
    {
        "image": "join-sunrise-walk.jpg",
        "alt": "Walking toward sunrise",
        "date_display": "5 September 2022",
    },
    {
        "image": "join-open-road.jpg",
        "alt": "An open road at dusk",
        "date_display": "14 December 2019",
    },
)


@require_GET
def fragments(request):
    try:
        page = max(1, int(request.GET.get("page", "1")))
    except (TypeError, ValueError):
        page = 1

    qs = _published_fragments()
    total = qs.count()
    start = (page - 1) * FRAGMENTS_PAGE_SIZE
    page_fragments = list(qs[start : start + FRAGMENTS_PAGE_SIZE])
    has_next = start + FRAGMENTS_PAGE_SIZE < total
    has_prev = page > 1

    return render(
        request,
        "sitepages/fragments.html",
        {
            "fragments": page_fragments,
            "fragments_page": page,
            "fragments_has_next": has_next,
            "fragments_has_prev": has_prev,
            "fragments_batch_size": FRAGMENTS_BATCH_SIZE,
            "fragments_page_size": FRAGMENTS_PAGE_SIZE,
            "fragments_total": total,
            "hero_stills": FRAGMENTS_HERO_STILLS,
        },
    )


@require_GET
def fragment_detail(request, slug):
    try:
        fragment = _published_fragments().get(slug=slug)
    except Fragment.DoesNotExist as exc:
        raise Http404("Fragment not found.") from exc
    return render(
        request,
        "sitepages/fragment_detail.html",
        {"fragment": fragment},
    )


# Blog landing hero — six stills (questions / deeper path mood).
BLOG_HERO_STILLS = (
    {"image": "Olife1.comBlogposts1e1.png"},
    {"image": "Olife1.comBlogposts1e2.png"},
    {"image": "Olife1.comBlogpostsarticles3s1e2.png"},
    {"image": "hero-misty-road.jpg"},
    {"image": "hero-fog-woods.jpg"},
    {"image": "join-path-light.jpg"},
)


@require_GET
def blog(request):
    try:
        page = max(1, int(request.GET.get("page", "1")))
    except (TypeError, ValueError):
        page = 1

    qs = _published_posts()
    total = qs.count()
    start = (page - 1) * BLOG_PAGE_SIZE
    page_posts = list(qs[start : start + BLOG_PAGE_SIZE])
    has_next = start + BLOG_PAGE_SIZE < total
    has_prev = page > 1

    return render(
        request,
        "sitepages/blog.html",
        {
            "posts": page_posts,
            "blog_page": page,
            "blog_has_next": has_next,
            "blog_has_prev": has_prev,
            "blog_batch_size": BLOG_BATCH_SIZE,
            "blog_page_size": BLOG_PAGE_SIZE,
            "blog_total": total,
            "hero_stills": BLOG_HERO_STILLS,
        },
    )


@require_GET
def blog_post(request, pk):
    try:
        post = _published_posts().get(pk=pk)
    except Post.DoesNotExist as exc:
        raise Http404("Article not found.") from exc
    return render(
        request,
        "sitepages/blog_post.html",
        {
            "post": post,
            "page_title": post.seo_title or post.title,
            "meta_description": post.seo_description or post.excerpt,
            "meta_keywords": post.seo_keywords,
        },
    )


@require_GET
def about(request):
    return render(request, "sitepages/about.html")


@require_http_methods(["GET", "POST"])
def contact(request):
    if request.method == "POST":
        from .turnstile import turnstile_configured, verify_turnstile

        token = request.POST.get("cf-turnstile-response", "")
        remote_ip = request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get(
            "REMOTE_ADDR"
        )
        if turnstile_configured() and not verify_turnstile(token, remote_ip):
            messages.error(
                request,
                "We could not verify this submission. Take a breath and try again.",
            )
            return redirect("contact")

        form_type = request.POST.get("form_type", "contact")
        if form_type == "newsletter" and settings.FEATURE_NEWSLETTER:
            email = (request.POST.get("email") or "").strip().lower()
            if email:
                Subscriber.objects.get_or_create(
                    email=email,
                    defaults={"source": "web", "status": Subscriber.STATUS_ACTIVE},
                )
                messages.success(request, "Thanks for subscribing to Olife.")
            return redirect("contact")

        msg = ContactMessage.objects.create(
            first_name=(request.POST.get("first_name") or "").strip(),
            last_name=(request.POST.get("last_name") or "").strip(),
            email=(request.POST.get("email") or "").strip(),
            phone=(request.POST.get("phone") or "").strip(),
            subject=(request.POST.get("subject") or "").strip() or "Contact",
            body=(request.POST.get("message") or "").strip(),
        )
        if settings.CONTACT_NOTIFY_EMAIL:
            send_mail(
                subject=f"[Olife] {msg.subject}",
                message=(
                    f"From: {msg.first_name} {msg.last_name} <{msg.email}>\n"
                    f"Phone: {msg.phone}\n\n{msg.body}"
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[settings.CONTACT_NOTIFY_EMAIL],
                fail_silently=True,
            )
        messages.success(request, "Message sent. Thank you.")
        return redirect("contact")

    return render(request, "sitepages/contact.html")


@require_GET
def privacy(request):
    return render(request, "sitepages/privacy.html")


@require_GET
def copyright_notice(request):
    return render(request, "sitepages/copyright.html")
