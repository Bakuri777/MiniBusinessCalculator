from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib.auth import login, logout
from django.contrib.auth.forms import UserCreationForm
from django.core.paginator import Paginator
from django.db.models import Case, DecimalField, F, Sum, Value, When
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import (
    Currency,
    Employee,
    Expense,
    Note,
    OfficeNote,
    PaymentType,
    Service,
    ServiceTransaction,
    Withdrawal,
)

ALLOWED_PER_PAGE = [10, 15, "all"]

SORT_MAP = {
    "id": "id",
    "-id": "-id",
    "date": "date",
    "-date": "-date",
}

DEC_FIELD = DecimalField(max_digits=14, decimal_places=2)
RATE_FIELD = DecimalField(max_digits=14, decimal_places=6)
ZERO_DEC = Value(Decimal("0.00"), output_field=DEC_FIELD)
ONE_DEC = Value(Decimal("1.00"), output_field=DEC_FIELD)


@require_POST
def custom_logout(request):
    logout(request)
    return redirect("login")


def is_admin_user(user) -> bool:
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


def get_user_employee(user):
    if not user or not user.is_authenticated:
        return None
    return Employee.objects.filter(user=user, is_active=True).first()


def _resolve_access_scope(request, requested_emp_id: str, requested_emp_name: str):
    """
    აბრუნებს:
    (allowed: bool, is_admin: bool, scoped_emp_id: str, scoped_emp_name: str, visible_employees: list)
    """
    if not request.user.is_authenticated:
        return False, False, "", "", []

    if is_admin_user(request.user):
        all_active = list(Employee.objects.filter(is_active=True).order_by("name", "id"))
        return True, True, requested_emp_id, requested_emp_name, all_active

    emp = get_user_employee(request.user)
    if not emp:
        return False, False, "", "", []

    return True, False, str(emp.pk), "", [emp]


def _can_modify_record_employee(request, record_employee_id) -> bool:
    if is_admin_user(request.user):
        return True
    emp = get_user_employee(request.user)
    return bool(emp and record_employee_id is not None and emp.pk == record_employee_id)


def _access_json_denied(request):
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "message": "საჭიროა ავტორიზაცია."}, status=401)
    return JsonResponse({"ok": False, "message": "წვდომა შეზღუდულია."}, status=403)


def _gel_expr_with_rate(amount_field: str, currency_field: str, rate_field: str):
    amt = Coalesce(F(amount_field), ZERO_DEC, output_field=DEC_FIELD)
    rate = Case(
        When(**{currency_field: Currency.GEL}, then=ONE_DEC),
        default=Coalesce(F(rate_field), ONE_DEC, output_field=RATE_FIELD),
        output_field=RATE_FIELD,
    )
    return Case(
        When(**{currency_field: Currency.GEL}, then=amt),
        default=amt * rate,
        output_field=DEC_FIELD,
    )


def _amount_only_expr(amount_field: str):
    return Coalesce(F(amount_field), ZERO_DEC, output_field=DEC_FIELD)


PAID_GEL_EXPR = _gel_expr_with_rate("paid_amount", "payment_currency", "exchange_rate_paid")
COST_GEL_EXPR = _gel_expr_with_rate("cost", "cost_currency", "exchange_rate_cost")
EXPENSE_GEL_EXPR = _amount_only_expr("amount")
WITHDRAWAL_GEL_EXPR = _gel_expr_with_rate("amount", "currency", "exchange_rate")


def _apply_employee_filter(queryset, employee_id_str: str, employee_name: str):
    if employee_id_str and employee_id_str.isdigit():
        return queryset.filter(customer__employee_id=int(employee_id_str))
    if employee_name:
        return queryset.filter(customer__employee__name=employee_name)
    return queryset


def _apply_date_filter(queryset, year=None, month=None):
    if year:
        queryset = queryset.filter(date__year=int(year))
    if month:
        queryset = queryset.filter(date__month=int(month))
    return queryset


def _fmt_money(val) -> str:
    if val is None:
        return "0.00"
    if isinstance(val, Decimal):
        return f"{val:.2f}"
    return f"{Decimal(str(val)):.2f}"


def _parse_per_page(raw_val: str | None):
    cleaned = (raw_val or "10").strip().lower()
    if cleaned == "all":
        return "all"
    try:
        num = int(cleaned)
    except (TypeError, ValueError):
        return 10
    return num if num in (10, 15) else 10


def _unique_by_name(queryset):
    seen = set()
    result = []
    for obj in queryset.order_by("name", "id"):
        clean = (obj.name or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            result.append(obj)
    return result


def _note_text(note_obj) -> str:
    if not note_obj:
        return ""
    for attr in ("text", "content", "note", "body"):
        val = getattr(note_obj, attr, None)
        if val:
            return str(val).strip()
    return str(note_obj).strip()


def _build_notes_by_customer(notes_queryset) -> dict:
    grouped = {}
    for n in notes_queryset:
        if n.customer_id:
            txt = _note_text(n)
            if txt:
                grouped.setdefault(n.customer_id, []).append(txt)
    return grouped


def _build_combined_rows(tx_list: list, exp_list: list, notes_by_customer: dict) -> list:
    max_len = max(len(tx_list), len(exp_list))
    rows = []
    for i in range(max_len):
        tx_item = tx_list[i] if i < len(tx_list) else None
        exp_item = exp_list[i] if i < len(exp_list) else None

        note_text = ""
        if tx_item and tx_item.customer_id and tx_item.customer_id in notes_by_customer:
            cust_notes = notes_by_customer[tx_item.customer_id]
            if cust_notes:
                note_text = cust_notes[0]
        elif exp_item and exp_item.customer_id and exp_item.customer_id in notes_by_customer:
            cust_notes = notes_by_customer[exp_item.customer_id]
            if cust_notes:
                note_text = cust_notes[0]
        elif exp_item:
            note_text = getattr(exp_item, "note", "") or ""

        rows.append(
            {
                "tx": tx_item,
                "exp": exp_item,
                "note_text": note_text,
            }
        )
    return rows


def _build_query_string(
    selected_employee_id_str: str,
    selected_employee: str,
    sort_key: str,
    per_page,
    extra_params: dict | None = None,
) -> str:
    params = {}
    if selected_employee_id_str:
        params["employee_id"] = selected_employee_id_str
    elif selected_employee:
        params["employee"] = selected_employee
    params["sort"] = sort_key if sort_key in SORT_MAP else "-id"
    params["per_page"] = per_page
    if extra_params:
        for k, v in extra_params.items():
            if v is not None and v != "":
                params[k] = v
    return urlencode(params)


def _build_filtered_summary(
    employee_id: str = "",
    employee_name: str = "",
    year=None,
    month=None,
) -> dict:
    tx_qs = _apply_date_filter(
        _apply_employee_filter(ServiceTransaction.objects.all(), employee_id, employee_name),
        year=year,
        month=month,
    )
    exp_qs = _apply_date_filter(
        _apply_employee_filter(Expense.objects.all(), employee_id, employee_name),
        year=year,
        month=month,
    )
    wdr_qs = _apply_date_filter(
        _apply_employee_filter(Withdrawal.objects.all(), employee_id, employee_name),
        year=year,
        month=month,
    )

    tx_agg = tx_qs.aggregate(
        income=Coalesce(Sum(PAID_GEL_EXPR), ZERO_DEC, output_field=DEC_FIELD),
        cost=Coalesce(Sum(COST_GEL_EXPR), ZERO_DEC, output_field=DEC_FIELD),
    )
    exp_agg = exp_qs.aggregate(
        expenses=Coalesce(Sum(EXPENSE_GEL_EXPR), ZERO_DEC, output_field=DEC_FIELD),
    )
    wdr_agg = wdr_qs.aggregate(
        withdrawn=Coalesce(Sum(WITHDRAWAL_GEL_EXPR), ZERO_DEC, output_field=DEC_FIELD),
    )

    income = tx_agg["income"] or Decimal("0.00")
    cost = tx_agg["cost"] or Decimal("0.00")
    expenses = exp_agg["expenses"] or Decimal("0.00")
    withdrawn = wdr_agg["withdrawn"] or Decimal("0.00")

    diff = income - cost
    net_profit = diff - expenses

    return {
        "income": _fmt_money(income),
        "cost": _fmt_money(cost),
        "diff": _fmt_money(diff),
        "expenses": _fmt_money(expenses),
        "net_profit": _fmt_money(net_profit),
        "withdrawn": _fmt_money(withdrawn),
        "transactions_count": tx_qs.count(),
        "expenses_count": exp_qs.count(),
    }


def _build_employee_sections(
    request,
    employees_list,
    selected_employee_id_str: str,
    selected_employee: str,
    order_field: str,
    sort_key: str,
    per_page,
    year=None,
    month=None,
) -> list:
    if selected_employee_id_str and selected_employee_id_str.isdigit():
        target_employees = [
            e for e in employees_list if str(e.pk) == selected_employee_id_str
        ]
    elif selected_employee:
        target_employees = [
            e for e in employees_list if e.name == selected_employee
        ]
    else:
        target_employees = list(employees_list)

    current_emp_pages = {}
    for emp in target_employees:
        param_name = f"e_page_{emp.pk}"
        try:
            p = int(request.GET.get(param_name) or 1)
        except (TypeError, ValueError):
            p = 1
        current_emp_pages[param_name] = max(1, p)

    sections = []
    for emp in target_employees:
        emp_id_str = str(emp.pk)
        emp_summary = _build_filtered_summary(
            employee_id=emp_id_str,
            employee_name="",
            year=year,
            month=month,
        )

        emp_tx = list(
            _apply_date_filter(
                _apply_employee_filter(
                    ServiceTransaction.objects.select_related(
                        "customer",
                        "customer__employee",
                        "service",
                        "payment_type",
                    ).annotate(
                        paid_amount_gel=PAID_GEL_EXPR,
                        cost_gel=COST_GEL_EXPR,
                    ),
                    emp_id_str,
                    "",
                ),
                year=year,
                month=month,
            ).order_by(order_field, "id")
        )

        emp_exp = list(
            _apply_date_filter(
                _apply_employee_filter(
                    Expense.objects.select_related(
                        "customer",
                        "customer__employee",
                    ).annotate(
                        amount_gel=EXPENSE_GEL_EXPR,
                    ),
                    emp_id_str,
                    "",
                ),
                year=year,
                month=month,
            ).order_by(order_field, "id")
        )

        emp_notes = list(
            _apply_employee_filter(
                Note.objects.select_related("customer", "customer__employee"),
                emp_id_str,
                "",
            ).order_by("id")
        )
        emp_notes_by_customer = _build_notes_by_customer(emp_notes)
        emp_rows = _build_combined_rows(emp_tx, emp_exp, emp_notes_by_customer)

        sec_per_page = max(len(emp_rows), 1) if per_page == "all" else int(per_page)
        param_name = f"e_page_{emp.pk}"
        emp_paginator = Paginator(emp_rows, sec_per_page)
        emp_page_obj = emp_paginator.get_page(current_emp_pages[param_name])
        emp_page_range = emp_paginator.get_elided_page_range(
            number=emp_page_obj.number,
            on_each_side=2,
            on_ends=1,
        )

        base_extra = dict(current_emp_pages)
        main_page_param = request.GET.get("page")
        if main_page_param and main_page_param.isdigit():
            base_extra["page"] = int(main_page_param)

        def _sec_url(target_page: int) -> str:
            q = dict(base_extra)
            q[param_name] = target_page
            return "?" + _build_query_string(
                selected_employee_id_str,
                selected_employee,
                sort_key,
                per_page,
                extra_params=q,
            )

        sections.append(
            {
                "employee": emp,
                "summary": emp_summary,
                "rows": emp_page_obj,
                "page_obj": emp_page_obj,
                "page_range": emp_page_range,
                "param_name": param_name,
                "first_url": _sec_url(1),
                "last_url": _sec_url(emp_paginator.num_pages),
                "prev_url": _sec_url(emp_page_obj.previous_page_number()) if emp_page_obj.has_previous() else None,
                "next_url": _sec_url(emp_page_obj.next_page_number()) if emp_page_obj.has_next() else None,
                "page_urls": [
                    (num, _sec_url(num))
                    for num in emp_page_range
                    if isinstance(num, int)
                ],
                "elided_range": list(emp_page_range),
            }
        )

    return sections


def register(request):
    if request.user.is_authenticated:
        if is_admin_user(request.user) or get_user_employee(request.user):
            return redirect("accounting:overview")
        return render(request, "tourism/no_access.html", status=403)

    if request.method == "POST":
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.is_staff = False
            user.is_superuser = False
            user.save()
            login(request, user)
            return render(request, "tourism/no_access.html", status=403)
    else:
        form = UserCreationForm()

    return render(request, "tourism/register.html", {"form": form})


def accounting_overview(request, year=None, month=None):
    if not request.user.is_authenticated:
        login_url = reverse("login")
        return redirect(f"{login_url}?next={request.get_full_path()}")

    raw_emp_id = (request.GET.get("employee_id") or "").strip()
    raw_emp_name = (request.GET.get("employee") or "").strip()

    allowed, is_admin, emp_id_str, selected_employee, employees = _resolve_access_scope(
        request, raw_emp_id, raw_emp_name
    )
    if not allowed:
        return render(request, "tourism/no_access.html", status=403)

    if not is_admin and employees:
        selected_employee = employees[0].name

    sort_key = (request.GET.get("sort") or "-id").strip()
    order_field = SORT_MAP.get(sort_key, "-id")
    per_page = _parse_per_page(request.GET.get("per_page"))

    try:
        page_num = int(request.GET.get("page") or 1)
    except (TypeError, ValueError):
        page_num = 1
    if page_num < 1:
        page_num = 1

    summary = _build_filtered_summary(
        employee_id=emp_id_str,
        employee_name=selected_employee,
        year=year,
        month=month,
    )

    tx_qs = _apply_date_filter(
        _apply_employee_filter(
            ServiceTransaction.objects.select_related(
                "customer",
                "customer__employee",
                "service",
                "payment_type",
            ).annotate(
                paid_amount_gel=PAID_GEL_EXPR,
                cost_gel=COST_GEL_EXPR,
            ),
            emp_id_str,
            selected_employee,
        ),
        year=year,
        month=month,
    ).order_by(order_field, "id")

    exp_qs = _apply_date_filter(
        _apply_employee_filter(
            Expense.objects.select_related(
                "customer",
                "customer__employee",
            ).annotate(
                amount_gel=EXPENSE_GEL_EXPR,
            ),
            emp_id_str,
            selected_employee,
        ),
        year=year,
        month=month,
    ).order_by(order_field, "id")

    notes_qs = _apply_employee_filter(
        Note.objects.select_related("customer", "customer__employee"),
        emp_id_str,
        selected_employee,
    ).order_by("id")

    office_notes_qs = OfficeNote.objects.all().order_by("id") if is_admin else OfficeNote.objects.none()

    tx_list = list(tx_qs)
    exp_list = list(exp_qs)
    notes_list = list(notes_qs)
    notes_by_customer = _build_notes_by_customer(notes_list)
    combined_rows = _build_combined_rows(tx_list, exp_list, notes_by_customer)

    main_per_page = max(len(combined_rows), 1) if per_page == "all" else int(per_page)
    paginator = Paginator(combined_rows, main_per_page)
    rows_page = paginator.get_page(page_num)
    page_range = paginator.get_elided_page_range(
        number=rows_page.number,
        on_each_side=2,
        on_ends=1,
    )

    main_qs_base = _build_query_string(
        emp_id_str,
        selected_employee,
        sort_key,
        per_page,
        extra_params={
            k: v for k, v in request.GET.items() if k.startswith("e_page_")
        },
    )

    employee_sections = _build_employee_sections(
        request=request,
        employees_list=employees,
        selected_employee_id_str=emp_id_str,
        selected_employee=selected_employee,
        order_field=order_field,
        sort_key=sort_key,
        per_page=per_page,
        year=year,
        month=month,
    )

    currency_choices = [code for code, _ in Currency.choices]

    context = {
        "is_admin": is_admin,
        "employees": employees,
        "selected_employee_id": emp_id_str,
        "selected_employee": selected_employee,
        "selected_year": year,
        "selected_month": month,
        "current_sort": sort_key if sort_key in SORT_MAP else "-id",
        "allowed_per_page": ALLOWED_PER_PAGE,
        "per_page": per_page,
        "summary": summary,
        "rows": rows_page,
        "page_range": page_range,
        "main_qs_base": main_qs_base,
        "employee_sections": employee_sections,
        "notes": notes_list,
        "office_notes": list(office_notes_qs),
        "service_options": _unique_by_name(Service.objects.all()),
        "payment_type_options": _unique_by_name(PaymentType.objects.all()),
        "currency_choices": currency_choices,
    }
    return render(request, "tourism/index.html", context)


def accounting_overview_api(request, year=None, month=None):
    raw_emp_id = (request.GET.get("employee_id") or "").strip()
    raw_emp_name = (request.GET.get("employee") or "").strip()

    allowed, is_admin, emp_id_str, selected_employee, employees = _resolve_access_scope(
        request, raw_emp_id, raw_emp_name
    )
    if not allowed:
        return _access_json_denied(request)

    if not is_admin and employees:
        selected_employee = employees[0].name

    sort_key = (request.GET.get("sort") or "-id").strip()
    order_field = SORT_MAP.get(sort_key, "-id")
    per_page = _parse_per_page(request.GET.get("per_page"))

    summary = _build_filtered_summary(
        employee_id=emp_id_str,
        employee_name=selected_employee,
        year=year,
        month=month,
    )
    sections = _build_employee_sections(
        request=request,
        employees_list=employees,
        selected_employee_id_str=emp_id_str,
        selected_employee=selected_employee,
        order_field=order_field,
        sort_key=sort_key,
        per_page=per_page,
        year=year,
        month=month,
    )

    serialized_sections = [
        {
            "employee_id": sec["employee"].pk,
            "employee_name": sec["employee"].name,
            "summary": sec["summary"],
            "rows_count": len(sec["rows"]),
        }
        for sec in sections
    ]

    return JsonResponse(
        {
            "ok": True,
            "year": year,
            "month": month,
            "selected_employee_id": emp_id_str,
            "selected_employee": selected_employee,
            "summary": summary,
            "sections": serialized_sections,
        }
    )


@require_POST
def update_transaction_field(request, pk: int):
    if not request.user.is_authenticated:
        return _access_json_denied(request)

    tx = get_object_or_404(
        ServiceTransaction.objects.select_related("customer", "customer__employee"),
        pk=pk,
    )
    rec_emp_id = tx.customer.employee_id if tx.customer else None
    if not _can_modify_record_employee(request, rec_emp_id):
        return _access_json_denied(request)

    field = (request.POST.get("field") or "").strip()
    raw_value = (request.POST.get("value") or "").strip()

    try:
        if field == "date":
            tx.date = datetime.strptime(raw_value, "%d/%m/%Y").date()
        elif field == "service":
            tx.service = Service.objects.filter(pk=int(raw_value)).first() if raw_value else None
        elif field == "payment_type":
            tx.payment_type = PaymentType.objects.filter(pk=int(raw_value)).first() if raw_value else None
        elif field == "payment_currency":
            tx.payment_currency = raw_value
        elif field == "cost_currency":
            tx.cost_currency = raw_value
        elif field in {"paid_amount", "exchange_rate_paid", "cost", "exchange_rate_cost"}:
            setattr(tx, field, Decimal(raw_value.replace(",", ".")))
        else:
            return JsonResponse({"ok": False, "message": "უცნობი ველი."}, status=400)

        tx.full_clean()
        tx.save()
    except (ValueError, InvalidOperation, Exception) as exc:
        return JsonResponse({"ok": False, "message": f"შეცდომა: {exc}"}, status=400)

    refreshed = ServiceTransaction.objects.annotate(
        paid_amount_gel=PAID_GEL_EXPR,
        cost_gel=COST_GEL_EXPR,
    ).get(pk=tx.pk)

    if is_admin_user(request.user):
        summary = _build_filtered_summary()
    else:
        emp = get_user_employee(request.user)
        summary = _build_filtered_summary(employee_id=str(emp.pk)) if emp else _build_filtered_summary()

    return JsonResponse(
        {
            "ok": True,
            "message": "ტრანზაქცია განახლდა.",
            "tx": {
                "paid_amount_gel": _fmt_money(refreshed.paid_amount_gel),
                "cost_gel": _fmt_money(refreshed.cost_gel),
            },
            "summary": summary,
        }
    )


@require_POST
def update_expense_field(request, pk: int):
    if not request.user.is_authenticated:
        return _access_json_denied(request)

    exp = get_object_or_404(
        Expense.objects.select_related("customer", "customer__employee"),
        pk=pk,
    )
    rec_emp_id = exp.customer.employee_id if exp.customer else None
    if not _can_modify_record_employee(request, rec_emp_id):
        return _access_json_denied(request)

    field = (request.POST.get("field") or "").strip()
    raw_value = (request.POST.get("value") or "").strip()

    try:
        if field == "description":
            exp.description = raw_value
        elif field == "note":
            if hasattr(exp, "note"):
                exp.note = raw_value
            else:
                return JsonResponse({"ok": False, "message": "შენიშვნის ველი მოდელში ვერ მოიძებნა."}, status=400)
        elif field == "date":
            exp.date = datetime.strptime(raw_value, "%d/%m/%Y").date()
        elif field == "currency":
            exp.currency = raw_value
        elif field == "amount":
            exp.amount = Decimal(raw_value.replace(",", "."))
        else:
            return JsonResponse({"ok": False, "message": "უცნობი ველი."}, status=400)

        exp.full_clean()
        exp.save()
    except (ValueError, InvalidOperation, Exception) as exc:
        return JsonResponse({"ok": False, "message": f"შეცდომა: {exc}"}, status=400)

    refreshed = Expense.objects.annotate(
        amount_gel=EXPENSE_GEL_EXPR,
    ).get(pk=exp.pk)

    if is_admin_user(request.user):
        summary = _build_filtered_summary()
    else:
        emp = get_user_employee(request.user)
        summary = _build_filtered_summary(employee_id=str(emp.pk)) if emp else _build_filtered_summary()

    return JsonResponse(
        {
            "ok": True,
            "message": "ხარჯი განახლდა.",
            "exp": {
                "amount_gel": _fmt_money(refreshed.amount_gel),
            },
            "summary": summary,
        }
    )