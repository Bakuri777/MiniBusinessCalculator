from django.urls import path
from . import views

urlpatterns = [
    path("", views.accounting_overview, name="accounting_overview"),
    path(
        "transactions/<int:pk>/update/",
        views.update_transaction_field,
        name="update_transaction_field",
    ),
    path(
        "expenses/<int:pk>/update/",
        views.update_expense_field,
        name="update_expense_field",
    ),
]