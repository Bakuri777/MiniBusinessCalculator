from django.contrib import admin
from django.db.models import Q
from .models import Employee

from .models import (
    Cashbox,
    Customer,
    Debt,
    Employee,
    Expense,
    Note,
    OfficeExpense,
    OfficeNote,
    OpeningBalance,
    PaymentType,
    Recipient,
    Service,
    ServiceTransaction,
    Withdrawal,
)


def _model_has_field(model, field_name: str) -> bool:
    return any(f.name == field_name for f in model._meta.get_fields())


class EmployeeFilter(admin.SimpleListFilter):
    title = "Employee"
    parameter_name = "employee"

    def lookups(self, request, model_admin):
        return [
            (str(emp.id), emp.name)
            for emp in Employee.objects.order_by("name", "id")
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if not value:
            return queryset

        try:
            emp_id = int(value)
        except (TypeError, ValueError):
            return queryset.none()

        model = queryset.model
        q = Q()

        if model is Customer:
            if _model_has_field(model, "employee"):
                q |= Q(employee_id=emp_id)
        else:
            if _model_has_field(model, "employee"):
                q |= Q(employee_id=emp_id)
            if _model_has_field(model, "customer"):
                q |= Q(customer__employee_id=emp_id)

        if not q:
            return queryset.none()

        return queryset.filter(q).distinct()



@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "total_price", "currency")
    list_filter = ("currency",)
    search_fields = ("name",)


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "employee", "service", "total_paid")
    list_filter = (EmployeeFilter, "service")
    search_fields = ("name", "employee__name", "service__name")
    autocomplete_fields = ("employee", "service")


@admin.register(PaymentType)
class PaymentTypeAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "customer", "employee_name")
    list_filter = (EmployeeFilter, "customer")
    search_fields = ("name", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Debt)
class DebtAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "employee_name", "amount", "currency")
    list_filter = (EmployeeFilter, "currency", "customer")
    search_fields = ("customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "employee_name", "description", "amount", "currency", "date")
    list_filter = (EmployeeFilter, "currency", "date", "customer")
    search_fields = ("description", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)
    date_hierarchy = "date"

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(ServiceTransaction)
class ServiceTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "date",
        "customer",
        "employee_name",
        "service",
        "payment_type",
        "paid_amount",
        "payment_currency",
        "cost",
        "cost_currency",
    )
    list_filter = (
        EmployeeFilter,
        "payment_currency",
        "cost_currency",
        "date",
        "service",
        "payment_type",
    )
    search_fields = (
        "customer__name",
        "customer__employee__name",
        "service__name",
        "payment_type__name",
    )
    autocomplete_fields = ("customer", "service", "payment_type")
    date_hierarchy = "date"

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(OfficeExpense)
class OfficeExpenseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "date",
        "customer",
        "employee_name",
        "amount",
        "currency",
        "exchange_rate",
        "description",
    )
    list_filter = (EmployeeFilter, "currency", "date", "customer")
    search_fields = ("description", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)
    date_hierarchy = "date"

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Withdrawal)
class WithdrawalAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "date",
        "customer",
        "employee_name",
        "amount",
        "currency",
        "exchange_rate",
    )
    list_filter = (EmployeeFilter, "currency", "date", "customer")
    search_fields = ("customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)
    date_hierarchy = "date"

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Recipient)
class RecipientAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "bank_account", "customer", "employee_name")
    list_filter = (EmployeeFilter, "customer")
    search_fields = ("name", "bank_account", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Cashbox)
class CashboxAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "customer", "employee_name", "balance", "currency")
    list_filter = (EmployeeFilter, "currency", "customer")
    search_fields = ("name", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(OpeningBalance)
class OpeningBalanceAdmin(admin.ModelAdmin):
    list_display = ("id", "date", "customer", "employee_name", "amount", "currency")
    list_filter = (EmployeeFilter, "currency", "date", "customer")
    search_fields = ("customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)
    date_hierarchy = "date"

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "employee_name", "created_at", "content")
    list_filter = (EmployeeFilter, "created_at", "customer")
    search_fields = ("content", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(OfficeNote)
class OfficeNoteAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "employee_name", "created_at", "content")
    list_filter = (EmployeeFilter, "created_at", "customer")
    search_fields = ("content", "customer__name", "customer__employee__name")
    autocomplete_fields = ("customer",)

    @admin.display(description="Employee", ordering="customer__employee__name")
    def employee_name(self, obj):
        return obj.customer.employee.name if obj.customer and obj.customer.employee else "—"


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "user", "is_active")
    list_display_links = ("id", "name")
    list_filter = ("is_active",)
    search_fields = ("name", "user__username", "user__email")
    autocomplete_fields = ("user",)