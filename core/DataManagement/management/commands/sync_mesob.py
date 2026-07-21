"""
Snapshot the MESOB DPMES Statistics API into TSMS as time-series data.

The API only exposes CURRENT cumulative totals (no history), so this command
takes a point-in-time snapshot and stamps it against the current Ethiopian
period. It can write annual (AnnualData) and/or quarterly (QuarterData) figures.

It NEVER creates topics, categories or indicators. Each API metric is matched to
an EXISTING indicator by title, scoped to the MESOB topic (settings.MESOB_TOPIC_ID,
or any topic whose name contains "mesob"). Unmatched metrics are reported/skipped.

Writing is ADDITIVE and NON-DESTRUCTIVE: a snapshot is stored only if one does
not already exist for that indicator + period. Existing rows are left untouched
(unless --update-current is passed).

    python manage.py sync_mesob --quarter        # store into QuarterData (current quarter)
    python manage.py sync_mesob --annual         # store into AnnualData (current year)
    python manage.py sync_mesob --quarter --annual
    python manage.py sync_mesob --quarter 3      # force quarter number
    python manage.py sync_mesob --annual --dry-run
    python manage.py sync_mesob --annual --update-current   # opt-in overwrite

Typical scheduling (cron / systemd timer on the server):
    * at each Ethiopian quarter end:  manage.py sync_mesob --quarter --update-current
    * at Ethiopian year end:          manage.py sync_mesob --annual  --update-current
"""
from datetime import date

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from ethiopian_date_converter.ethiopian_date_convertor import to_ethiopian, EthDate
from Base.models import Topic, Indicator, DataPoint, Quarter, AnnualData, QuarterData

# (api field, human label, [title keywords to match an existing indicator])
# Ordered most-specific first so one indicator maps to exactly one metric.
METRICS = [
    ("averageCustomerSatisfactionRate", "Customer Satisfaction Rate", ["satisfaction"]),
    ("numberOfMesobCenters", "Number of MESOB Centers", ["mesob center", "center"]),
    ("numberOfInstitutions", "Number of Service-Delivering Institutions", ["institution"]),
    ("numberOfCustomersServed", "Number of Customers Served", ["served", "customer"]),
    ("numberOfServices", "Number of Available Services", ["available service", "service"]),
]


class Command(BaseCommand):
    help = "Snapshot MESOB stats onto EXISTING indicators as annual/quarterly data (additive)."

    def add_arguments(self, parser):
        parser.add_argument('--annual', action='store_true',
                            help='Write the snapshot into AnnualData for the current EC year.')
        parser.add_argument('--quarter', nargs='?', type=int, const=0, default=None,
                            help='Write into QuarterData. Optional quarter number 1-4 '
                                 '(auto-detected from the current Ethiopian month if omitted).')
        parser.add_argument('--year-ec', type=int, default=None,
                            help='Ethiopian year to stamp against (default: current).')
        parser.add_argument('--update-current', action='store_true',
                            help='Overwrite the snapshot for the target period if it already '
                                 'exists (default: never touch existing data).')
        parser.add_argument('--dry-run', action='store_true',
                            help='Fetch and show matches without writing anything.')

    # ---- indicator matching ----
    def _scope_indicators(self):
        topic_id = getattr(settings, 'MESOB_TOPIC_ID', None)
        if topic_id:
            qs = Indicator.objects.filter(for_category__topic_id=topic_id)
        else:
            topics = Topic.objects.filter(title_ENG__icontains='mesob')
            qs = Indicator.objects.filter(for_category__topic__in=topics)
        return list(qs.distinct())

    def _match_metrics(self, indicators):
        pool = list(indicators)
        mapping = {}
        for api_field, _label, keywords in METRICS:
            found = next((ind for ind in pool
                          if any(kw in (ind.title_ENG or '').lower() for kw in keywords)), None)
            if found:
                mapping[api_field] = found
                pool.remove(found)
        return mapping

    def _apply(self, model, datapoint, extra_lookup, mapping, metrics, update_current):
        created = updated = skipped = 0
        for api_field, _label, _kw in METRICS:
            indicator = mapping.get(api_field)
            value = metrics.get(api_field)
            if indicator is None or value is None:
                continue
            obj, was_created = model.objects.get_or_create(
                indicator=indicator, for_datapoint=datapoint, **extra_lookup,
                defaults={'performance': value, 'is_verified': True},
            )
            if was_created:
                created += 1
            elif update_current:
                obj.performance = value
                obj.save(update_fields=['performance'])
                updated += 1
            else:
                skipped += 1
        return created, updated, skipped

    def handle(self, *args, **opts):
        key = getattr(settings, 'MESOB_API_KEY', '') or ''
        base = getattr(settings, 'MESOB_API_BASE',
                       'https://dashboardapi.mesobcenter.et/api/v1/statistics').rstrip('/')
        if not key:
            self.stderr.write(self.style.ERROR(
                'MESOB_API_KEY is not set. Add it to your .env (MESOB_API_KEY=...).'))
            return

        do_annual = opts['annual']
        do_quarter = opts['quarter'] is not None
        if not do_annual and not do_quarter:
            do_annual = True  # sensible default

        # current Ethiopian year / month
        today = date.today()
        eth = to_ethiopian(EthDate(today.day, today.month, today.year))
        year_ec = opts['year_ec'] or eth.year

        # resolve quarter number
        quarter_obj = None
        if do_quarter:
            q_num = opts['quarter'] or min((eth.month - 1) // 3 + 1, 4)  # 0 sentinel -> auto
            quarter_obj = Quarter.objects.filter(number=q_num).first()
            if not quarter_obj:
                self.stderr.write(self.style.ERROR(
                    f'Quarter {q_num} not found. Ensure quarters (1-4) are configured.'))
                return

        # match API metrics to EXISTING indicators
        indicators = self._scope_indicators()
        if not indicators:
            self.stderr.write(self.style.ERROR(
                'No MESOB indicators found. Set MESOB_TOPIC_ID to the topic that holds them.'))
            return
        mapping = self._match_metrics(indicators)

        # fetch national metrics
        try:
            resp = requests.get(f"{base}/", params={'level': 'national'},
                                headers={'x-api-key': key}, timeout=30)
            resp.raise_for_status()
            metrics = (resp.json().get('data') or {}).get('metrics') or {}
        except requests.RequestException as exc:
            self.stderr.write(self.style.ERROR(f'MESOB API request failed: {exc}'))
            return
        if not metrics:
            self.stderr.write(self.style.ERROR('No metrics found in the API response.'))
            return

        periods = []
        if do_annual:
            periods.append('annual (EC %s)' % year_ec)
        if do_quarter:
            periods.append('quarter %s (EC %s)' % (quarter_obj.number, year_ec))
        self.stdout.write("Snapshot -> %s" % ", ".join(periods))
        for api_field, label, _kw in METRICS:
            ind = mapping.get(api_field)
            target = f"[{ind.code or ind.id}] {ind.title_ENG}" if ind else "(no matching indicator — skipped)"
            self.stdout.write(f"    {label}: {metrics.get(api_field)}  ->  {target}")

        if opts['dry_run']:
            self.stdout.write(self.style.WARNING('Dry run - nothing written.'))
            return

        datapoint, _ = DataPoint.objects.get_or_create(year_EC=year_ec)

        if do_annual:
            c, u, s = self._apply(AnnualData, datapoint, {}, mapping, metrics, opts['update_current'])
            self.stdout.write(self.style.SUCCESS(
                f"AnnualData EC {year_ec}: created={c}, updated={u}, skipped={s}."))
        if do_quarter:
            c, u, s = self._apply(QuarterData, datapoint, {'for_quarter': quarter_obj},
                                  mapping, metrics, opts['update_current'])
            self.stdout.write(self.style.SUCCESS(
                f"QuarterData EC {year_ec} Q{quarter_obj.number}: created={c}, updated={u}, skipped={s}."))

        self.stdout.write(self.style.SUCCESS("Done. No indicators were created."))
