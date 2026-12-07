from django.urls import path
from . import views

app_name = "accounting"

urlpatterns = [
    path("", views.accounting_overview, name="overview"),
    path("<int:year>/", views.accounting_overview, name="overview_year"),
    path("<int:year>/<int:month>/", views.accounting_overview, name="overview_year_month"),
    path("api/overview/", views.accounting_overview_api, name="overview_api"),
    path("api/overview/<int:year>/", views.accounting_overview_api, name="overview_api_year"),
    path("api/overview/<int:year>/<int:month>/", views.accounting_overview_api, name="overview_api_year_month"),
    path("transaction/<int:pk>/update/", views.update_transaction_field, name="update_transaction_field"),
    path("expense/<int:pk>/update/", views.update_expense_field, name="update_expense_field"),
]