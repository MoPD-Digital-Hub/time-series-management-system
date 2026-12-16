"""How an audit log entry reads on the Audit Log page: plain names for the record types and fields, and
each change as "from → to". Used by views.audit_log_view."""

RECORDS = {
    'indicator': 'Indicator', 'annualdata': 'Yearly value', 'quarterdata': 'Quarterly value',
    'monthdata': 'Monthly value', 'kpirecord': 'Daily or weekly value', 'datapoint': 'Year',
    'projectinitiatives': 'Project', 'subproject': 'Sub-project',
}
FIELDS = {
    'performance': 'Value', 'target': 'Target', 'is_verified': 'Verified', 'submitted_by': 'Entered by',
    'title_ENG': 'Title', 'title_AMH': 'Title (Amharic)', 'code': 'Code', 'rank': 'Order',
    'measurement_units': 'Unit', 'measurement_units_quarter': 'Quarterly unit', 'measurement_units_month': 'Monthly unit',
    'frequency': 'Frequency', 'for_category': 'Categories', 'is_deleted': 'Deleted', 'is_seen': 'Seen',
    'created_at': 'Saved at', 'for_datapoint': 'Year', 'for_month': 'Month', 'for_quarter': 'Quarter',
}
QUIET = {'created_at', 'updated_at', 'is_seen'}          # bookkeeping that changes with every save
SECRET = ('password', 'token', 'secret')


def record_label(model_name):
    return RECORDS.get((model_name or '').lower(), (model_name or 'Record').capitalize())


def _show(value):
    if value in (None, '', 'None'):
        return 'empty'
    if value in (True, 'True'):
        return 'yes'
    if value in (False, 'False'):
        return 'no'
    text = str(value)
    return text if len(text) <= 40 else text[:39] + '…'


def changes(log, limit=4):
    """An update's changes as dicts of field, old and new, the telling ones first; how many more there are."""
    if log.action != 1:
        return [], 0
    try:
        found = log.changes_dict or {}
    except Exception:
        return [], 0
    rows = []
    for field, pair in found.items():
        if field in QUIET or not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        hidden = any(word in field.lower() for word in SECRET)
        rows.append({
            'field': FIELDS.get(field, field.replace('_', ' ').capitalize()),
            'old': 'hidden' if hidden else _show(pair[0]),
            'new': 'hidden' if hidden else _show(pair[1]),
        })
    return rows[:limit], max(0, len(rows) - limit)
