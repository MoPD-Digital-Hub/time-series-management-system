import json
import re
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

from Base.models import *
from UserManagement.models import CategoryAssignment


def _number(value):
    """A typed value as a float, None for an emptied box, or ValueError when it is not a number."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    text = str(value).strip()
    if ',' in text:
        # A comma only as a thousands separator (1,234.5). "9,3" could be 9.3 or 93, so it is refused.
        if not re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', text):
            raise ValueError('Not a number')
        text = text.replace(',', '')
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError('Not a number')
    if not number.is_finite():
        raise ValueError('Not a number')
    return float(number)


@login_required
def save_indicator_data_bulk(request):
    """Save values typed on the Data Entry page.

    Body: {"data": [{indicator_id, year_ec, type: annual|quarter|month, quarter_id|month_id,
    field: performance|target (performance when left out), value}]}. An empty value clears that field.

    Who may save: administrators, and category managers and importers for indicators in a category assigned
    to them. A new value from a category manager or an administrator is saved as verified; an importer's
    waits for review, and so does an approved value that an importer changes. A manager's or administrator's
    change leaves a value's verification as it was.
    A row that exists but holds no value yet counts as new.
    """
    user = request.user
    if request.method != "POST":
        return JsonResponse({'success': False, 'message': 'Invalid method'}, status=405)
    if not (user.is_superuser or user.is_category_manager or user.is_importer):
        return JsonResponse({'success': False, 'message': 'You do not have permission to enter data.'}, status=403)

    try:
        data_list = json.loads(request.body or '{}').get('data', [])
    except (ValueError, AttributeError):
        return JsonResponse({'success': False, 'message': 'The request could not be read.'}, status=400)

    allowed = None      # None: every indicator
    if not user.is_superuser:
        assigned = CategoryAssignment.objects.filter(manager=user).values_list('category_id', flat=True)
        allowed = set(Indicator.objects.filter(for_category__in=assigned).values_list('id', flat=True))
    verified_when_new = bool(user.is_category_manager or user.is_superuser)

    results, saved = [], 0
    for item in data_list:
        entry = {'indicator_id': item.get('indicator_id'), 'field': item.get('field') or 'performance', 'ok': False}
        results.append(entry)
        try:
            indicator_id = int(item.get('indicator_id'))
            year_ec = int(item.get('year_ec') or item.get('year_id'))
            field = entry['field']
            if field not in ('performance', 'target'):
                raise ValueError('Unknown field')
            value = _number(item.get('value'))
        except (TypeError, ValueError) as error:
            entry['message'] = 'Not a number' if 'number' in str(error) else 'This value could not be read.'
            continue
        if allowed is not None and indicator_id not in allowed:
            entry['message'] = 'This indicator is not in a category assigned to you.'
            continue
        indicator = Indicator.objects.filter(id=indicator_id).first()
        if indicator is None:
            entry['message'] = 'This indicator no longer exists.'
            continue

        type_ = item.get('type')
        lookup = {'indicator': indicator}
        if type_ == 'annual':
            model = AnnualData
        elif type_ == 'quarter':
            model = QuarterData
            lookup['for_quarter'] = Quarter.objects.filter(id=item.get('quarter_id')).first()
        elif type_ == 'month':
            model = MonthData
            lookup['for_month'] = Month.objects.filter(id=item.get('month_id')).first()
        else:
            entry['message'] = 'Unknown period type.'
            continue
        if None in lookup.values():
            entry['message'] = 'That period does not exist.'
            continue

        # Resolve (or create) the year by Ethiopian year so any year works.
        lookup['for_datapoint'], _ = DataPoint.objects.get_or_create(year_EC=year_ec)
        obj = model.objects.filter(**lookup).order_by('id').first()
        if obj is None:
            if value is None:
                entry.update(ok=True, verified=None, value=None)      # nothing there and nothing to store
                continue
            obj = model(is_verified=verified_when_new, **lookup)
        first_value = field == 'performance' and obj.performance is None and value is not None
        setattr(obj, field, value)
        changed = [field]
        if field == 'performance':
            obj.submitted_by = user
            changed.append('submitted_by')
        if first_value and obj.pk:
            # The row existed but held no value: this counts as a new value.
            obj.is_verified = verified_when_new
            changed.append('is_verified')
        elif field == 'performance' and obj.pk and obj.is_verified and not verified_when_new:
            # An importer changed a figure someone had already approved: it goes back for review.
            obj.is_verified = False
            changed.append('is_verified')
        if obj.pk:
            # Only the field that was typed, so a target saved a moment earlier is never written over; plus the
            # row's "last changed" time, which Quality Control shows as when the value was entered.
            changed += [f.name for f in model._meta.fields if getattr(f, 'auto_now', False)]
            obj.save(update_fields=changed)
        else:
            obj.save()
        saved += 1
        entry.update(ok=True, value=value, verified=obj.is_verified, has_value=obj.performance is not None)

    failed = [r for r in results if not r['ok']]
    return JsonResponse({
        'success': not failed,
        'message': f'{saved} records saved successfully' if not failed else failed[0].get('message', 'Not saved'),
        'results': results,
    })
