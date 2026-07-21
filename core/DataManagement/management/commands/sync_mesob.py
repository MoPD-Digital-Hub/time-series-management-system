"""
Snapshot the MESOB DPMES Statistics API into TSMS as time-series data.

The API only exposes CURRENT cumulative totals (no history), so this command
takes a point-in-time snapshot and stamps it against the current Ethiopian
period. It can write annual (AnnualData) and/or quarterly (QuarterData) figures,
for the national indicators and (optionally) their regional children.

It NEVER creates topics, categories or indicators. Metrics are matched to
EXISTING indicators:
  * National -> the 5 national indicators under the MESOB topic
    (settings.MESOB_TOPIC_ID, or a topic named "mesob"), matched by title or
    pinned via settings.MESOB_INDICATOR_MAP (JSON {metric: code}).
  * Regional -> the children of each national indicator (indicator.parent),
    matched to each API region by region name.

Writing is ADDITIVE and NON-DESTRUCTIVE: a snapshot is stored only if one does
not already exist for that indicator + period. Existing rows are left untouched
unless --update-current is passed. Run --dry-run first to review every match.

    python manage.py sync_mesob --annual --quarter --regions --dry-run
    python manage.py sync_mesob --annual --quarter --regions          # additive
    python manage.py sync_mesob --annual --update-current             # refresh year
"""
import json
from datetime import date

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from ethiopian_date_converter.ethiopian_date_convertor import to_ethiopian, EthDate
from Base.models import Topic, Indicator, DataPoint, Quarter, AnnualData, QuarterData

# (api field, human label, [title keywords], most-specific first)
METRICS = [
    ("averageCustomerSatisfactionRate", "Customer Satisfaction Rate", ["satisfaction"]),
    ("numberOfMesobCenters", "Number of MESOB Centers", ["mesob center", "center"]),
    ("numberOfInstitutions", "Number of Service-Delivering Institutions", ["institution"]),
    ("numberOfCustomersServed", "Number of Customers Served", ["served", "customer"]),
    ("numberOfServices", "Number of Available Services", ["available service", "service"]),
]

REGION_STOPWORDS = ["city administration", "administration", "region", "city"]


def _norm_region(name):
    n = (name or "").lower()
    for sw in REGION_STOPWORDS:
        n = n.replace(sw, " ")
    return " ".join(n.split())


class Command(BaseCommand):
    help = "Snapshot MESOB stats onto EXISTING national + regional indicators (additive)."

    def add_arguments(self, parser):
        parser.add_argument('--annual', action='store_true',
                            help='Write into AnnualData for the current EC year.')
        parser.add_argument('--quarter', nargs='?', type=int, const=0, default=None,
                            help='Write into QuarterData (optional quarter 1-4; auto if omitted).')
        parser.add_argument('--regions', action='store_true',
                            help='Also sync each region to the regional child indicators.')
        parser.add_argument('--year-ec', type=int, default=None)
        parser.add_argument('--update-current', action='store_true',
                            help='Overwrite the period if it already exists (default: never).')
        parser.add_argument('--dry-run', action='store_true',
                            help='Fetch and show every match without writing anything.')

    # ---- national indicator matching ----
    def _national_mapping(self):
        topic_id = getattr(settings, 'MESOB_TOPIC_ID', None)
        if topic_id:
            pool = list(Indicator.objects.filter(for_category__topic_id=topic_id).distinct())
        else:
            topics = Topic.objects.filter(title_ENG__icontains='mesob')
            pool = list(Indicator.objects.filter(for_category__topic__in=topics).distinct())

        # explicit code pins take priority
        pins = {}
        raw = getattr(settings, 'MESOB_INDICATOR_MAP', '') or ''
        if raw.strip():
            try:
                pins = json.loads(raw)
            except ValueError:
                self.stderr.write(self.style.WARNING('MESOB_INDICATOR_MAP is not valid JSON — ignored.'))

        mapping = {}
        by_code = {i.code: i for i in pool if i.code}
        for api_field, _label, keywords in METRICS:
            if api_field in pins and pins[api_field] in by_code:
                ind = by_code[pins[api_field]]
                mapping[api_field] = ind
                if ind in pool:
                    pool.remove(ind)
        for api_field, _label, keywords in METRICS:
            if api_field in mapping:
                continue
            found = next((i for i in pool
                          if any(kw in (i.title_ENG or '').lower() for kw in keywords)), None)
            if found:
                mapping[api_field] = found
                pool.remove(found)
        return mapping, pool

    def _region_writes(self, mapping, regions_data):
        """Return [(indicator, api_field, value, label)] for regional children."""
        writes, unmatched = [], []
        for api_field, _label, _kw in METRICS:
            parent = mapping.get(api_field)
            if not parent:
                continue
            children = list(parent.children.all())
            for reg in regions_data:
                rname = (reg.get('region') or {}).get('name') or ''
                core = _norm_region(rname)
                value = (reg.get('metrics') or {}).get(api_field)
                if not core or value is None:
                    continue
                child = next((c for c in children
                              if core in (c.title_ENG or '').lower()), None)
                if child:
                    writes.append((child, api_field, value, f"{rname}"))
                else:
                    unmatched.append((api_field, rname))
        return writes, unmatched

    def _apply(self, model, datapoint, extra_lookup, writes, update_current):
        created = updated = skipped = 0
        for indicator, _field, value, _label in writes:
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
            self.stderr.write(self.style.ERROR('MESOB_API_KEY is not set (.env).'))
            return

        do_annual = opts['annual']
        do_quarter = opts['quarter'] is not None
        if not do_annual and not do_quarter:
            do_annual = True

        today = date.today()
        eth = to_ethiopian(EthDate(today.day, today.month, today.year))
        year_ec = opts['year_ec'] or eth.year

        quarter_obj = None
        if do_quarter:
            q_num = opts['quarter'] or min((eth.month - 1) // 3 + 1, 4)
            quarter_obj = Quarter.objects.filter(number=q_num).first()
            if not quarter_obj:
                self.stderr.write(self.style.ERROR(f'Quarter {q_num} not configured.'))
                return

        mapping, _pool = self._national_mapping()
        if not mapping:
            self.stderr.write(self.style.ERROR(
                'No MESOB indicators matched. Set MESOB_TOPIC_ID / MESOB_INDICATOR_MAP.'))
            return

        # one /all call gives national + per-region metrics
        try:
            resp = requests.get(f"{base}/all", headers={'x-api-key': key}, timeout=30)
            resp.raise_for_status()
            data = resp.json().get('data') or {}
        except requests.RequestException as exc:
            self.stderr.write(self.style.ERROR(f'MESOB API request failed: {exc}'))
            return

        national_metrics = (data.get('nationalFederal') or {}).get('metrics') or {}
        regions_data = data.get('regions') or []

        # build the national writes
        national_writes = [(mapping[f], f, national_metrics.get(f), 'national')
                           for f, _l, _k in METRICS if mapping.get(f) and national_metrics.get(f) is not None]

        region_writes, region_unmatched = ([], [])
        if opts['regions']:
            region_writes, region_unmatched = self._region_writes(mapping, regions_data)

        # ---- report ----
        self.stdout.write(self.style.MIGRATE_HEADING("National:"))
        for ind, field, val, _ in national_writes:
            self.stdout.write(f"    {field}: {val}  ->  [{ind.code or ind.id}] {ind.title_ENG}")
        if opts['regions']:
            self.stdout.write(self.style.MIGRATE_HEADING(
                f"Regional ({len(region_writes)} matched, {len(region_unmatched)} unmatched):"))
            for ind, field, val, label in region_writes:
                self.stdout.write(f"    {label} / {field}: {val}  ->  [{ind.code or ind.id}] {ind.title_ENG}")
            for field, rname in region_unmatched:
                self.stdout.write(self.style.WARNING(f"    {rname} / {field}: (no child indicator — skipped)"))

        all_writes = national_writes + region_writes
        if opts['dry_run']:
            self.stdout.write(self.style.WARNING(f'Dry run - {len(all_writes)} value(s) would be written.'))
            return

        datapoint, _ = DataPoint.objects.get_or_create(year_EC=year_ec)
        if do_annual:
            c, u, s = self._apply(AnnualData, datapoint, {}, all_writes, opts['update_current'])
            self.stdout.write(self.style.SUCCESS(f"AnnualData EC {year_ec}: created={c}, updated={u}, skipped={s}."))
        if do_quarter:
            c, u, s = self._apply(QuarterData, datapoint, {'for_quarter': quarter_obj},
                                  all_writes, opts['update_current'])
            self.stdout.write(self.style.SUCCESS(
                f"QuarterData EC {year_ec} Q{quarter_obj.number}: created={c}, updated={u}, skipped={s}."))
        self.stdout.write(self.style.SUCCESS("Done. No indicators were created."))
