from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
import openpyxl
from django.core.management.base import BaseCommand
from django.db import transaction

from tourism.models import (
    Cashbox,
    Currency,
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

MANAGER_SHEETS = ["ქეთი", "ლუკა", "სალომე", "ხათუნა", "ციცი"]
FALLBACK_DATE = date(2026, 10, 1)

CURRENCY_MAP = {
    "GEL": Currency.GEL,
    "ლ": Currency.GEL,
    "₾": Currency.GEL,
    "USD": Currency.USD,
    "$": Currency.USD,
    "EUR": Currency.EUR,
    "€": Currency.EUR,
    "PLN": Currency.PLN,
    "HUF": Currency.HUF,
    "HYF": Currency.HUF,
    "TRY": Currency.TRY,
    "DKK": Currency.DKK,
    "CZK": Currency.CZK,
    "QAR": Currency.QAR,
    "SAR": Currency.SAR,
    "MDL": Currency.MDL,
    "GBP": Currency.GBP,
    "GBR": Currency.GBP,
}


def excel_date_to_number(val) -> Decimal | None:
    """Excel-ში თარიღად ფორმატირებულ რიცხვებს (1900-xx-xx) აბრუნებს რიცხვად."""
    if isinstance(val, datetime):
        if val.year < 2000:
            epoch = datetime(1899, 12, 30)
            days = (val - epoch).days
            if val < datetime(1900, 3, 1):
                days -= 1
            return Decimal(str(days)).quantize(Decimal("0.01"))
    return None


def parse_currency(val) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return Currency.GEL
    raw = str(val).strip()
    if not raw or raw.lower() in ("nan", "none"):
        return Currency.GEL
    return CURRENCY_MAP.get(raw, CURRENCY_MAP.get(raw.upper(), Currency.GEL))


def parse_decimal(val, allow_excel_serial: bool = False) -> Decimal | None:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    if allow_excel_serial and isinstance(val, datetime):
        return excel_date_to_number(val)
    if isinstance(val, (int, float)):
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = (
        str(val)
        .strip()
        .replace("₾", "")
        .replace("ლ", "")
        .replace(" ", "")
        .replace(",", ".")
    )
    if not s or s.lower() in ("nan", "none", "-"):
        return None
    try:
        return Decimal(s).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def parse_str(val) -> str | None:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    s = str(val).strip()
    return s if s and s.lower() not in ("nan", "none") else None


def parse_date(val, default: date | None = None) -> date | None:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    if isinstance(val, datetime):
        return val.date() if val.year >= 2000 else default
    if isinstance(val, date):
        return val if val.year >= 2000 else default
    s = str(val).strip()
    # მაგ. '19,10.26' ან '20,10,,2026'
    nums = re.findall(r"\d+", s)
    if len(nums) >= 3:
        d, m, y = int(nums[0]), int(nums[1]), int(nums[2])
        if y < 100:
            y += 2000
        try:
            if y >= 2000:
                return date(y, m, d)
        except ValueError:
            pass
    return default


def calc_rate(orig_amt: Decimal | None, gel_amt: Decimal | None, currency: str) -> Decimal:
    if currency == Currency.GEL:
        return Decimal("1.0000")
    if orig_amt and orig_amt != 0 and gel_amt is not None:
        return (gel_amt / orig_amt).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return Decimal("1.0000")


class Command(BaseCommand):
    help = "Import data from ჯამები 202610.xlsx into Django database"

    def add_arguments(self, parser):
        parser.add_argument("excel_path", type=str, help="Path to .xlsx file")
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Clear existing imported data before importing",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        excel_path = options["excel_path"]
        wb = openpyxl.load_workbook(excel_path, data_only=True)

        if options["clear"]:
            ServiceTransaction.objects.all().delete()
            Expense.objects.all().delete()
            Debt.objects.all().delete()
            Note.objects.all().delete()
            OfficeExpense.objects.all().delete()
            Withdrawal.objects.all().delete()
            Recipient.objects.all().delete()
            Cashbox.objects.all().delete()
            OfficeNote.objects.all().delete()
            OpeningBalance.objects.all().delete()
            Customer.objects.all().delete()
            self.stdout.write(self.style.WARNING("Cleared existing records."))

        tx_count = 0
        exp_count = 0
        office_count = 0

        for sheet_name in MANAGER_SHEETS:
            if sheet_name not in wb.sheetnames:
                self.stdout.write(self.style.WARNING(f"Sheet '{sheet_name}' not found."))
                continue

            ws = wb[sheet_name]
            employee, _ = Employee.objects.get_or_create(
                name=sheet_name, defaults={"is_active": True}
            )
            sys_customer = self._get_or_create_system_customer(employee)

            # სალაროს ბლოკის საწყისი სვეტის დადგენა (ციცისთან 1 სვეტით მარცხნივაა)
            header_19 = parse_str(ws.cell(1, 19).value) or ""
            has_office_exp_col = "საოფისე" in header_19
            cash_start_col = 20 if has_office_exp_col else 19
            opening_col = cash_start_col + 7

            # საწყისი ნაშთი
            self._import_opening_balance(ws, opening_col, sys_customer)

            cashboxes = {}
            for cur in (Currency.GEL, Currency.EUR, Currency.USD):
                cb, _ = Cashbox.objects.get_or_create(
                    customer=sys_customer,
                    name=f"{sheet_name} - {cur}",
                    currency=cur,
                    defaults={"balance": Decimal("0.00")},
                )
                cashboxes[cur] = cb

            current_tx_date = FALLBACK_DATE
            current_customer = None
            current_cash_date = FALLBACK_DATE

            for r in range(2, ws.max_row + 1):
                # --- მარცხენა ბლოკი: კლიენტები და ტრანზაქციები (სვეტები 1..16) ---
                row_date = parse_date(ws.cell(r, 1).value, default=None)
                if row_date:
                    current_tx_date = row_date

                client_name = parse_str(ws.cell(r, 2).value)
                service_name = parse_str(ws.cell(r, 3).value)
                full_price = parse_decimal(ws.cell(r, 4).value)
                paid_amount = parse_decimal(ws.cell(r, 5).value)
                paid_currency = parse_currency(ws.cell(r, 6).value)
                payment_type_name = parse_str(ws.cell(r, 7).value)
                total_paid_gel = parse_decimal(ws.cell(r, 8).value)
                debt_amount = parse_decimal(ws.cell(r, 9).value)
                cost_amount = parse_decimal(ws.cell(r, 10).value)
                cost_currency = parse_currency(ws.cell(r, 11).value)
                purchase_type = parse_str(ws.cell(r, 12).value)
                total_cost_gel = parse_decimal(ws.cell(r, 13).value)
                note_text = parse_str(ws.cell(r, 16).value)

                has_tx_row = any(
                    v is not None
                    for v in [
                        client_name,
                        service_name,
                        full_price,
                        paid_amount,
                        total_paid_gel,
                        cost_amount,
                        total_cost_gel,
                        note_text,
                    ]
                )

                if has_tx_row:
                    service_obj = None
                    if service_name:
                        service_obj, _ = Service.objects.get_or_create(
                            name=service_name,
                            defaults={
                                "total_price": full_price or Decimal("0.00"),
                                "currency": Currency.GEL,
                            },
                        )

                    if client_name:
                        current_customer, _ = Customer.objects.get_or_create(
                            name=client_name,
                            employee=employee,
                            defaults={
                                "service": service_obj,
                                "total_paid": Decimal("0.00"),
                            },
                        )
                        if service_obj and current_customer.service is None:
                            current_customer.service = service_obj
                            current_customer.save(update_fields=["service"])
                    elif current_customer is None:
                        current_customer = sys_customer

                    payment_type_obj = None
                    if payment_type_name:
                        payment_type_obj, _ = PaymentType.objects.get_or_create(
                            customer=current_customer,
                            name=payment_type_name,
                        )

                    eff_paid = paid_amount if paid_amount is not None else (total_paid_gel or Decimal("0.00"))
                    eff_cost = cost_amount if cost_amount is not None else (total_cost_gel or Decimal("0.00"))

                    rate_paid = calc_rate(eff_paid, total_paid_gel, paid_currency)
                    rate_cost = calc_rate(eff_cost, total_cost_gel, cost_currency)

                    # ვქმნით ტრანზაქციას თუ გადახდა, ხარჯი ან სერვისი არსებობს
                    if any(
                        v is not None and v != Decimal("0.00")
                        for v in [eff_paid, total_paid_gel, eff_cost, total_cost_gel]
                    ) or service_obj is not None:
                        ServiceTransaction.objects.create(
                            customer=current_customer,
                            service=service_obj or current_customer.service,
                            payment_type=payment_type_obj,
                            paid_amount=eff_paid,
                            payment_currency=paid_currency,
                            exchange_rate_paid=rate_paid,
                            cost=eff_cost,
                            cost_currency=cost_currency,
                            exchange_rate_cost=rate_cost,
                            date=current_tx_date,
                        )
                        tx_count += 1

                    if total_paid_gel and total_paid_gel != Decimal("0.00"):
                        current_customer.total_paid += total_paid_gel
                        current_customer.save(update_fields=["total_paid"])

                    if debt_amount and debt_amount != Decimal("0.00"):
                        Debt.objects.create(
                            customer=current_customer,
                            amount=debt_amount,
                            currency=Currency.GEL,
                        )

                    if total_cost_gel and total_cost_gel != Decimal("0.00"):
                        Expense.objects.create(
                            customer=current_customer,
                            description=purchase_type or service_name or "ხარჯი",
                            amount=total_cost_gel,
                            currency=Currency.GEL,
                            date=current_tx_date,
                        )
                        exp_count += 1

                    if note_text:
                        Note.objects.create(
                            customer=current_customer,
                            content=note_text,
                        )

                # --- მარჯვენა ბლოკი: საოფისე ხარჯი და სალარო ---
                c_date = parse_date(ws.cell(r, cash_start_col).value, default=None)
                if c_date:
                    current_cash_date = c_date

                if has_office_exp_col:
                    raw_office = ws.cell(r, 19).value
                    office_note_desc = parse_str(ws.cell(r, cash_start_col + 6).value)
                    office_amt = parse_decimal(raw_office, allow_excel_serial=True)
                    if office_amt is not None and office_amt != Decimal("0.00"):
                        OfficeExpense.objects.create(
                            customer=sys_customer,
                            amount=office_amt,
                            currency=Currency.GEL,
                            exchange_rate=Decimal("1.0000"),
                            description=office_note_desc or "საოფისე ხარჯი",
                            date=current_cash_date,
                        )
                        office_count += 1
                    elif isinstance(raw_office, str) and raw_office.strip():
                        # მაგ. '18,5₾ გადამყვანი'
                        m = re.search(r"(\d+(?:[.,]\d+)?)", raw_office)
                        amt = Decimal(m.group(1).replace(",", ".")) if m else Decimal("0.00")
                        OfficeExpense.objects.create(
                            customer=sys_customer,
                            amount=amt,
                            currency=Currency.GEL,
                            exchange_rate=Decimal("1.0000"),
                            description=raw_office.strip(),
                            date=current_cash_date,
                        )
                        office_count += 1

                wdr_amt = parse_decimal(ws.cell(r, cash_start_col + 1).value, allow_excel_serial=True)
                wdr_curr = parse_currency(ws.cell(r, cash_start_col + 2).value)
                recipient_name = parse_str(ws.cell(r, cash_start_col + 3).value)
                eod_balance = parse_decimal(ws.cell(r, cash_start_col + 4).value)
                eod_curr = parse_currency(ws.cell(r, cash_start_col + 5).value)
                cash_note = parse_str(ws.cell(r, cash_start_col + 6).value)

                if wdr_amt is not None and wdr_amt > Decimal("0.00"):
                    Withdrawal.objects.create(
                        customer=sys_customer,
                        amount=wdr_amt,
                        currency=wdr_curr,
                        exchange_rate=Decimal("1.0000"),
                        date=current_cash_date,
                    )
                    office_count += 1

                if recipient_name:
                    Recipient.objects.get_or_create(
                        customer=sys_customer,
                        name=recipient_name,
                    )

                if eod_balance is not None and eod_curr in cashboxes:
                    cb = cashboxes[eod_curr]
                    cb.balance = eod_balance
                    cb.save(update_fields=["balance"])

                if cash_note:
                    OfficeNote.objects.create(
                        customer=sys_customer,
                        content=cash_note,
                    )

        self.stdout.write(
            self.style.SUCCESS(
                f"იმპორტი დასრულდა! დაემატა: {tx_count} ტრანზაქცია, {exp_count} ხარჯი, {office_count} საოფისე/გატანის ჩანაწერი."
            )
        )

    def _get_or_create_system_customer(self, employee: Employee) -> Customer:
        cust, _ = Customer.objects.get_or_create(
            name=f"ოფისი / სალარო ({employee.name})",
            employee=employee,
            defaults={"total_paid": Decimal("0.00")},
        )
        return cust

    def _import_opening_balance(self, ws, col_idx: int, sys_customer: Customer):
        header_val = str(ws.cell(1, col_idx).value or "")
        cell_val = parse_decimal(ws.cell(2, col_idx).value)
        if cell_val is not None:
            amt = cell_val
        else:
            m = re.search(r"(-?\d+(?:[.,]\d+)?)", header_val)
            amt = Decimal(m.group(1).replace(",", ".")) if m else None

        if amt is not None:
            OpeningBalance.objects.get_or_create(
                customer=sys_customer,
                date=FALLBACK_DATE,
                defaults={"amount": amt, "currency": Currency.GEL},
            )