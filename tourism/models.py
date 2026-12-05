from decimal import Decimal
from django.db import models


class Currency(models.TextChoices):
    GEL = "GEL", "GEL"
    USD = "USD", "USD"
    EUR = "EUR", "EUR"


class ServiceTransaction(models.Model):
    date = models.DateField(verbose_name="თარიღი")
    full_name = models.CharField(max_length=255, verbose_name="სახელი გვარი")
    service = models.CharField(max_length=150, verbose_name="სერვისი")

    total_price_gel = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name="სრული ღირებულება ლარი",
    )
    paid_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="გადახდილი თანხა",
    )
    payment_currency = models.CharField(
        max_length=10,
        choices=Currency.choices,
        default=Currency.GEL,
        verbose_name="ვალუტა",
    )
    payment_type = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name="გადახდის ტიპი",
    )
    exchange_rate_paid = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=Decimal("1.0000"),
        verbose_name="გადახდის კურსი (ლარში)",
    )

    cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="ხარჯი",
    )
    cost_currency = models.CharField(
        max_length=10,
        choices=Currency.choices,
        default=Currency.GEL,
        verbose_name="ხარჯის ვალუტა",
    )
    purchase_type = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name="ყიდვის ტიპი",
    )
    exchange_rate_cost = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=Decimal("1.0000"),
        verbose_name="ხარჯის კურსი (ლარში)",
    )

    bonus = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name="ბონუსი",
    )
    note = models.TextField(
        blank=True,
        null=True,
        verbose_name="შენიშვნა",
    )
    phone = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        verbose_name="ტელ",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ჩანაწერი"
        verbose_name_plural = "ჩანაწერები"
        ordering = ["-date", "-id"]

    @property
    def total_paid_gel(self) -> Decimal:
        """გადახდილი თანხა სულ ლარი"""
        if self.payment_currency == Currency.GEL:
            return self.paid_amount
        return (self.paid_amount * self.exchange_rate_paid).quantize(Decimal("0.01"))

    @property
    def debt(self) -> Decimal:
        """დავალიანება: თუ გადახდილი 0-ია, დავალიანებაც 0.00-ია"""
        if self.paid_amount == Decimal("0.00") or self.total_paid_gel == Decimal("0.00"):
            return Decimal("0.00")
        return self.total_price_gel - self.total_paid_gel

    @property
    def total_cost_gel(self) -> Decimal:
        """სულ ხარჯი ლარი"""
        if self.cost_currency == Currency.GEL:
            return self.cost
        return (self.cost * self.exchange_rate_cost).quantize(Decimal("0.01"))

    @property
    def profit(self) -> Decimal:
        """მოგება"""
        bonus_val = self.bonus or Decimal("0.00")
        return self.total_paid_gel - self.total_cost_gel - bonus_val

    def __str__(self) -> str:
        return f"{self.date} | {self.full_name} | {self.service}"


class OfficeExpense(models.Model):
    office_expense_type = models.CharField(
        max_length=150,
        blank=True,
        null=True,
        verbose_name="საოფისე ხარჯი",
    )
    date = models.DateField(verbose_name="თარიღი")
    withdrawn_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="გატანილი თანხა",
    )
    withdrawal_currency = models.CharField(
        max_length=10,
        choices=Currency.choices,
        default=Currency.GEL,
        verbose_name="ვალუტა",
    )
    exchange_rate_withdrawal = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=Decimal("1.0000"),
        verbose_name="გატანის კურსი (ლარში)",
    )
    recipient_name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="მიმღების დასახელება",
    )
    end_of_day_balance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name="სალაროს ნაშთი დღის ბოლოს",
    )
    balance_currency = models.CharField(
        max_length=10,
        choices=Currency.choices,
        default=Currency.GEL,
        verbose_name="ნაშთის ვალუტა",
    )
    month_opening_balance = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name="თვის საწყისი ნაშთი",
    )
    note = models.TextField(
        blank=True,
        null=True,
        verbose_name="შენიშვნა",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "საოფისე ხარჯი / სალარო"
        verbose_name_plural = "საოფისე ხარჯები / სალარო"
        ordering = ["-date", "-id"]

    @property
    def withdrawn_amount_gel(self) -> Decimal:
        """გატანილი თანხა ლარში"""
        if self.withdrawal_currency == Currency.GEL:
            return self.withdrawn_amount
        return (self.withdrawn_amount * self.exchange_rate_withdrawal).quantize(Decimal("0.01"))

    def __str__(self) -> str:
        label = self.recipient_name or self.office_expense_type or "ჩანაწერი"
        return f"{self.date} | {label} | {self.withdrawn_amount} {self.withdrawal_currency}"

class Employee(models.Model):
    name = models.CharField(max_length=150, unique=True, verbose_name="სახელი გვარი")
    is_active = models.BooleanField(default=True, verbose_name="აქტიური")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "თანამშრომელი"
        verbose_name_plural = "თანამშრომლები"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name