"""Data Entry in Excel: a workbook to download, fill in and send back.

A sheet is the "All periods" grid: one row per indicator, one column per period. A workbook holds one sheet
(Yearly, Quarterly or Monthly) or all three. Period columns are named so they can be read back on their own
("2019", "2019 Q1", "2019 Meskerem"), which means the import needs no telling which template it was given:
it reads every sheet, works out what each column is, and says what it found. A file may be trimmed,
reordered or extended with more periods and still import. Rows are matched by the Indicator ID column, or
by Code when that column has been removed.
"""

import io
import re
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from Base.models import AnnualData, DataPoint, Indicator, Month, MonthData, Quarter, QuarterData
from UserManagement.models import CategoryAssignment

FIXED = ['Indicator ID', 'Code', 'Indicator', 'Unit', 'Category']
MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024
PREVIEW_ROWS = 200       # rows of each sheet shown back before importing
HEAD_FILL = PatternFill('solid', fgColor='E9EEF5')
ENTRY_FILL = PatternFill('solid', fgColor='DFE9FD')
MUTED = Font(color='5D6B7E')
MODELS = {'annual': AnnualData, 'quarter': QuarterData, 'month': MonthData}
KIND_NAMES = {'annual': 'Yearly', 'quarter': 'Quarterly', 'month': 'Monthly'}
HOW_TO = [
    'Type values in the blue period columns, then use "Import Excel" on the Data Entry page.',
    'The import works out by itself whether a sheet is yearly, quarterly or monthly, from its column headings.',
    'Leave a cell empty to leave that value as it is. Empty cells never delete anything.',
    'Do not change the Indicator ID column: it is how each row is matched. Without it, rows are matched by Code.',
    'You may delete rows, period columns or whole sheets you are not filling in.',
    'You may add period columns. Name them like the others: 2019 for a year, 2019 Q1 for a quarter, 2019 Meskerem for a month.',
    'Use a dot for decimals (9.3). A comma is read only as a thousands separator (1,234.5).',
    'Years and months are Ethiopian calendar.',
    'The import shows a preview of every change before anything is saved.',
]


def period_columns(freq, year, quarters, months):
    """The period columns of a sheet: (label, year, period object or None)."""
    if freq == 'annual':
        return [(str(y), y, None) for y in range(year - 4, year + 1)]
    if freq == 'quarterly':
        return [(f'{year} Q{q.number}', year, q) for q in quarters]
    return [(f'{year} {m.month_ENG}', year, m) for m in months]


def build_workbook(sheets, title):
    """sheets: dicts with name, rows (indicator, unit, category), columns (see period_columns) and
    values {(indicator_id, year, period number or None): value}."""
    book = Workbook()
    book.remove(book.active)
    for spec in sheets:
        sheet = book.create_sheet(spec['name'])
        columns = spec['columns']
        sheet.append(FIXED + [label for label, _, _ in columns])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = ENTRY_FILL if cell.column > len(FIXED) else HEAD_FILL
            cell.alignment = Alignment(horizontal='right' if cell.column > len(FIXED) else 'left', vertical='center')
        for row in spec['rows']:
            ind = row['indicator']
            line = [ind.id, ind.code or '', ind.title_ENG, row['unit'], row['category']]
            for _, year, period in columns:
                line.append(spec['values'].get((ind.id, year, period.number if period else None)))
            sheet.append(line)
            sheet.cell(row=sheet.max_row, column=1).font = MUTED
        for index, width in enumerate([12, 12, 46, 20, 24] + [14] * len(columns), start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = sheet.cell(row=2, column=len(FIXED) + 1)
        sheet.row_dimensions[1].height = 22

    notes = book.create_sheet('How to use')
    notes.append([title])
    notes.append([''])
    for line in HOW_TO:
        notes.append([line])
    notes['A1'].font = Font(bold=True, size=13)
    notes.column_dimensions['A'].width = 124

    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _number(value):
    """A cell as a float; None when empty; ValueError when it is not a number."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text in ('', '-', '–'):
        return None
    if ',' in text:
        # A comma only as a thousands separator (1,234.5). "9,3" could be 9.3 or 93, so it is refused.
        if not re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', text):
            raise ValueError(f'"{text[:24]}" is unclear: use a dot for decimals, like 9.3')
        text = text.replace(',', '')
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError(f'"{str(value)[:24]}" is not a number')
    if not number.is_finite():
        raise ValueError('not a number')
    return float(number)


def _describe(period_cols):
    """What a sheet's period columns cover, in words: "Monthly, 2019 E.C. (12 periods)"."""
    parts = []
    for kind in ('annual', 'quarter', 'month'):
        years = sorted({c[3] for c in period_cols if c[2] == kind})
        count = sum(1 for c in period_cols if c[2] == kind)
        if not years:
            continue
        span = str(years[0]) if len(years) == 1 else f'{years[0]} to {years[-1]}'
        parts.append(f'{KIND_NAMES[kind]}, {span} E.C. ({count} period{"" if count == 1 else "s"})')
    return '; '.join(parts)


def _read_sheet(sheet, result, user_allowed, quarters, months, prefix):
    """Read one sheet into `result`. Returns False when the sheet is not a data sheet at all."""
    rows = sheet.iter_rows(values_only=True)
    header = next(rows, None)
    if not header:
        return False
    id_col = code_col = None
    period_cols = []       # (column index, label, kind, year, period object)
    skipped = []
    for index, raw in enumerate(header):
        label = str(raw).strip() if raw is not None else ''
        low = label.lower()
        if low == 'indicator id':
            id_col = index
        elif low == 'code':
            code_col = index
        elif low in ('indicator', 'unit', 'category', ''):
            continue
        else:
            match = re.fullmatch(r'(\d{4})(?:\.0)?(?:\s+(.+))?', label)
            year, part = (int(match.group(1)), (match.group(2) or '').strip().lower()) if match else (None, '')
            if match and not part:
                period_cols.append((index, label, 'annual', year, None))
            elif match and re.fullmatch(r'q[1-4]', part) and int(part[1]) in quarters:
                period_cols.append((index, label, 'quarter', year, quarters[int(part[1])]))
            elif match and part in months:
                period_cols.append((index, label, 'month', year, months[part]))
            else:
                skipped.append(label)
    if id_col is None and code_col is None:
        return False       # an instructions sheet, or something else entirely
    if not period_cols:
        result['errors'].append({'cell': f'{prefix}Row 1', 'message': 'No period columns were found. Name them like 2019, 2019 Q1 or 2019 Meskerem.'})
        return True
    for label in skipped:
        result['notes'].append(f'{prefix}Column "{label}" is not a period and was skipped.')
    result['periods'] += [label for _, label, _, _, _ in period_cols]

    # Read the cells first, then look everything up in a few queries.
    wanted = []        # (row number, column letter, indicator key, kind, year, period, value, column index)
    shown = {}         # row number -> {'key', 'cells': {column index: [state, value, old, message]}} for the preview
    for number, row in enumerate(rows, start=2):
        if number > MAX_ROWS + 1:
            result['notes'].append(f'{prefix}Only the first {MAX_ROWS} rows were read.')
            break
        key = None
        if id_col is not None and id_col < len(row) and row[id_col] not in (None, ''):
            try:
                key = ('id', int(float(row[id_col])))
            except (TypeError, ValueError):
                result['errors'].append({'cell': f'{prefix}{get_column_letter(id_col + 1)}{number}', 'message': 'The Indicator ID is not a number.'})
                continue
        elif code_col is not None and code_col < len(row) and row[code_col] not in (None, ''):
            key = ('code', str(row[code_col]).strip())
        if key is None:
            continue       # an empty row
        keep = shown.setdefault(number, {'key': key, 'cells': {}, 'problem': ''}) if len(shown) < PREVIEW_ROWS else None
        for index, _, kind, year, period in period_cols:
            if index >= len(row):
                continue
            try:
                value = _number(row[index])
            except ValueError as error:
                message = str(error).capitalize() + '.'
                result['errors'].append({'cell': f'{prefix}{get_column_letter(index + 1)}{number}', 'message': message})
                if keep is not None:
                    keep['cells'][index] = ['error', str(row[index])[:16], None, message]
                continue
            if value is not None:
                wanted.append((number, get_column_letter(index + 1), key, kind, year, period, value, index))

    by_id = Indicator.objects.in_bulk({w[2][1] for w in wanted if w[2][0] == 'id'} | {r['key'][1] for r in shown.values() if r['key'][0] == 'id'})
    by_code = {i.code: i for i in Indicator.objects.filter(code__in={w[2][1] for w in wanted if w[2][0] == 'code'} | {r['key'][1] for r in shown.values() if r['key'][0] == 'code'})}
    find = lambda key: by_id.get(key[1]) if key[0] == 'id' else by_code.get(key[1])   # noqa: E731
    existing = {}
    for kind, model in MODELS.items():
        pairs = {(ind.id, w[4]) for w in wanted if w[3] == kind for ind in [find(w[2])] if ind}
        if not pairs:
            continue
        fields = ['id', 'indicator_id', 'for_datapoint__year_EC', 'performance']
        if kind == 'quarter':
            fields.append('for_quarter_id')
        elif kind == 'month':
            fields.append('for_month_id')
        for found in model.objects.filter(indicator_id__in={p[0] for p in pairs}, for_datapoint__year_EC__in={p[1] for p in pairs}).order_by('-id').values(*fields):
            period_id = found.get('for_quarter_id') or found.get('for_month_id')
            existing[(kind, found['indicator_id'], found['for_datapoint__year_EC'], period_id)] = found

    refused = set()
    for number, letter, key, kind, year, period, value, index in wanted:
        ind = find(key)
        problem = ''
        if ind is None:
            problem = f'No indicator with {"ID" if key[0] == "id" else "code"} {key[1]}.'
        elif user_allowed is not None and ind.id not in user_allowed:
            problem = f'{ind.title_ENG} is not in a category assigned to you.'
        if problem:
            if number not in refused:
                refused.add(number)
                result['errors'].append({'cell': f'{prefix}Row {number}', 'message': problem})
            if number in shown:
                shown[number]['problem'] = problem
                shown[number]['cells'][index] = ['error', value, None, problem]
            continue
        result['seen'].add(ind.id)
        found = existing.get((kind, ind.id, year, period.id if period else None))
        old = found['performance'] if found else None
        if old is not None and abs(old - round(value, 2)) < 1e-9:
            result['unchanged'] += 1
            if number in shown:
                shown[number]['cells'][index] = ['same', value, old, '']
            continue
        result['new' if old is None else 'changed'] += 1
        if number in shown:
            shown[number]['cells'][index] = ['new' if old is None else 'changed', value, old, '']
        result['changes'].append({
            'cell': f'{prefix}{letter}{number}', 'indicator': ind, 'kind': kind, 'year': year, 'period': period,
            'row_id': found['id'] if found else None, 'old': old, 'value': value,
        })

    # The sheet as it was read, for the preview: the period columns that hold anything, row by row.
    used = [c for c in period_cols if any(c[0] in row['cells'] for row in shown.values())]
    preview_rows = []
    for number, row in sorted(shown.items()):
        if not row['cells']:
            continue
        ind = find(row['key'])
        preview_rows.append({
            'row': number,
            'indicator': ind.title_ENG if ind else f'{"ID" if row["key"][0] == "id" else "Code"} {row["key"][1]}',
            'code': (ind.code or '') if ind else '',
            'problem': row['problem'],
            'cells': [row['cells'].get(c[0]) for c in used],
        })
    result['sheets'].append({
        'name': sheet.title,
        'covers': _describe(period_cols),
        'columns': [label for _, label, _, _, _ in used],
        'rows': preview_rows,
        'more': max(0, len({w[0] for w in wanted}) - len(shown)),
    })
    return True


def read_workbook(upload, user):
    """Read an uploaded workbook into the values it would save.

    Every sheet that looks like a data sheet is read, whatever it is called and whichever frequency it
    holds. Returns a dict: changes (ready to save), counts (new, changed, unchanged), errors (cell and
    message), notes about what was skipped, and `sheets`, each sheet as it was read, for the preview.
    Nothing is written here.
    """
    result = {'changes': [], 'new': 0, 'changed': 0, 'unchanged': 0, 'errors': [], 'notes': [], 'indicators': 0,
              'periods': [], 'sheets': [], 'seen': set()}
    if upload.size > MAX_BYTES:
        result['errors'].append({'cell': '', 'message': 'The file is larger than 5 MB.'})
        return result
    try:
        book = load_workbook(upload, read_only=True, data_only=True)
    except Exception:
        result['errors'].append({'cell': '', 'message': 'This is not an Excel workbook the page can read. Save it as .xlsx and try again.'})
        return result

    allowed = None
    if not user.is_superuser:
        assigned = CategoryAssignment.objects.filter(manager=user).values_list('category_id', flat=True)
        allowed = set(Indicator.objects.filter(for_category__in=assigned).values_list('id', flat=True))
    quarters = {q.number: q for q in Quarter.objects.all()}
    months = {m.month_ENG.strip().lower(): m for m in Month.objects.all()}

    several = len(book.worksheets) > 1
    data_sheets = 0
    for sheet in book.worksheets:
        if _read_sheet(sheet, result, allowed, quarters, months, f'{sheet.title}!' if several else ''):
            data_sheets += 1
    if not data_sheets:
        result['errors'].append({'cell': '', 'message': 'No sheet has an "Indicator ID" or "Code" column, so rows cannot be matched. Start from a downloaded template.'})
    result['indicators'] = len(result.pop('seen'))
    return result


def apply_changes(changes, user):
    """Save what read_workbook found. New values from a category manager or administrator are verified; an
    importer's wait for review, and so does an approved value an importer changes, as on the Data Entry page."""
    verified_when_new = bool(user.is_category_manager or user.is_superuser)
    years = {}
    saved = 0
    for change in changes:
        model = MODELS[change['kind']]
        if change['row_id']:
            fields = {'performance': change['value'], 'submitted_by': user}
            fields.update({f.name: timezone.now() for f in model._meta.fields if getattr(f, 'auto_now', False)})   # update() skips auto_now
            if change['old'] is None:
                fields['is_verified'] = verified_when_new      # the row existed but held no value: this is a new value
            elif not verified_when_new:
                fields['is_verified'] = False                  # an importer changed an approved figure: back for review
            saved += model.objects.filter(id=change['row_id']).update(**fields)
            continue
        if change['year'] not in years:
            years[change['year']], _ = DataPoint.objects.get_or_create(year_EC=change['year'])
        extra = {}
        if change['kind'] == 'quarter':
            extra['for_quarter'] = change['period']
        elif change['kind'] == 'month':
            extra['for_month'] = change['period']
        model.objects.create(
            indicator=change['indicator'], for_datapoint=years[change['year']], performance=change['value'],
            is_verified=verified_when_new, submitted_by=user, **extra,
        )
        saved += 1
    return saved
