"""Quality Control: the queue of values and indicators waiting for a reviewer, and what approving or
sending one back does. A category manager reviews what belongs to their categories; an administrator
reviews everything. Used by views.verification_dashboard and views.bulk_verify.
"""

from django.db.models import Q

from Base.models import AnnualData, Indicator, MonthData, QuarterData
from UserManagement.models import CategoryAssignment

# key: (model, tab label, field holding the period, unit field on the indicator)
KINDS = {
    'annual': (AnnualData, 'Yearly', None, 'measurement_units'),
    'quarter': (QuarterData, 'Quarterly', 'for_quarter', 'measurement_units_quarter'),
    'month': (MonthData, 'Monthly', 'for_month', 'measurement_units_month'),
    'indicator': (Indicator, 'New indicators', None, None),
}


def can_review(user):
    return user.is_authenticated and (user.is_superuser or user.is_category_manager)


def review_categories(user):
    """Ids of the categories a person reviews; None means all of them."""
    if user.is_superuser:
        return None
    return list(CategoryAssignment.objects.filter(manager=user).values_list('category_id', flat=True))


def pending(user, kind, query='', category=None):
    """What is waiting for this reviewer under one tab, newest first. A value is waiting when it has been
    entered and not yet verified; a row whose value was sent back is empty, so it is no longer waiting."""
    model, _, period_field, _ = KINDS[kind]
    scope = review_categories(user)
    prefix = '' if kind == 'indicator' else 'indicator__'
    rows = model.objects.filter(is_verified=False)
    if kind != 'indicator':
        rows = rows.filter(performance__isnull=False, indicator__isnull=False)
    if scope is not None:
        rows = rows.filter(**{f'{prefix}for_category__in': scope})
    if category:
        rows = rows.filter(**{f'{prefix}for_category': category})
    if query:
        rows = rows.filter(Q(**{f'{prefix}title_ENG__icontains': query}) | Q(**{f'{prefix}code__icontains': query}))
    rows = rows.distinct()
    if kind == 'indicator':
        return rows.prefetch_related('for_category').order_by('-id')
    related = ['indicator', 'for_datapoint', 'submitted_by'] + ([period_field] if period_field else [])
    return rows.select_related(*related).order_by('-created_at', '-id')


def counts(user):
    return {kind: pending(user, kind).count() for kind in KINDS}


def describe(rows, kind):
    """Add to each value what a reviewer needs to judge it: its period in words, its unit, and the value
    of the same period a year earlier with the change since."""
    model, _, period_field, unit_field = KINDS[kind]
    rows = list(rows)
    earlier = {}
    wanted = {(r.indicator_id, r.for_datapoint.year_EC - 1) for r in rows if r.for_datapoint_id}
    if wanted:
        fields = ['indicator_id', 'for_datapoint__year_EC', 'performance'] + ([f'{period_field}_id'] if period_field else [])
        for found in model.objects.filter(
            indicator_id__in={w[0] for w in wanted}, for_datapoint__year_EC__in={w[1] for w in wanted},
            performance__isnull=False, is_verified=True,
        ).order_by('id').values(*fields):
            earlier[(found['indicator_id'], found['for_datapoint__year_EC'], found.get(f'{period_field}_id') if period_field else None)] = found['performance']
    for row in rows:
        year = row.for_datapoint.year_EC if row.for_datapoint_id else None
        period = getattr(row, period_field) if period_field else None
        if kind == 'annual':
            row.period_label = f'{year} E.C.' if year else 'No year'
        elif kind == 'quarter':
            row.period_label = f'Q{period.number} {year}' if period and year else 'No period'
        else:
            row.period_label = f'{period.month_ENG} {year}' if period and year else 'No period'
        row.unit = getattr(row.indicator, unit_field, '') or row.indicator.measurement_units or ''
        row.earlier = earlier.get((row.indicator_id, year - 1, period.id if period else None)) if year else None
        row.change = None
        if row.earlier:
            row.change = (row.performance - row.earlier) / abs(row.earlier) * 100
            # A jump this large is usually a typing slip or a wrong unit, so it is pointed out.
            row.unusual = abs(row.change) >= 50
    return rows


def decide(user, kind, ids, action, everything=False, query='', category=None):
    """Approve ('verify') or send back ('reject') rows of one kind, and return how many changed. Only rows
    this person reviews are touched, whatever ids are sent. Sending a value back clears it, so the importer
    sees it as not entered and types it again; an indicator cannot be sent back, only approved or edited.
    Each row is saved on its own so the audit log records who decided."""
    if action == 'reject' and kind == 'indicator':
        return 0
    rows = pending(user, kind, query, category)
    if not everything:
        ids = [int(i) for i in ids if str(i).isdigit()]
        if not ids:
            return 0
        rows = rows.filter(id__in=ids)
    done = 0
    for row in rows.select_related(None).prefetch_related(None).order_by():
        if action == 'reject':
            row.performance = None
            row.save(update_fields=['performance'])
        else:
            row.is_verified = True
            row.save(update_fields=['is_verified'])
        done += 1
    return done
