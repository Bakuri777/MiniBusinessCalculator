from django.urls import path

from . import views

app_name = "accounting"

urlpatterns = [
    path("", views.accounting_overview, name="index"),
    path("overview/", views.accounting_overview, name="overview"),
    path(
        "overview/<int:year>/<int:month>/",
        views.accounting_overview,
        name="overview_by_month",
    ),
    path("api/overview/", views.accounting_overview_api, name="overview_api"),
    path(
        "api/overview/<int:year>/<int:month>/",
        views.accounting_overview_api,
        name="overview_api_by_month",
    ),
    path(
        "transactions/<int:pk>/update-field/",
        views.update_transaction_field,
        name="update_transaction_field",
    ),
    path(
        "expenses/<int:pk>/update-field/",
        views.update_expense_field,
        name="update_expense_field",
    ),
]