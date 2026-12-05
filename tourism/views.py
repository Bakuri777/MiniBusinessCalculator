from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Currency, OfficeExpense, ServiceTransaction

EMPLOYEES = ["ქეთი", "ლუკა", "სალომე", "ხათუნა", "ციცი"]
ALLOWED_PER_PAGE = {10, 25, 50, 100}
INDEX_FILE_PATH = Path(__file__).resolve().parent / "employee_index.json"

SERVICE_CHOICES = [
    "ავიაბილეთი",
    "სასტუმრო",
    "ტრანსფერი",
    "დაზღვევა",
    "ტური",
    "სავიზო",
    "სხვა",
]

PAYMENT_TYPE_CHOICES = [
    "ნაღდი",
    "გადარიცხვა",
    "ტერმინალი",
    "ონლაინ",
]

CURRENCY_CHOICES = [Currency.GEL, Currency.USD, Currency.EUR]


def _parse_decimal(raw_val: str | None, default: Decimal | None = Decimal("0.00")) -> Decimal | None:
    if raw_val is None:
        return default
    s = str(raw_val).strip().replace(",", "").replace("₾", "").replace(" ", "")
    if s == "" or s == "-":
        return default
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _parse_date(raw_val: str | None):
    if not raw_val:
        return None
    s = str(raw_val).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _get_employee_ids(employee: str) -> tuple[list[int], list[int]]:
    if not employee or not INDEX_FILE_PATH.exists():
        return [], []
    try:
        data = json.loads(INDEX_FILE_PATH.read_text(encoding="utf-8"))
        emp_data = data.get(employee, {})
        return emp_data.get("tx_ids", []), emp_data.get("exp_ids", [])
    except Exception:
        return [], []


def _parse_per_page(raw_val: str, default: int = 25) -> int:
    try:
        val = int(raw_val)
        return val if val in ALLOWED_PER_PAGE else default
    except (TypeError, ValueError):
        return default


def _compute_summary(transactions, expenses, total_rows: int = 0) -> dict[str, str]:
    total_price_gel = sum((tx.total_price_gel for tx in transactions), Decimal("0.00"))
    total_paid_gel = sum((tx.total_paid_gel for tx in transactions), Decimal("0.00"))
    total_debt_gel = sum((tx.debt for tx in transactions), Decimal("0.00"))
    total_cost_gel = sum((tx.total_cost_gel for tx in transactions), Decimal("0.00"))
    total_bonus_gel = sum((tx.bonus or Decimal("0.00") for tx in transactions), Decimal("0.00"))
    total_profit_gel = sum((tx.profit for tx in transactions), Decimal("0.00"))
    total_withdrawn_gel = sum((exp.withdrawn_amount_gel for exp in expenses), Decimal("0.00"))
    net_profit_after_office_gel = total_profit_gel - total_withdrawn_gel

    return {
        "total_rows": str(total_rows),
        "transactions_count": str(len(transactions)),
        "expenses_count": str(len(expenses)),
        "total_price_gel": str(total_price_gel),
        "total_paid_gel": str(total_paid_gel),
        "total_debt_gel": str(total_debt_gel),
        "total_cost_gel": str(total_cost_gel),
        "total_bonus_gel": str(total_bonus_gel),
        "total_profit_gel": str(total_profit_gel),
        "total_withdrawn_gel": str(total_withdrawn_gel),
        "net_profit_after_office_gel": str(net_profit_after_office_gel),
    }


def _build_side_by_side_rows(transactions, expenses, order_field: str):
    reverse = order_field.startswith("-")
    key_name = order_field.lstrip("-")

    tx_sorted = sorted(
        transactions,
        key=lambda x: (x.date if key_name == "date" else x.id, x.id),
        reverse=reverse,
    )
    exp_sorted = sorted(
        expenses,
        key=lambda x: (x.date if key_name == "date" else x.id, x.id),
        reverse=reverse,
    )

    max_len = max(len(tx_sorted), len(exp_sorted))
    rows = []
    for idx in range(max_len):
        tx = tx_sorted[idx] if idx < len(tx_sorted) else None
        exp = exp_sorted[idx] if idx < len(exp_sorted) else None
        rows.append({"tx": tx, "exp": exp})
    return rows


def _get_service_options(transactions) -> list[str]:
    options = list(SERVICE_CHOICES)
    seen = set(options)
    for tx in transactions:
        val = (tx.service or "").strip()
        if val and val not in seen:
            seen.add(val)
            options.append(val)
    return options


def _get_payment_type_options(transactions) -> list[str]:
    options = list(PAYMENT_TYPE_CHOICES)
    seen = set(options)
    for tx in transactions:
        val = (tx.payment_type or "").strip()
        if val and val not in seen:
            seen.add(val)
            options.append(val)
    return options


def _is_ajax(request) -> bool:
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


def _redirect_back(request):
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect(reverse("accounting_overview"))


@require_POST
def update_transaction_field(request, pk: int):
    tx = get_object_or_404(ServiceTransaction, pk=pk)
    field_name = request.POST.get("field", "").strip()
    raw_value = request.POST.get("value", "")
    is_ajax = _is_ajax(request)

    allowed_fields = {
        "date",
        "full_name",
        "service",
        "total_price_gel",
        "paid_amount",
        "payment_currency",
        "payment_type",
        "exchange_rate_paid",
        "cost",
        "cost_currency",
        "purchase_type",
        "exchange_rate_cost",
        "bonus",
        "phone",
        "note",
    }

    def fail(msg: str):
        if is_ajax:
            return JsonResponse({"ok": False, "message": msg}, status=400)
        messages.error(request, msg)
        return _redirect_back(request)

    if field_name not in allowed_fields:
        return fail("არასწორი ველი.")

    if field_name == "date":
        parsed_dt = _parse_date(raw_value)
        if not parsed_dt:
            return fail(f"ტრანზაქცია #{tx.pk}: არასწორი თარიღი.")
        tx.date = parsed_dt
    elif field_name in {"full_name", "service"}:
        val = raw_value.strip()
        if not val:
            return fail(f"ტრანზაქცია #{tx.pk}: ეს ველი ცარიელი არ უნდა იყოს.")
        setattr(tx, field_name, val)
    elif field_name in {"payment_currency", "cost_currency"}:
        val = raw_value.strip().upper()
        if val not in CURRENCY_CHOICES:
            return fail(f"ტრანზაქცია #{tx.pk}: არასწორი ვალუტა.")
        setattr(tx, field_name, val)
    elif field_name in {"payment_type", "purchase_type", "phone", "note"}:
        val = raw_value.strip()
        setattr(tx, field_name, val if val else None)
    elif field_name == "bonus":
        parsed_dec = _parse_decimal(raw_value, default=None)
        if raw_value.strip() not in {"", "-"} and parsed_dec is None:
            return fail(f"ტრანზაქცია #{tx.pk}: არასწორი რიცხვი.")
        tx.bonus = parsed_dec
    else:
        default_dec = Decimal("1.0000") if field_name.startswith("exchange_rate_") else Decimal("0.00")
        parsed_dec = _parse_decimal(raw_value, default=default_dec)
        if parsed_dec is None:
            return fail(f"ტრანზაქცია #{tx.pk}: არასწორი რიცხვითი მნიშვნელობა.")
        setattr(tx, field_name, parsed_dec)

    tx.save(update_fields=[field_name, "updated_at"])
    msg = f"ტრანზაქცია #{tx.pk}: ცვლილება შენახულია."

    if is_ajax:
        all_tx = list(ServiceTransaction.objects.all())
        all_exp = list(OfficeExpense.objects.all())
        return JsonResponse(
            {
                "ok": True,
                "message": msg,
                "tx": {
                    "id": tx.pk,
                    "date": tx.date.strftime("%Y-%m-%d"),
                    "full_name": tx.full_name,
                    "service": tx.service,
                    "total_price_gel": str(tx.total_price_gel),
                    "paid_amount": str(tx.paid_amount),
                    "payment_currency": tx.payment_currency,
                    "payment_type": tx.payment_type or "",
                    "exchange_rate_paid": str(tx.exchange_rate_paid),
                    "total_paid_gel": str(tx.total_paid_gel),
                    "debt": str(tx.debt),
                    "cost": str(tx.cost),
                    "cost_currency": tx.cost_currency,
                    "purchase_type": tx.purchase_type or "",
                    "exchange_rate_cost": str(tx.exchange_rate_cost),
                    "total_cost_gel": str(tx.total_cost_gel),
                    "profit": str(tx.profit),
                    "bonus": str(tx.bonus) if tx.bonus is not None else "",
                    "phone": tx.phone or "",
                    "note": tx.note or "",
                },
                "summary": _compute_summary(all_tx, all_exp),
            }
        )

    messages.success(request, msg)
    return _redirect_back(request)


@require_POST
def update_expense_field(request, pk: int):
    exp = get_object_or_404(OfficeExpense, pk=pk)
    field_name = request.POST.get("field", "").strip()
    raw_value = request.POST.get("value", "")
    is_ajax = _is_ajax(request)

    allowed_fields = {
        "office_expense_type",
        "date",
        "withdrawn_amount",
        "withdrawal_currency",
        "exchange_rate_withdrawal",
        "recipient_name",
        "end_of_day_balance",
        "balance_currency",
        "month_opening_balance",
        "note",
    }

    def fail(msg: str):
        if is_ajax:
            return JsonResponse({"ok": False, "message": msg}, status=400)
        messages.error(request, msg)
        return _redirect_back(request)

    if field_name not in allowed_fields:
        return fail("არასწორი ველი.")

    if field_name == "date":
        parsed_dt = _parse_date(raw_value)
        if not parsed_dt:
            return fail(f"ხარჯი #{exp.pk}: არასწორი თარიღი.")
        exp.date = parsed_dt
    elif field_name in {"withdrawal_currency", "balance_currency"}:
        val = raw_value.strip().upper()
        if val not in CURRENCY_CHOICES:
            return fail(f"ხარჯი #{exp.pk}: არასწორი ვალუტა.")
        setattr(exp, field_name, val)
    elif field_name in {"office_expense_type", "recipient_name", "note"}:
        val = raw_value.strip()
        setattr(exp, field_name, val if val else None)
    elif field_name in {"end_of_day_balance", "month_opening_balance"}:
        parsed_dec = _parse_decimal(raw_value, default=None)
        if raw_value.strip() not in {"", "-"} and parsed_dec is None:
            return fail(f"ხარჯი #{exp.pk}: არასწორი რიცხვი.")
        setattr(exp, field_name, parsed_dec)
    else:
        default_dec = Decimal("1.0000") if field_name == "exchange_rate_withdrawal" else Decimal("0.00")
        parsed_dec = _parse_decimal(raw_value, default=default_dec)
        if parsed_dec is None:
            return fail(f"ხარჯი #{exp.pk}: არასწორი რიცხვითი მნიშვნელობა.")
        setattr(exp, field_name, parsed_dec)

    exp.save(update_fields=[field_name, "updated_at"])
    msg = f"ხარჯი #{exp.pk}: ცვლილება შენახულია."

    if is_ajax:
        all_tx = list(ServiceTransaction.objects.all())
        all_exp = list(OfficeExpense.objects.all())
        return JsonResponse(
            {
                "ok": True,
                "message": msg,
                "exp": {
                    "id": exp.pk,
                    "office_expense_type": exp.office_expense_type or "",
                    "date": exp.date.strftime("%Y-%m-%d"),
                    "withdrawn_amount": str(exp.withdrawn_amount),
                    "withdrawal_currency": exp.withdrawal_currency,
                    "exchange_rate_withdrawal": str(exp.exchange_rate_withdrawal),
                    "withdrawn_amount_gel": str(exp.withdrawn_amount_gel),
                    "recipient_name": exp.recipient_name or "",
                    "end_of_day_balance": str(exp.end_of_day_balance) if exp.end_of_day_balance is not None else "",
                    "balance_currency": exp.balance_currency,
                    "month_opening_balance": str(exp.month_opening_balance) if exp.month_opening_balance is not None else "",
                    "note": exp.note or "",
                },
                "summary": _compute_summary(all_tx, all_exp),
            }
        )

    messages.success(request, msg)
    return _redirect_back(request)


def accounting_overview(request):
    selected_employee = request.GET.get("employee", "").strip()
    if selected_employee not in EMPLOYEES:
        selected_employee = ""

    sort_param = request.GET.get("sort", "id")
    allowed_sorts = {
        "id": "id",
        "-id": "-id",
        "date": "date",
        "-date": "-date",
    }
    order_field = allowed_sorts.get(sort_param, "id")

    tx_qs = ServiceTransaction.objects.all()
    exp_qs = OfficeExpense.objects.all()

    if selected_employee:
        tx_ids, exp_ids = _get_employee_ids(selected_employee)
        if tx_ids or exp_ids:
            tx_qs = tx_qs.filter(pk__in=tx_ids)
            exp_qs = exp_qs.filter(pk__in=exp_ids)
        else:
            tx_qs = tx_qs.filter(note__contains=selected_employee)
            exp_qs = exp_qs.filter(note__contains=selected_employee)

    all_transactions = list(tx_qs)
    all_expenses = list(exp_qs)

    combined_rows = _build_side_by_side_rows(all_transactions, all_expenses, order_field)
    summary = _compute_summary(all_transactions, all_expenses, total_rows=len(combined_rows))
    service_options = _get_service_options(all_transactions)
    payment_type_options = _get_payment_type_options(all_transactions)

    per_page = _parse_per_page(request.GET.get("per_page"), default=25)
    paginator = Paginator(combined_rows, per_page)
    rows_page = paginator.get_page(request.GET.get("page"))
    page_range = paginator.get_elided_page_range(
        number=rows_page.number, on_each_side=2, on_ends=1
    )

    base_params = request.GET.copy()
    base_params.pop("page", None)
    base_qs = base_params.urlencode()
    qs_prefix = f"{base_qs}&" if base_qs else ""

    context = {
        "rows": rows_page,
        "page_range": page_range,
        "per_page": per_page,
        "allowed_per_page": [10, 25, 50, 100],
        "employees": EMPLOYEES,
        "selected_employee": selected_employee,
        "service_options": service_options,
        "payment_type_options": payment_type_options,
        "currency_choices": CURRENCY_CHOICES,
        "qs_prefix": qs_prefix,
        "current_sort": order_field,
        "summary": summary,
    }
    return render(request, "tourism/index.html", context)