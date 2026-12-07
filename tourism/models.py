from decimal import Decimal
from django.db import models
from django.conf import settings





class Currency(models.TextChoices):
    GEL = "GEL", "GEL"
    USD = "USD", "USD"
    EUR = "EUR", "EUR"
    PLN = "PLN", "PLN"
    HUF = "HUF", "HUF"
    TRY = "TRY", "TRY"
    DKK = "DKK", "DKK"
    CZK = "CZK", "CZK"
    QAR = "QAR", "QAR"
    SAR = "SAR", "SAR"
    MDL = "MDL", "MDL"
    GBP = "GBP", "GBP"


class Employee(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_profile",
        verbose_name="მომხმარებელი",
    )
    name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)


class Service(models.Model):
    name = models.CharField(max_length=100)
    total_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )

    def __str__(self):
        return self.name


class Customer(models.Model):
    name = models.CharField(max_length=100)
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="customers",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customers",
    )
    total_paid = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    def __str__(self):
        return self.name


class PaymentType(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="payment_types",
    )
    name = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.customer.name} - {self.name}"


class Debt(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="debts",
    )
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )

    def __str__(self):
        return f"{self.customer.name} - {self.amount} {self.currency}"


class Expense(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="expenses",
    )
    description = models.CharField(max_length=255)
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )
    date = models.DateField()

    def __str__(self):
        return f"{self.customer.name} - {self.description} - {self.amount} {self.currency}"


class ServiceTransaction(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="service_transactions",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_transactions",
    )
    payment_type = models.ForeignKey(
        PaymentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_transactions",
    )
    paid_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    payment_currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )
    exchange_rate_paid = models.DecimalField(
        max_digits=12, decimal_places=4, default=Decimal("1.0000")
    )
    cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    cost_currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )
    exchange_rate_cost = models.DecimalField(
        max_digits=12, decimal_places=4, default=Decimal("1.0000")
    )
    date = models.DateField()

    def __str__(self):
        return f"{self.customer.name} - {self.paid_amount} {self.payment_currency} on {self.date}"


class Note(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="notes",
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer.name} - Note ({self.created_at:%Y-%m-%d})"


class OfficeExpense(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="office_expenses",
    )
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )
    exchange_rate = models.DecimalField(
        max_digits=12, decimal_places=4, default=Decimal("1.0000")
    )
    description = models.TextField(blank=True, default="")
    date = models.DateField()

    def __str__(self):
        return f"{self.customer.name} - {self.amount} {self.currency} on {self.date}"


class Withdrawal(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="withdrawals",
    )
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )
    exchange_rate = models.DecimalField(
        max_digits=12, decimal_places=4, default=Decimal("1.0000")
    )
    date = models.DateField()

    def __str__(self):
        return f"{self.customer.name} - {self.amount} {self.currency} on {self.date}"


class Recipient(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="recipients",
    )
    name = models.CharField(max_length=100)
    bank_account = models.CharField(max_length=50, blank=True, default="")

    def __str__(self):
        return f"{self.customer.name} - {self.name}"


class Cashbox(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="cashboxes",
    )
    name = models.CharField(max_length=100)
    balance = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )

    def __str__(self):
        return f"{self.customer.name} - {self.name} ({self.balance} {self.currency})"


class OfficeNote(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="office_notes",
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer.name} - OfficeNote ({self.created_at:%Y-%m-%d})"


class OpeningBalance(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="opening_balances",
    )
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.GEL
    )
    date = models.DateField()

    def __str__(self):
        return f"{self.customer.name} - {self.amount} {self.currency} on {self.date}"