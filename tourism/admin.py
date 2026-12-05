from datetime import date
from django.contrib import admin
from .models import Employee, OfficeExpense, ServiceTransaction

# ჩასვი თითოეული თანამშრომლის ჩანაწერების (საწყისი, ბოლო) თარიღი
EMPLOYEE_DATE_RANGES: dict[str, tuple[date, date]] = {
    "ქეთი": (date(2026, 10, 1), date(2026, 10, 31)),
    "ლუკა": (date(2026, 10, 1), date(2026, 10, 31)),
    "სალომე": (date(2026, 10, 1), date(2026, 10, 31)),
    "ხათუნა": (date(2026, 10, 1), date(2026, 10, 31)),
    "ციცი": (date(2026, 10, 1), date(2026, 10, 31)),
}


class EmployeeDateFilter(admin.SimpleListFilter):
    title = "თანამშრომელი"
    parameter_name = "employee"

    def lookups(self, request, model_admin):
        return [(emp, emp) for emp in EMPLOYEE_DATE_RANGES]

    def queryset(self, request, queryset):
        emp = self.value()
        if emp in EMPLOYEE_DATE_RANGES:
            start_dt, end_dt = EMPLOYEE_DATE_RANGES[emp]
            return queryset.filter(date__range=(start_dt, end_dt))
        return queryset


@admin.register(ServiceTransaction)
class ServiceTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "date",
        "full_name",
        "service",
        "total_price_gel",
        "total_paid_gel",
        "debt",
        "total_cost_gel",
        "profit",
        "bonus",
        "note",
    )
    list_filter = (EmployeeDateFilter, "date", "payment_currency", "cost_currency")
    search_fields = ("full_name", "service", "note", "phone")
    ordering = ("id",)


@admin.register(OfficeExpense)
class OfficeExpenseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "date",
        "withdrawn_amount",
        "withdrawal_currency",
        "withdrawn_amount_gel",
        "recipient_name",
        "end_of_day_balance",
        "balance_currency",
        "note",
    )
    list_filter = (EmployeeDateFilter, "date", "withdrawal_currency", "balance_currency")
    search_fields = ("recipient_name", "note")
    ordering = ("id",)



@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)
    list_editable = ("is_active",)
