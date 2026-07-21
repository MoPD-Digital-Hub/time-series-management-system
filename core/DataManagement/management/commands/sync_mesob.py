"""
Snapshot the MESOB DPMES Statistics API into TSMS as time-series data.

Maps the API metrics onto the EXISTING indicators (national + regional children)
and writes AnnualData / QuarterData. It NEVER creates or modifies indicators —
only the data values are written. With --update-current it OVERWRITES the value
for the target period; without it, it only fills empty periods (additive).

    python manage.py sync_mesob --annual --regions --dry-run
    python manage.py sync_mesob --annual --regions --update-current   # overwrite
    python manage.py sync_mesob --annual --quarter --regions --update-current

Mappings can be overridden in the environment:
    MESOB_NATIONAL_MAP  = {"numberOfInstitutions": "MSN-01", ...}
    MESOB_REGIONAL_MAP  = {"numberOfInstitutions": "MSR-01", ...}   (parent codes)
"""
import json
from datetime import date

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from ethiopian_date_converter.ethiopian_date_convertor import to_ethiopian, EthDate
from Base.models import Indicator, DataPoint, Quarter, AnnualData, QuarterData

LABELS = {
    "numberOfMesobCenters": "Centers",
    "numberOfInstitutions": "Institutions",
    "numberOfServices": "Services",
    "numberOfCustomersServed": "Customers served",
    "averageCustomerSatisfactionRate": "Satisfaction rate",
}

# API metric -> national indicator code (verified against topic 16)
NATIONAL_MAP = {
    "numberOfInstitutions": "MSN-01",
    "numberOfServices": "MSN-02",
    "numberOfCustomersServed": "MSN-04",
    "averageCustomerSatisfactionRate": "MSN-09",
    "numberOfMesobCenters": "MSR-10",   # no national centers KPI; MSR-10 holds the total
}

# API metric -> regional PARENT indicator code (its children are the regions).
# No regional satisfaction indicator exists, so satisfaction is national-only.
REGIONAL_MAP = {
    "numberOfInstitutions": "MSR-01",
    "numberOfServices": "MSR-02",
    "numberOfCustomersServed": "MSR-04",
    "numberOfMesobCenters": "MSR-10",
}

# normalized API region name -> normalized system child title (only where they differ)
REGION_ALIASES = {
    "gambela": "gambella",
    "somali": "somale",
    "southwest ethiopia": "south west",
}


def _norm(s):
    s = (s or "").lower().replace("-", " ")
    for w in ("city administration", "administration", "region", "city"):
        s = s.replace(w, " ")
    return " ".join(s.split())


class Command(BaseCommand):
    help = "Overwrite MESOB indicator data (national + regional) from the API."

    def add_arguments(self, parser):
        parser.add_argument('--annual', action='store_true')
        parser.add_argument('--quarter', nargs='?', type=int, const=0, default=None)
        parser.add_argument('--regions', action='store_true')
        parser.add_argument('--year-ec', type=int, default=None)
        parser.add_argument('--update-current', action='store_true',
                            help='Overwrite existing values for the target period.')
        parser.add_argument('--dry-run', action='store_true')

    def _load_map(self, env_name, default):
        raw = getattr(settings, env_name, '') or ''
        if raw.strip():
            try:
                return json.loads(raw)
            except ValueError:
                self.stderr.write(self.style.WARNING(f'{env_name} is not valid JSON — using defaults.'))
        return dict(default)

    def _by_code(self, code):
        return Indicator.objects.filter(code=code).first()

    def _build_writes(self, national_metrics, regions_data, do_regions):
        """Return ([(indicator, value, label)], warnings)."""
        writes, warn = [], []
        nat_map = self._load_map('MESOB_NATIONAL_MAP', NATIONAL_MAP)
        reg_map = self._load_map('MESOB_REGIONAL_MAP', REGIONAL_MAP)

        # national
        for metric, code in nat_map.items():
            ind = self._by_code(code)
            val = national_metrics.get(metric)
            if ind and val is not None:
                writes.append((ind, val, f"national/{LABELS.get(metric, metric)} [{code}]"))
            elif not ind:
                warn.append(f"national {metric}: indicator {code} not found")

        # regional (children of each regional parent)
        if do_regions:
            for metric, parent_code in reg_map.items():
                parent = self._by_code(parent_code)
                if not parent:
                    warn.append(f"regional {metric}: parent {parent_code} not found")
                    continue
                children = list(parent.children.all())
                for reg in regions_data:
                    rname = (reg.get('region') or {}).get('name') or ''
                    val = (reg.get('metrics') or {}).get(metric)
                    if val is None:
                        continue
                    target = REGION_ALIASES.get(_norm(rname), _norm(rname))
                    child = next((c for c in children if _norm(c.title_ENG) == target), None)
                    if child:
                        writes.append((child, val, f"{rname}/{LABELS.get(metric, metric)}"))
                    elif _norm(rname) not in ("federal mesob",):
                        warn.append(f"region '{rname}' ({metric}): no child under {parent_code}")
        return writes, warn

    def _apply(self, model, datapoint, extra, writes, update_current):
        created = updated = skipped = 0
        for indicator, value, _label in writes:
            obj, was_created = model.objects.get_or_create(
                indicator=indicator, for_datapoint=datapoint, **extra,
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

        try:
            resp = requests.get(f"{base}/all", headers={'x-api-key': key}, timeout=30)
            resp.raise_for_status()
            data = resp.json().get('data') or {}
        except requests.RequestException as exc:
            self.stderr.write(self.style.ERROR(f'MESOB API request failed: {exc}'))
            return

        national_metrics = (data.get('nationalFederal') or {}).get('metrics') or {}
        regions_data = data.get('regions') or []
        writes, warnings = self._build_writes(national_metrics, regions_data, opts['regions'])

        mode = "OVERWRITE" if opts['update_current'] else "additive"
        self.stdout.write(self.style.MIGRATE_HEADING(
            f"EC {year_ec} [{mode}] — {len(writes)} value(s), {len(warnings)} warning(s):"))
        for ind, val, label in writes:
            self.stdout.write(f"    {label}: {val}  ->  [{ind.code or ind.id}] {ind.title_ENG}")
        for w in warnings:
            self.stdout.write(self.style.WARNING(f"    ! {w}"))

        if opts['dry_run']:
            self.stdout.write(self.style.WARNING('Dry run - nothing written.'))
            return

        datapoint, _ = DataPoint.objects.get_or_create(year_EC=year_ec)
        if do_annual:
            c, u, s = self._apply(AnnualData, datapoint, {}, writes, opts['update_current'])
            self.stdout.write(self.style.SUCCESS(f"AnnualData EC {year_ec}: created={c}, updated={u}, skipped={s}."))
        if do_quarter:
            c, u, s = self._apply(QuarterData, datapoint, {'for_quarter': quarter_obj},
                                  writes, opts['update_current'])
            self.stdout.write(self.style.SUCCESS(
                f"QuarterData EC {year_ec} Q{quarter_obj.number}: created={c}, updated={u}, skipped={s}."))
        self.stdout.write(self.style.SUCCESS("Done. Indicators were not modified."))
