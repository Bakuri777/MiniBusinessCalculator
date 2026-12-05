from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import pandas as pd
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from tourism.models import Currency, OfficeExpense, ServiceTransaction

EMPLOYEES = ["ქეთი", "ლუკა", "სალომე", "ხათუნა", "ციცი"]
INDEX_FILE_PATH = Path(__file__).resolve().parents[2] / "employee_index.json"


def clean_str(val) -> str:
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip()
    if s.lower() in {"nan", "nat", "none"}:
        return ""
    return s


def parse_date(val) -> date | None:
    if val is None or pd.isna(val):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = clean_str(val)
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    parsed = pd.to_datetime(s, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


def parse_decimal(val, default: Decimal | None = Decimal("0.00")) -> Decimal | None:
    if val is None or pd.isna(val):
        return default
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    s = clean_str(val).replace(",", "").replace("₾", "").replace(" ", "")
    if not s or s == "-":
        return default
    try:
        return Decimal(s)
    except InvalidOperation:
        return default


def normalize_currency(val, default: str = Currency.GEL) -> str:
    s = clean_str(val).upper()
    mapping = {
        "GEL": Currency.GEL,
        "ლარი": Currency.GEL,
        "₾": "GEL",
        "USD": Currency.USD,
        "$": "USD",
        "დოლარი": "USD",
        "EUR": "EUR",
        "€": "EUR",
        "ევრო": "EUR",
    }
    return mapping.get(s, default)


def _load_employee_index() -> dict[str, dict[str, list[int]]]:
    base = {emp: {"tx_ids": [], "exp_ids": []} for emp in EMPLOYEES}
    if not INDEX_FILE_PATH.exists():
        return base
    try:
        data = json.loads(INDEX_FILE_PATH.read_text(encoding="utf-8"))
        for emp in EMPLOYEES:
            emp_data = data.get(emp, {})
            base[emp]["tx_ids"] = list(dict.fromkeys(emp_data.get("tx_ids", [])))
            base[emp]["exp_ids"] = list(dict.fromkeys(emp_data.get("exp_ids", [])))
    except Exception:
        pass
    return base


def _save_employee_index(index_data: dict[str, dict[str, list[int]]]) -> None:
    INDEX_FILE_PATH.write_text(
        json.dumps(index_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


class Command(BaseCommand):
    help = "Import ServiceTransaction and OfficeExpense records from Excel and map employee IDs."

    def add_arguments(self, parser):
        parser.add_argument("excel_path", type=str, help="Path to Excel file (e.g. ჯამები 202610.xlsx)")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate and count rows without saving to database",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing records and reset AUTO_INCREMENT to 1 before import",
        )

    def handle(self, *args, **options):
        excel_path = Path(options["excel_path"])
        dry_run = options["dry_run"]
        reset_db = options["reset"]

        if not excel_path.exists():
            raise CommandError(f"ფაილი ვერ მოიძებნა: {excel_path}")

        excel_file = pd.ExcelFile(excel_path)
        sheets_to_read = [s for s in EMPLOYEES if s in excel_file.sheet_names]
        if not sheets_to_read:
            sheets_to_read = excel_file.sheet_names

        tx_created = 0
        exp_created = 0
        skipped_rows = 0

        emp_index = (
            {emp: {"tx_ids": [], "exp_ids": []} for emp in EMPLOYEES}
            if reset_db
            else _load_employee_index()
        )

        with transaction.atomic():
            if reset_db and not dry_run:
                ServiceTransaction.objects.all().delete()
                OfficeExpense.objects.all().delete()
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"ALTER TABLE {ServiceTransaction._meta.db_table} AUTO_INCREMENT = 1;"
                    )
                    cursor.execute(
                        f"ALTER TABLE {OfficeExpense._meta.db_table} AUTO_INCREMENT = 1;"
                    )

            for sheet_name in sheets_to_read:
                df = pd.read_excel(excel_path, sheet_name=sheet_name)
                if df.empty:
                    continue

                emp_key = sheet_name if sheet_name in EMPLOYEES else None

                for _, row in df.iterrows():
                    has_any_tx_or_exp = False

                    # 1. ServiceTransaction
                    tx_date = parse_date(row.get("თარიღი"))
                    full_name = clean_str(row.get("სახელი გვარი"))
                    service = clean_str(row.get("სერვისი"))
                    total_price_gel = parse_decimal(
                        row.get("სრული ღირებულება ლარი"), Decimal("0.00")
                    )
                    paid_amount = parse_decimal(
                        row.get("გადახდილი თანხა"), Decimal("0.00")
                    )
                    payment_currency = normalize_currency(
                        row.get("ვალუტა"), Currency.GEL
                    )
                    payment_type = clean_str(row.get("გადახდის ტიპი")) or None
                    exchange_rate_paid = parse_decimal(
                        row.get("გადახდის კურსი (ლარში)"), Decimal("1.0000")
                    )

                    cost = parse_decimal(row.get("ხარჯი"), Decimal("0.00"))
                    cost_currency = normalize_currency(
                        row.get("ხარჯის ვალუტა") or row.get("ვალუტა.1"), Currency.GEL
                    )
                    purchase_type = clean_str(row.get("ყიდვის ტიპი")) or None
                    exchange_rate_cost = parse_decimal(
                        row.get("ხარჯის კურსი (ლარში)"), Decimal("1.0000")
                    )

                    bonus = parse_decimal(row.get("ბონუსი"), None)
                    phone = clean_str(row.get("ტელ") or row.get("ტელეფონი")) or None
                    raw_note = clean_str(row.get("შენიშვნა")) or None

                    has_tx_data = bool(
                        full_name
                        or service
                        or (total_price_gel and total_price_gel != 0)
                        or (paid_amount and paid_amount != 0)
                        or (cost and cost != 0)
                    )

                    if tx_date and has_tx_data:
                        has_any_tx_or_exp = True
                        if not dry_run:
                            tx_obj = ServiceTransaction.objects.create(
                                date=tx_date,
                                full_name=full_name,
                                service=service,
                                total_price_gel=total_price_gel,
                                paid_amount=paid_amount,
                                payment_currency=payment_currency,
                                payment_type=payment_type,
                                exchange_rate_paid=exchange_rate_paid,
                                cost=cost,
                                cost_currency=cost_currency,
                                purchase_type=purchase_type,
                                exchange_rate_cost=exchange_rate_cost,
                                bonus=bonus,
                                phone=phone,
                                note=raw_note,
                            )
                            if emp_key:
                                emp_index[emp_key]["tx_ids"].append(tx_obj.pk)
                        tx_created += 1

                    # 2. OfficeExpense
                    exp_date = parse_date(row.get("თარიღი.1")) or tx_date
                    office_expense_type = clean_str(row.get("საოფისე ხარჯი")) or None
                    withdrawn_amount = parse_decimal(
                        row.get("გატანილი თანხა"), Decimal("0.00")
                    )
                    withdrawal_currency = normalize_currency(
                        row.get("ვალუტა.2"), Currency.GEL
                    )
                    exchange_rate_withdrawal = parse_decimal(
                        row.get("გატანის კურსი (ლარში)"), Decimal("1.0000")
                    )
                    recipient_name = clean_str(row.get("მიმღების დასახელება")) or None
                    end_of_day_balance = parse_decimal(
                        row.get("სალაროს ნაშთი დღის ბოლოს"), None
                    )
                    balance_currency = normalize_currency(
                        row.get("ვალუტა.3"), Currency.GEL
                    )
                    month_opening_balance = parse_decimal(
                        row.get("თვის საწყისი ნაშთი"), None
                    )
                    raw_exp_note = clean_str(row.get("შენიშვნა.1")) or None

                    has_exp_data = bool(
                        office_expense_type
                        or recipient_name
                        or raw_exp_note
                        or (withdrawn_amount and withdrawn_amount != 0)
                        or (end_of_day_balance is not None)
                        or (month_opening_balance is not None)
                    )

                    if exp_date and has_exp_data:
                        has_any_tx_or_exp = True
                        if not dry_run:
                            exp_obj = OfficeExpense.objects.create(
                                office_expense_type=office_expense_type,
                                date=exp_date,
                                withdrawn_amount=withdrawn_amount,
                                withdrawal_currency=withdrawal_currency,
                                exchange_rate_withdrawal=exchange_rate_withdrawal,
                                recipient_name=recipient_name,
                                end_of_day_balance=end_of_day_balance,
                                balance_currency=balance_currency,
                                month_opening_balance=month_opening_balance,
                                note=raw_exp_note,
                            )
                            if emp_key:
                                emp_index[emp_key]["exp_ids"].append(exp_obj.pk)
                        exp_created += 1

                    if not has_any_tx_or_exp:
                        skipped_rows += 1

            if dry_run:
                transaction.set_rollback(True)
            else:
                _save_employee_index(emp_index)

        mode_label = "[DRY-RUN] " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{mode_label}იმპორტი დასრულდა: ServiceTransaction={tx_created}, "
                f"OfficeExpense={exp_created}, გამოტოვებული ცარიელი სტრიქონები={skipped_rows}."
            )
        )