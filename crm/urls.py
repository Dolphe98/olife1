from django.urls import path

from . import views

app_name = "crm"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("jobs/", views.jobs_list, name="jobs_list"),
    path("jobs/<uuid:job_id>/", views.job_detail, name="job_detail"),
    path("deploys/", views.deploys_list, name="deploys_list"),
    path(
        "deploys/rollback/<int:pr>/",
        views.rollback_action,
        name="rollback_action",
    ),
    path("commands/", views.commands, name="commands"),
]
