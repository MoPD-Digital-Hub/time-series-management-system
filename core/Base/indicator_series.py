"""An indicator's verified values at every frequency, shaped for its detail page.

The page draws its chart and tables from this, embedded in the HTML, so it needs no second request.
Each series is oldest first. Values that have not been verified are left out, as everywhere else that
shows data to readers.
"""

from ethiopian_date_converter.ethiopian_date_convertor import to_ethiopian, EthDate

from .models import AnnualData, KPIRecord, MonthData, QuarterData

# How many of the newest daily and weekly records the page carries.
RECENT_RECORDS = 120


def _number(value):
    return None if value is None else float(value)


def _ethiopian(day):
    try:
        e = to_ethiopian(EthDate(day.day, day.month, day.year))
        return f"{e.year}-{e.month:02d}-{e.day:02d}"
    except Exception:
        return ""


def indicator_series(indicator) -> dict:
    annual = [
        {
            "label": f"{row.for_datapoint.year_EC}",
            "sub": row.for_datapoint.year_GC or "",
            "value": _number(row.performance),
            "target": _number(row.target),
        }
        for row in AnnualData.objects.filter(indicator=indicator, is_verified=True, for_datapoint__isnull=False)
        .select_related("for_datapoint")
        .order_by("for_datapoint__year_EC")
    ]
    quarterly = [
        {
            "label": f"{row.for_datapoint.year_EC} Q{row.for_quarter.number}",
            "sub": row.for_datapoint.year_GC or "",
            "value": _number(row.performance),
            "target": _number(row.target),
        }
        for row in QuarterData.objects.filter(
            indicator=indicator, is_verified=True, for_datapoint__isnull=False, for_quarter__isnull=False
        )
        .select_related("for_datapoint", "for_quarter")
        .order_by("for_datapoint__year_EC", "for_quarter__number")
    ]
    monthly = [
        {
            "label": f"{row.for_month.month_ENG} {row.for_datapoint.year_EC}",
            "sub": row.for_month.month_AMH or "",
            "value": _number(row.performance),
            "target": _number(row.target),
        }
        for row in MonthData.objects.filter(
            indicator=indicator, is_verified=True, for_datapoint__isnull=False, for_month__isnull=False
        )
        .select_related("for_datapoint", "for_month")
        .order_by("for_datapoint__year_EC", "for_month__number")
    ]

    def records(kind):
        rows = list(
            KPIRecord.objects.filter(indicator=indicator, record_type=kind, is_verified=True).order_by("-date")[
                :RECENT_RECORDS
            ]
        )
        return [
            {
                "label": _ethiopian(row.date) or row.date.isoformat(),
                "sub": row.date.strftime("%d %b %Y"),
                "value": _number(row.performance),
                "target": _number(row.target),
            }
            for row in reversed(rows)
        ]

    return {
        "annual": annual,
        "quarterly": quarterly,
        "monthly": monthly,
        "weekly": records("weekly"),
        "daily": records("daily"),
        "units": {
            "annual": indicator.measurement_units or "",
            "quarterly": indicator.measurement_units_quarter or indicator.measurement_units or "",
            "monthly": indicator.measurement_units_month or indicator.measurement_units or "",
            "weekly": indicator.measurement_units_month or indicator.measurement_units or "",
            "daily": indicator.measurement_units_month or indicator.measurement_units or "",
        },
        # Which way is good: "inc" rising, "dec" falling, anything else neither.
        "direction": indicator.kpi_characteristics or "",
    }
