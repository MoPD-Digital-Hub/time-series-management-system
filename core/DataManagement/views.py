import json
from django.http import HttpResponse
from types import SimpleNamespace
from django.db.models import F, Max
from django.db import transaction
from django.urls import reverse
from django.core.exceptions import PermissionDenied
from Base.indicator_series import indicator_series
from django.shortcuts import get_object_or_404, render , redirect
from Base.models import *
from UserManagement.models import *
from django.contrib.auth.decorators import login_required

from django.contrib import messages
from .forms import *

from django.db.models import Count
from django.utils import timezone

from django.shortcuts import render
from django.db.models import Count, Q, Sum
from django.utils import timezone

from django.db.models import Prefetch
from .serializers import *


from django.http import JsonResponse


def can_edit_indicator(user, indicator):
    """Who may change an indicator: administrators, and category managers and importers for indicators in
    a category assigned to them. Hiding the Edit button is not enough; the edit addresses check this too."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    if not (user.is_category_manager or user.is_importer):
        return False
    assigned = CategoryAssignment.objects.filter(manager=user).values_list('category_id', flat=True)
    return indicator.for_category.filter(id__in=assigned).exists()


def reported_indicator_ids(year):
    """Indicators with any value (annual, quarterly or monthly) recorded for the given year."""
    ids = set()
    if year:
        for model in (AnnualData, QuarterData, MonthData):
            ids.update(
                model.objects.filter(for_datapoint=year, performance__isnull=False, indicator__isnull=False)
                .values_list('indicator_id', flat=True)
            )
    return ids


@login_required
def dashboard_index(request):
    # --- 1. Top Level Metrics ---
    total_indicators = Indicator.objects.count()
    total_categories = Category.objects.count()
    total_topics = Topic.objects.count()
    pending_verifications = Indicator.objects.filter(is_verified=False).count()

    # --- 2. Advanced Stats & Health ---
    last_entry = MonthData.objects.order_by('-created_at').first()
    if last_entry:
        diff = timezone.now() - last_entry.created_at
        freshness = "Today" if diff.days == 0 else f"{diff.days} Days Ago"
    else:
        freshness = "No Data"

    # Stat: Data Completion Gap (Indicators with NO data at all)
    # Counted through the indicators themselves: counting the data rows' indicator column also counted rows
    # whose indicator is gone, which could push the gap below zero.
    indicators_with_any_data = Indicator.objects.filter(annual_data__isnull=False).distinct().count()
    data_gap_count = max(0, total_indicators - indicators_with_any_data)
    data_gap_percentage = round((data_gap_count / total_indicators * 100), 1) if total_indicators > 0 else 0

    # Stat: Data Composition (Annual vs Quarter vs Month)
    total_records = AnnualData.objects.count() + QuarterData.objects.count() + MonthData.objects.count()
    composition = [
        AnnualData.objects.count(),
        QuarterData.objects.count(),
        MonthData.objects.count()
    ]

    # --- 3. Category Summary (Horizontal Bar Chart) ---
    categories_data = Category.objects.annotate(
        indicator_count=Count('indicators')
    ).order_by('-indicator_count')[:10]
    
    cat_names = [c.name_ENG for c in categories_data]
    cat_counts = [c.indicator_count for c in categories_data]

    # --- 4. Monthly Trend (Line Chart) ---
    current_year = DataPoint.objects.order_by('-year_EC').first()
    months_query = Month.objects.all().order_by('number')
    monthly_performance = []
    month_labels = []
    
    for m in months_query:
        count = MonthData.objects.filter(for_month=m, for_datapoint=current_year).count()
        monthly_performance.append(count)
        month_labels.append(m.month_ENG)

    total_indicators = Indicator.objects.count()
    verified_indicators = Indicator.objects.filter(is_verified=True).count()
    
    # Calculate percentage safely
    if total_indicators > 0:
        verification_rate = round((verified_indicators / total_indicators) * 100, 1)
    else:
        verification_rate = 0

    # --- 5. This year's reporting, by topic and category ---
    # An indicator counts as reported once it has any value (annual, quarterly or monthly) for the year.
    reported_ids = reported_indicator_ids(current_year)
    reporting = []
    topics_qs = Topic.objects.filter(is_initiative=False).prefetch_related(
        Prefetch('categories', queryset=Category.objects.filter(is_deleted=False).prefetch_related('indicators'))
    )
    for topic in topics_qs:
        rows = []
        for cat in topic.categories.all():
            ids = [i.id for i in cat.indicators.all()]
            if not ids:
                continue
            done = sum(1 for i in ids if i in reported_ids)
            rows.append({'category': cat, 'total': len(ids), 'reported': done, 'percent': round(done * 100 / len(ids))})
        if rows:
            reporting.append({'topic': topic, 'rows': rows})

    # Values entered for each month of the year, as bar heights relative to the busiest month.
    month_values = []
    for m in months_query:
        n = MonthData.objects.filter(for_month=m, for_datapoint=current_year, performance__isnull=False).count()
        month_values.append({'label': m.month_ENG, 'count': n})
    busiest = max([m['count'] for m in month_values], default=0)
    for m in month_values:
        m['height'] = round(m['count'] * 100 / busiest) if busiest else 0

    values_to_verify = sum(
        model.objects.filter(is_verified=False, performance__isnull=False).count()
        for model in (AnnualData, QuarterData, MonthData)
    )

    context = {
        'reporting': reporting,
        'reported_count': len(reported_ids),
        'month_values': month_values,
        'month_values_total': sum(m['count'] for m in month_values),
        'values_to_verify': values_to_verify,
        'records': [
            {'label': 'Annual', 'count': composition[0]},
            {'label': 'Quarterly', 'count': composition[1]},
            {'label': 'Monthly', 'count': composition[2]},
        ],
        'total_records': total_records,
        'total_topics': total_topics,
        'total_categories': total_categories,
        'total_indicators': total_indicators,
        'pending_verifications': pending_verifications,
        'freshness': freshness,
        'data_gap_count': data_gap_count,
        'data_gap_percentage': data_gap_percentage,
        'composition': composition,
        'cat_names': cat_names,
        'cat_counts': cat_counts,
        'months': month_labels,
        'monthly_data': monthly_performance,
        'latest_indicators': Indicator.objects.prefetch_related('for_category').order_by('-created_at', '-id')[:6],
        'current_year': current_year,
        'all_topics'    : Topic.objects.all(),
        'total_indicators': total_indicators,
        'verification_rate': verification_rate, # Pass this directly
        'total_documents': Document.objects.count(),
        'total_users': CustomUser.objects.filter(is_active=True).count(),
    }

    return render(request, 'data_management/dashboard.html', context)



@login_required
def data_explorer(request):
    # Regular topics first, initiatives after them; within each group by rank, then by name.
    topics = Topic.objects.prefetch_related('categories__indicators').order_by(
        'is_initiative', F('rank').asc(nulls_last=True), 'title_ENG'
    )
    context = {
        'topics': topics,
    }
    return render(request, 'data_management/data_explorer.html', context)



@login_required
def topics(request):
    user = request.user
    query = (request.GET.get('q') or '').strip()
    cats = Category.objects.filter(is_deleted=False).prefetch_related('indicators')
    base_query = Topic.objects.all()

    # An administrator sees everything, whatever other roles the account has.
    if not user.is_superuser and (user.is_category_manager or user.is_importer):
        assigned_categories = CategoryAssignment.objects.filter(manager=user).values_list('category', flat=True)
        cats = cats.filter(id__in=assigned_categories)
        base_query = base_query.filter(categories__in=assigned_categories).distinct()

    total_count = base_query.count()
    if query:
        base_query = base_query.filter(Q(title_ENG__icontains=query) | Q(title_AMH__icontains=query))
    # Regular topics first, initiatives after them (as in the Data Explorer); by rank, then by name.
    base_query = base_query.order_by('is_initiative', F('rank').asc(nulls_last=True), 'title_ENG')
    topics_list = list(base_query.prefetch_related(Prefetch('categories', queryset=cats.order_by('name_ENG'), to_attr='shown_categories')))

    # How much of each topic has been reported for the current year
    current_year = DataPoint.objects.order_by('-year_EC').first()
    reported_ids = reported_indicator_ids(current_year)
    for topic in topics_list:
        ids = {i.id for cat in topic.shown_categories for i in cat.indicators.all()}
        topic.indicator_total = len(ids)
        topic.reported = len(ids & reported_ids)
        topic.reported_percent = round(topic.reported * 100 / len(ids)) if ids else 0

    context = {
        'topics': topics_list,
        'topic_count': len(topics_list),
        'has_both_kinds': len({t.is_initiative for t in topics_list}) > 1,
        'total_count': total_count,
        'query': query,
        'current_year': current_year,
    }
    return render(request, 'data_management/topics.html', context)

def _modal_form(request, form, *, heading, subheading, submit_label, list_url):
    """Create or edit one record through a form that opens in a modal (static/assets/js/modal_form.js).
    Asked for by the modal it answers with the form alone and, on save, with JSON; asked for as a page of
    its own it shows the same form on a plain page."""
    in_modal = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        if in_modal:
            return JsonResponse({'ok': True, 'title': str(saved)})
        messages.success(request, f'Saved: {saved}')
        return redirect(list_url)
    context = {
        'form': form,
        'heading': heading,
        'subheading': subheading,
        'submit_label': submit_label,
        'action': request.path,
        'list_url': reverse(list_url),
    }
    if in_modal:
        # 422 tells the modal the form came back with errors to show.
        return render(request, 'data_management/_modal_form.html', context, status=422 if form.is_bound else 200)
    return render(request, 'data_management/form_page.html', context)


def _administrators_only(user):
    """Topics and categories shape the whole register, so only administrators create or change them."""
    if not user.is_superuser:
        raise PermissionDenied("Only administrators can add or change topics and categories.")


@login_required
def topic_form(request, pk=None):
    _administrators_only(request.user)
    topic = get_object_or_404(Topic, id=pk) if pk else None
    form = TopicForm(request.POST or None, request.FILES or None, instance=topic)
    return _modal_form(
        request, form,
        heading='Edit topic' if topic else 'New topic',
        subheading=topic.title_ENG if topic else 'A topic groups the categories of one area of the national plan.',
        submit_label='Save changes' if topic else 'Create topic',
        list_url='data_topics',
    )


@login_required
def category_form(request, pk=None):
    _administrators_only(request.user)
    category = get_object_or_404(Category, id=pk) if pk else None
    initial = {}
    if not category and request.GET.get('topic', '').isdigit():
        initial['topic'] = int(request.GET['topic'])     # opened from a topic's row, or with a topic filter on
    form = CategoryForm(request.POST or None, instance=category, initial=initial)
    return _modal_form(
        request, form,
        heading='Edit category' if category else 'New category',
        subheading=category.name_ENG if category else 'A category groups the indicators of one sector under a topic.',
        submit_label='Save changes' if category else 'Create category',
        list_url='data_categories',
    )


@login_required
def categories(request):
    user = request.user
    topic_id = request.GET.get('topic')  # Filter by selected topic
    query = (request.GET.get('q') or '').strip()
    page_number = request.GET.get('page', 1)  # Current page

    # Base topic query
    base_topics_qs = Topic.objects.prefetch_related('categories')
    categories_qs = Category.objects.filter(is_deleted=False).select_related('topic')

    # An administrator sees everything, whatever other roles the account has.
    if not user.is_superuser and (user.is_category_manager or user.is_importer):
        assigned_category_ids = CategoryAssignment.objects.filter(
            manager=user
        ).values_list('category_id', flat=True)

        # Topics and categories limited to the ones assigned to this person
        topics_qs = base_topics_qs.filter(
            categories__id__in=assigned_category_ids
        ).distinct()
        categories_qs = categories_qs.filter(id__in=assigned_category_ids)
    else:
        topics_qs = base_topics_qs

    total_count = categories_qs.count()
    if topic_id:
        categories_qs = categories_qs.filter(topic_id=topic_id)
    if query:
        categories_qs = categories_qs.filter(
            Q(name_ENG__icontains=query) | Q(name_AMH__icontains=query) | Q(code__icontains=query)
        )
    categories_qs = categories_qs.order_by('topic__rank', 'topic__title_ENG', 'rank', 'name_ENG').prefetch_related(
        'indicators'
    )

    # -----------------------------
    # Pagination
    # -----------------------------
    paginator = Paginator(categories_qs, 30)
    page_obj = paginator.get_page(page_number)

    # How much of each category has been reported for the current year
    current_year = DataPoint.objects.order_by('-year_EC').first()
    reported_ids = reported_indicator_ids(current_year)
    for cat in page_obj:
        ids = [i.id for i in cat.indicators.all()]
        cat.indicator_total = len(ids)
        cat.reported = sum(1 for i in ids if i in reported_ids)
        cat.reported_percent = round(cat.reported * 100 / len(ids)) if ids else 0

    # The filters, without the page number, for the pagination links
    keep = request.GET.copy()
    keep.pop('page', None)

    context = {
        'topics': topics_qs,
        'categories': page_obj,  # pass the paginated page object
        'paginator': paginator,
        'page_obj': page_obj,
        'category_count': paginator.count,
        'total_count': total_count,
        'selected_topic': int(topic_id) if topic_id and topic_id.isdigit() else None,  # for template
        'query': query,
        'filters': keep.urlencode(),
        'current_year': current_year,
    }

    return render(request, 'data_management/categories.html', context)


@login_required
def indicators(request):
    user = request.user
    topic_id = request.GET.get('topic')
    category_id = request.GET.get('category')
    page_number = request.GET.get('page', 1)  # Current page

    # --------------------------------------------------
    # STEP 1: Categories user is allowed to see
    # --------------------------------------------------
    # An administrator sees everything, whatever other roles the account has.
    if not user.is_superuser and (user.is_category_manager or user.is_importer):
        assigned_category_ids = CategoryAssignment.objects.filter(
            manager=user
        ).values_list('category', flat=True)

        base_categories = Category.objects.filter(id__in=assigned_category_ids)
    else:
        base_categories = Category.objects.all()

    # --------------------------------------------------
    # STEP 2: Topics list (derived from allowed categories)
    # --------------------------------------------------
    topics_qs = Topic.objects.filter(
        categories__in=base_categories
    ).distinct()

    # --------------------------------------------------
    # STEP 3: Categories list (filtered by topic)
    # --------------------------------------------------
    categories_qs = base_categories
    if topic_id:
        categories_qs = categories_qs.filter(topic_id=topic_id)

    # --------------------------------------------------
    # STEP 4: Indicators filtered by category + topic
    # --------------------------------------------------
    indicators_qs = Indicator.objects.filter(
        for_category__in=categories_qs,
        is_verified=True
    ).distinct()

    if category_id:
        indicators_qs = indicators_qs.filter(for_category__id=category_id)

    total_count = Indicator.objects.filter(for_category__in=base_categories, is_verified=True).distinct().count()
    query = (request.GET.get('q') or '').strip()
    if query:
        indicators_qs = indicators_qs.filter(
            Q(title_ENG__icontains=query) | Q(title_AMH__icontains=query) | Q(code__icontains=query)
        )
    # In the order set by dragging rows in this list (see reorder_indicators).
    indicators_qs = indicators_qs.order_by('rank', 'id').select_related('parent').prefetch_related('for_category')

    # --------------------------------------------------
    # STEP 5: Pagination
    # --------------------------------------------------
    paginator = Paginator(indicators_qs, 50)
    page_obj = paginator.get_page(page_number)

    # Which of the indicators on this page have a value for the current year
    current_year = DataPoint.objects.order_by('-year_EC').first()
    reported_ids = reported_indicator_ids(current_year)
    for ind in page_obj:
        ind.is_reported = ind.id in reported_ids

    # The filters, without the page number, for the pagination links
    keep = request.GET.copy()
    keep.pop('page', None)

    # --------------------------------------------------
    # CONTEXT
    # --------------------------------------------------
    context = {
        'topics': topics_qs,
        'categories': categories_qs,
        'indicators': page_obj,  # <-- pass the page object to template
        'paginator': paginator,
        'page_obj': page_obj,

        'selected_topic': int(topic_id) if topic_id and topic_id.isdigit() else None,
        'selected_category': int(category_id) if category_id and category_id.isdigit() else None,

        'can_add': can_add_indicator(user),
        'can_reorder': can_add_indicator(user),
        'indicator_count': paginator.count,
        'total_count': total_count,
        'query': query,
        'filters': keep.urlencode(),
        'current_year': current_year,
    }

    return render(request, 'data_management/indicators.html', context)


@login_required
def reorder_indicators(request):
    """Move one indicator to just before or just after another, as dragged in the indicator list.

    The list may be filtered or on one page of many, so the move is made in the order of the whole
    register: the indicator is taken out and put back beside its new neighbour, and every indicator is then
    numbered 1, 2, 3… in that order. Indicators the person cannot see keep their places relative to each other.
    """
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'message': 'Invalid method'}, status=405)
    if not can_add_indicator(request.user):
        raise PermissionDenied("You do not have permission to change the order of indicators.")
    try:
        payload = json.loads(request.body or '{}')
        moved = int(payload['moved'])
        before = payload.get('before')
        after = payload.get('after')
        neighbour = int(before if before is not None else after)
    except (KeyError, TypeError, ValueError):
        return JsonResponse({'ok': False, 'message': 'Say which indicator moved and where to.'}, status=400)

    with transaction.atomic():
        order = list(Indicator.objects.select_for_update().order_by('rank', 'id').values_list('id', 'rank'))
        ids = [i for i, _ in order]
        if moved not in ids or neighbour not in ids or moved == neighbour:
            return JsonResponse({'ok': False, 'message': 'That indicator is no longer in the list.'}, status=400)
        ids.remove(moved)
        at = ids.index(neighbour)
        ids.insert(at if before is not None else at + 1, moved)
        old = dict(order)
        changed = [Indicator(id=i, rank=n) for n, i in enumerate(ids, start=1) if old[i] != n]
        Indicator.objects.bulk_update(changed, ['rank'], batch_size=500)
    return JsonResponse({'ok': True, 'changed': len(changed)})


@login_required
def indicator_view(request, indicator_id):
    indicator = get_object_or_404(Indicator, id=indicator_id)
    if request.user.is_authenticated and not request.user.is_superuser:
        assigned_category_ids = CategoryAssignment.objects.filter(manager=request.user).values_list('category_id', flat=True)
        topics = Topic.objects.filter(
            categories__id__in=assigned_category_ids,
            is_initiative=False
        ).prefetch_related(
            Prefetch(
                'categories',
                queryset=Category.objects.filter(id__in=assigned_category_ids).prefetch_related('indicators'),
                to_attr='prefetched_categories'
            )
        ).distinct()
    else:
        topics = Topic.objects.prefetch_related('categories').filter(is_initiative=False)
    context = {
        'indicator': indicator,
        'topics': topics,
        'series': indicator_series(indicator),
        'can_edit': can_edit_indicator(request.user, indicator),
    }
    return render(request, 'data_management/indicator_view.html', context)

from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger

ENTRY_FREQUENCIES = {
    # key: (label, period type sent to the save API, the model, the Indicator.frequency it matches)
    'annual': ('Yearly', 'annual', AnnualData, 'annual'),
    'quarterly': ('Quarterly', 'quarter', QuarterData, 'quarter'),
    'monthly': ('Monthly', 'month', MonthData, 'month'),
}
ENTRY_PAGE_SIZE = 100
ENTRY_CONTEXT_PERIODS = 3      # earlier periods shown beside the one being entered


from .excel import period_columns


def _entry_scope(request, **overrides):
    """What a Data Entry address asks for: who is asking, which indicators (in which order), and which
    frequency, year and period. Shared by the page and by its Excel download, so both show the same rows.
    `overrides` replace parts of the address, for a download of another frequency than the one on screen."""
    user = request.user
    get = request.GET.copy()
    for key, value in overrides.items():
        get[key] = str(value)

    def _param(name):
        value = get.get(name)
        return value if value not in (None, '', 'None') else None

    def _int(name):
        value = _param(name)
        return int(value) if value and value.lstrip('-').isdigit() else None

    view = 'all' if _param('view') == 'all' else 'period'
    topic_id, category_id = _int('topic'), _int('category')
    indicator_ids = [int(i) for i in get.getlist('indicators') if i.isdigit()]
    query = (_param('q') or '').strip()
    only_missing = _param('missing') == '1'
    all_frequencies = _param('allfreq') == '1'
    field = 'performance'      # the sheet enters results; targets are not collected here

    # ---------------------------- who sees what
    # An administrator enters data for any indicator, whatever other roles the account has.
    if not user.is_superuser and (user.is_category_manager or user.is_importer):
        assigned = CategoryAssignment.objects.filter(manager=user).values_list('category', flat=True)
        topics_qs = Topic.objects.filter(categories__id__in=assigned).distinct()
        base_categories = Category.objects.filter(id__in=assigned)
    else:
        topics_qs = Topic.objects.all()
        base_categories = Category.objects.all()
    can_enter = bool(user.is_superuser or user.is_category_manager or user.is_importer)

    categories_qs = base_categories.select_related('topic')
    if topic_id:
        categories_qs = categories_qs.filter(topic_id=topic_id)
    scope_categories = categories_qs.filter(id=category_id) if category_id else categories_qs

    scope = Indicator.objects.filter(for_category__in=scope_categories, is_verified=True)
    if indicator_ids:
        scope = scope.filter(id__in=indicator_ids)
    if query:
        scope = scope.filter(Q(title_ENG__icontains=query) | Q(title_AMH__icontains=query) | Q(code__icontains=query))

    # ---------------------------- frequency, year and period
    freq = _param('freq')
    if freq not in ENTRY_FREQUENCIES:
        # Open on the frequency most of these indicators report at.
        counts = {}
        for f in Indicator.objects.filter(id__in=scope.values('id')).values_list('frequency', flat=True):
            counts[f] = counts.get(f, 0) + 1
        by_key = {key: counts.get(spec[3], 0) for key, spec in ENTRY_FREQUENCIES.items()}
        freq = max(by_key, key=by_key.get) if any(by_key.values()) else 'annual'
    freq_label, period_type, model, indicator_frequency = ENTRY_FREQUENCIES[freq]

    quarters = list(Quarter.objects.order_by('number'))
    months = list(Month.objects.order_by('number'))
    periods = {'annual': [], 'quarterly': quarters, 'monthly': months}[freq]
    period_field = {'annual': None, 'quarterly': 'for_quarter', 'monthly': 'for_month'}[freq]

    latest_year = DataPoint.objects.aggregate(mx=Max('year_EC'))['mx']
    # Open on the latest year anything has been recorded for at this frequency, not on an empty year
    # someone may have added ahead of time.
    latest_with_data = model.objects.aggregate(mx=Max('for_datapoint__year_EC'))['mx']
    year = _int('year') or latest_with_data or latest_year or 2017
    year_choices = sorted(set(DataPoint.objects.values_list('year_EC', flat=True)) | {year, (latest_year or year) + 1}, reverse=True)

    period = None
    if periods:
        number = _int('period')
        period = next((p for p in periods if p.number == number), None)

    def period_name(p):
        if p is None:
            return ''
        return p.month_ENG if freq == 'monthly' else f'Q{p.number}'

    # ---------------------------- which indicators, in which order
    # Every indicator has a yearly figure. Quarterly and monthly sheets list the indicators that report at
    # that frequency (or have values at it already), unless "All frequencies" is on.
    if freq != 'annual' and not all_frequencies and not indicator_ids:
        with_values = model.objects.filter(for_datapoint__year_EC=year).values('indicator_id')
        scope = scope.filter(
            Q(frequency=indicator_frequency) | Q(frequency__isnull=True) | Q(frequency='') | Q(id__in=with_values)
        )

    # Grouped under their category, categories in topic order, indicators in list order.
    category_order = {
        c.id: n for n, c in enumerate(scope_categories.order_by('topic__rank', 'topic__title_ENG', 'rank', 'name_ENG'))
    }
    first_category = {}
    for ind_id, cat_id in scope.values_list('id', 'for_category__id').order_by('rank', 'id'):
        if cat_id in category_order and (
            ind_id not in first_category or category_order[cat_id] < category_order[first_category[ind_id]]
        ):
            first_category[ind_id] = cat_id
    rank_of = {i: n for n, i in enumerate(scope.order_by('rank', 'id').values_list('id', flat=True).distinct())}
    ordered_ids = sorted(first_category, key=lambda i: (category_order[first_category[i]], rank_of.get(i, 0)))

    if periods and period is None:
        # Open on the period being collected: the latest one anybody has started, or the one after it once
        # every indicator here has a value for it.
        started = {}
        for number, ind_id in model.objects.filter(
            indicator_id__in=ordered_ids, for_datapoint__year_EC=year, performance__isnull=False
        ).values_list(f'{period_field}__number', 'indicator_id'):
            started.setdefault(number, set()).add(ind_id)
        latest_started = max(started) if started else None
        if latest_started is None:
            period = periods[0]
        else:
            at = next(i for i, p in enumerate(periods) if p.number == latest_started)
            complete = len(started[latest_started]) >= len(ordered_ids)
            period = periods[at + 1] if complete and at + 1 < len(periods) else periods[at]

    return SimpleNamespace(**locals())


@login_required
def data_entry(request):
    """Enter values. Two views of the same scope:

    - "period" (the default): one period at a time, with the value to type and the periods before it
      shown for comparison. Made for the routine of submitting this period's figures.
    - "all": a grid of every period of a year (or five years, yearly), for filling in history.

    Everything about the view lives in the address, so it survives reloads, paging and sharing.
    """
    e = _entry_scope(request)
    user = e.user
    get = e.get
    view = e.view
    topic_id = e.topic_id
    category_id = e.category_id
    indicator_ids = e.indicator_ids
    query = e.query
    only_missing = e.only_missing
    all_frequencies = e.all_frequencies
    field = e.field
    topics_qs = e.topics_qs
    categories_qs = e.categories_qs
    scope_categories = e.scope_categories
    can_enter = e.can_enter
    freq = e.freq
    freq_label = e.freq_label
    period_type = e.period_type
    model = e.model
    periods = e.periods
    period_field = e.period_field
    year = e.year
    year_choices = e.year_choices
    period = e.period
    period_name = e.period_name
    ordered_ids = e.ordered_ids
    first_category = e.first_category
    quarters = e.quarters
    months = e.months
    latest_year = e.latest_year

    # What is already entered for the chosen period, for the progress line and the "only missing" switch.
    this_period = {'for_datapoint__year_EC': year}
    if period_field:
        this_period[period_field] = period
    current = {}
    for row in model.objects.filter(indicator_id__in=ordered_ids, **this_period).values(
        'indicator_id', 'performance', 'target', 'is_verified'
    ):
        current[row['indicator_id']] = row
    entered_ids = {i for i, row in current.items() if row['performance'] is not None}
    total_in_scope = len(ordered_ids)
    entered_count = len(entered_ids)
    if view == 'period' and only_missing:
        ordered_ids = [i for i in ordered_ids if i not in entered_ids]

    paginator = Paginator(ordered_ids, ENTRY_PAGE_SIZE)
    page_obj = paginator.get_page(get.get('page', 1))
    page_ids = list(page_obj.object_list)
    indicators_by_id = Indicator.objects.select_related('parent').in_bulk(page_ids)
    category_by_id = {c.id: c for c in scope_categories}
    unit_attr = {'annual': 'measurement_units', 'quarterly': 'measurement_units_quarter', 'monthly': 'measurement_units_month'}[freq]

    def typed(value):
        """A stored number as someone would type it: 8.83, not 8.8300."""
        if value is None:
            return ''
        text = f'{value:.6f}'.rstrip('0').rstrip('.')
        return text if text not in ('', '-0') else '0'

    def unit_of(ind):
        return getattr(ind, unit_attr) or ind.measurement_units or ''

    def grouped(rows):
        groups = []
        for row in rows:
            cat = category_by_id.get(first_category[row['indicator'].id])
            if not groups or groups[-1]['category'] is not cat:
                groups.append({'category': cat, 'rows': [], 'entered': 0})
            groups[-1]['rows'].append(row)
            if row.get('state') not in (None, 'missing'):
                groups[-1]['entered'] += 1
        return groups

    context_columns, columns, groups = [], [], []
    if view == 'period':
        # The periods just before this one, oldest first, for comparison.
        steps = []
        y, n = year, period.number if period else None
        for _ in range(ENTRY_CONTEXT_PERIODS):
            if periods:
                n -= 1
                if n < periods[0].number:
                    y, n = y - 1, periods[-1].number
                steps.append((y, next(p for p in periods if p.number == n)))
            else:
                y -= 1
                steps.append((y, None))
        steps.reverse()
        earlier = {}
        if steps:
            wanted = Q()
            for y, p in steps:
                wanted |= Q(for_datapoint__year_EC=y, **({period_field: p} if period_field else {}))
            value_fields = ['indicator_id', 'for_datapoint__year_EC', 'performance'] + ([f'{period_field}__number'] if period_field else [])
            for row in model.objects.filter(wanted, indicator_id__in=page_ids, is_verified=True).values(*value_fields):
                key = (row['for_datapoint__year_EC'], row.get(f'{period_field}__number') if period_field else None)
                earlier.setdefault(row['indicator_id'], {})[key] = row['performance']
        context_columns = [
            {'label': f'{period_name(p)} {y}'.strip() if p else str(y), 'key': (y, p.number if p else None)} for y, p in steps
        ]
        rows = []
        for ind_id in page_ids:
            ind = indicators_by_id[ind_id]
            now = current.get(ind_id) or {}
            before = [earlier.get(ind_id, {}).get(col['key']) for col in context_columns]
            performance = now.get('performance')
            rows.append({
                'indicator': ind,
                'unit': unit_of(ind),
                'context': before,
                'previous': next((v for v in reversed(before) if v is not None), None),
                'performance': performance,
                'performance_text': typed(performance),
                'previous_text': typed(next((v for v in reversed(before) if v is not None), None)),
                'state': 'missing' if performance is None else ('verified' if now.get('is_verified') else 'waiting'),
            })
        groups = grouped(rows)
    else:
        # Every period of the year (five years, yearly).
        if freq == 'annual':
            columns = [{'label': str(y), 'sub': f'{y + 7}/{y + 8}', 'year': y, 'period': None} for y in range(year - 4, year + 1)]
        else:
            columns = [{'label': period_name(p), 'sub': '', 'year': year, 'period': p} for p in periods]
        cells = {}
        value_fields = ['indicator_id', 'for_datapoint__year_EC', field, 'is_verified'] + ([f'{period_field}__number'] if period_field else [])
        years_shown = sorted({c['year'] for c in columns})
        for row in model.objects.filter(indicator_id__in=page_ids, for_datapoint__year_EC__in=years_shown).values(*value_fields):
            key = (row['for_datapoint__year_EC'], row.get(f'{period_field}__number') if period_field else None)
            cells.setdefault(row['indicator_id'], {})[key] = row
        rows = []
        for ind_id in page_ids:
            ind = indicators_by_id[ind_id]
            line = []
            for col in columns:
                found = cells.get(ind_id, {}).get((col['year'], col['period'].number if col['period'] else None)) or {}
                line.append({
                    'column': col,
                    'value_text': typed(found.get(field)),
                    'waiting': found.get(field) is not None and found.get('is_verified') is False,
                })
            rows.append({'indicator': ind, 'unit': unit_of(ind), 'cells': line})
        groups = grouped(rows)

    # ---------------------------- links that keep the rest of the view
    def link(**changes):
        params = get.copy()
        params.pop('page', None)
        for key, value in changes.items():
            if value in (None, '', False):
                params.pop(key, None)
            else:
                params[key] = str(value)
        encoded = params.urlencode()
        return '?' + encoded if encoded else '?'

    if view == 'all' and freq == 'annual':
        earlier_link, later_link = link(year=year - 5), link(year=year + 5)
        period_label = f'{year - 4} to {year} E.C.'
    elif view == 'all' or not periods:
        earlier_link, later_link = link(year=year - 1, period=None), link(year=year + 1, period=None)
        period_label = f'{year} E.C.'
    else:
        index = periods.index(period)
        before_p = (year, periods[index - 1]) if index else (year - 1, periods[-1])
        after_p = (year, periods[index + 1]) if index < len(periods) - 1 else (year + 1, periods[0])
        earlier_link = link(year=before_p[0], period=before_p[1].number)
        later_link = link(year=after_p[0], period=after_p[1].number)
        period_label = f'{period_name(period)} {year} E.C.'

    keep = get.copy()
    keep.pop('page', None)

    context = {
        'view': view,
        'can_enter': can_enter,
        'freq': freq,
        'freq_label': freq_label,
        'period_type': period_type,
        'frequency_links': [
            {'key': key, 'label': spec[0], 'url': link(freq=key, period=None), 'current': key == freq}
            for key, spec in ENTRY_FREQUENCIES.items()
        ],
        'view_links': [
            {'label': 'This period', 'url': link(view=None), 'current': view == 'period'},
            {'label': 'All periods', 'url': link(view='all'), 'current': view == 'all'},
        ],
        'year': year,
        'year_choices': year_choices,
        'period': period,
        'periods': [{'number': p.number, 'label': period_name(p)} for p in periods],
        'period_label': period_label,
        'earlier_link': earlier_link,
        'later_link': later_link,
        'topics': topics_qs,
        'categories': categories_qs,
        'selected_topic': topic_id,
        'selected_category': category_id,
        'selected_indicators': indicator_ids,
        'query': query,
        'only_missing': only_missing,
        'missing_link': link(missing=None if only_missing else 1),
        'all_frequencies': all_frequencies,
        'allfreq_link': link(allfreq=None if all_frequencies else 1),
        'clear_link': link(topic=None, category=None, q=None, indicators=None, missing=None, allfreq=None),
        'frequency_filter': freq != 'annual',
        'filtered': bool(topic_id or category_id or query or indicator_ids or only_missing or all_frequencies),
        'total_in_scope': total_in_scope,
        'entered_count': entered_count,
        'missing_count': total_in_scope - entered_count,
        'entered_percent': round(entered_count * 100 / total_in_scope) if total_in_scope else 0,
        'context_columns': context_columns,
        'columns': columns,
        'groups': groups,
        'paginator': paginator,
        'page_obj': page_obj,
        'filters': keep.urlencode(),
        # For the import dialog: what the template for this view is called and how its columns are headed.
        'templates': [
            {
                'key': key,
                'label': label,
                'covers': f'{year - 4} to {year} E.C., one column a year' if key == 'annual'
                else f'{year} E.C., {"four quarters" if key == "quarterly" else "twelve months"}' if key != 'all'
                else f'Three sheets in one file, {year} E.C.',
                'url': link(template=key, view=None, page=None, missing=None).replace('?', reverse('data_entry_export') + '?', 1),
                'headings': [l for l, _, _ in period_columns(key, year, quarters, months)][:3] if key != 'all' else [],
                'current': key == freq,
            }
            for key, label in (('annual', 'Yearly'), ('quarterly', 'Quarterly'), ('monthly', 'Monthly'), ('all', 'All three'))
        ],
    }
    return render(request, 'data_management/data_entry.html', context)


@login_required
def data_entry_export(request):
    """A Data Entry template in Excel, ready to fill in and import back: the indicators the address shows,
    for one frequency (?template=annual, quarterly or monthly) or all three in one workbook (?template=all).
    Left out, it is the frequency on screen."""
    from .excel import build_workbook

    wanted = request.GET.get('template')
    names = {'annual': 'Yearly', 'quarterly': 'Quarterly', 'monthly': 'Monthly'}
    keys = list(names) if wanted == 'all' else [wanted] if wanted in names else [None]
    sheets, e = [], None
    for key in keys:
        e = _entry_scope(request, **({'freq': key} if key else {}))
        ids = e.ordered_ids[:5000]
        indicators = Indicator.objects.in_bulk(ids)
        categories = {c.id: c for c in e.scope_categories}
        unit_attr = {'annual': 'measurement_units', 'quarterly': 'measurement_units_quarter', 'monthly': 'measurement_units_month'}[e.freq]
        columns = period_columns(e.freq, e.year, e.quarters, e.months)
        values = {}
        fields = ['indicator_id', 'for_datapoint__year_EC', 'performance'] + ([f'{e.period_field}__number'] if e.period_field else [])
        for row in e.model.objects.filter(
            indicator_id__in=ids, for_datapoint__year_EC__in={y for _, y, _ in columns}, performance__isnull=False
        ).order_by('id').values(*fields):
            values[(row['indicator_id'], row['for_datapoint__year_EC'], row.get(f'{e.period_field}__number') if e.period_field else None)] = row['performance']
        sheets.append({
            'name': names[e.freq],
            'columns': columns,
            'values': values,
            'rows': [
                {
                    'indicator': indicators[i],
                    'unit': getattr(indicators[i], unit_attr) or indicators[i].measurement_units or '',
                    'category': getattr(categories.get(e.first_category[i]), 'name_ENG', ''),
                }
                for i in ids
            ],
        })
    kind = 'all' if wanted == 'all' else e.freq
    what = 'yearly, quarterly and monthly' if wanted == 'all' else names[e.freq].lower()
    content = build_workbook(sheets, f'Data Entry template: {what}, {e.year} E.C.')
    response = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="data-entry-{kind}-{e.year}.xlsx"'
    return response


@login_required
def data_entry_import(request):
    """Read an uploaded Data Entry workbook. With action=check it only reports what would change; with
    action=save it saves. The file is sent both times, so nothing is kept on the server in between."""
    from .excel import apply_changes, read_workbook

    user = request.user
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'message': 'Invalid method'}, status=405)
    if not (user.is_superuser or user.is_category_manager or user.is_importer):
        return JsonResponse({'ok': False, 'message': 'You do not have permission to enter data.'}, status=403)
    upload = request.FILES.get('file')
    if upload is None:
        return JsonResponse({'ok': False, 'message': 'Choose a file first.'}, status=400)
    if not upload.name.lower().endswith('.xlsx'):
        return JsonResponse({'ok': False, 'message': 'Choose an Excel workbook (.xlsx).'}, status=400)

    found = read_workbook(upload, user)
    saved = 0
    if request.POST.get('action') == 'save' and found['changes']:
        with transaction.atomic():
            saved = apply_changes(found['changes'], user)

    def label(change):
        period = change['period']
        name = '' if period is None else (f'Q{period.number}' if change['kind'] == 'quarter' else period.month_ENG)
        return f"{name} {change['year']}".strip()

    return JsonResponse({
        'ok': True,
        'saved': saved,
        'new': found['new'],
        'changed': found['changed'],
        'unchanged': found['unchanged'],
        'indicators': found['indicators'],
        'periods': found['periods'],
        'errors': found['errors'][:50],
        'error_count': len(found['errors']),
        'notes': found['notes'][:10],
        'verified': bool(user.is_category_manager or user.is_superuser),
        'sheets': found['sheets'],
        'sample': [
            {'cell': c['cell'], 'indicator': c['indicator'].title_ENG, 'period': label(c), 'old': c['old'], 'value': c['value']}
            for c in found['changes'][:12]
        ],
    })


def can_add_indicator(user):
    """Who may create an indicator: administrators, category managers and importers."""
    return user.is_authenticated and (user.is_superuser or user.is_category_manager or user.is_importer)


@login_required
def add_indicator_page(request):
    """Add an indicator. Opened in a modal (an XMLHttpRequest) it answers with the form alone and, on
    save, with JSON; opened as a page of its own it behaves as before."""
    user = request.user
    if not can_add_indicator(user):
        raise PermissionDenied("You do not have permission to add indicators.")
    in_modal = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    initial = {}
    if request.GET.get('category', '').isdigit():
        initial['for_category'] = [int(request.GET['category'])]     # opened with a category filter on
    form = IndicatorForm(request.POST or None, request.FILES or None, initial=initial)
    if not user.is_superuser:
        # Managers and importers file new indicators under the categories assigned to them.
        assigned = CategoryAssignment.objects.filter(manager=user).values_list('category_id', flat=True)
        form.fields['for_category'].queryset = (
            Category.objects.filter(id__in=assigned, is_deleted=False)
            .select_related('topic').order_by('topic__rank', 'topic__title_ENG', 'rank', 'name_ENG')
        )

    if request.method == 'POST':
        if form.is_valid():
            indicator = form.save()
            if in_modal:
                return JsonResponse({'ok': True, 'title': indicator.title_ENG})
            messages.success(request, 'Indicator added successfully.')
            return redirect('data_indicators')
        elif not in_modal:
            # 🔥 SHOW EXACT ERRORS
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")

    if in_modal:
        return render(
            request,
            'data_management/_indicator_modal_form.html',
            {
                'form': form,
                'heading': 'New indicator',
                'subheading': 'It joins the register under the categories you tick.',
                'submit_label': 'Create indicator',
                'action': request.path,
            },
            status=422 if form.is_bound else 200,
        )
    return render(request, 'data_management/indicator_form_page.html', {
        'form': form,
        'heading': 'New indicator',
        'subheading': 'It joins the register under the categories you tick.',
        'submit_label': 'Create indicator',
        'action': request.path,
    })

@login_required
def edit_indicator_page(request, pk):
    """Edit an indicator. Opened in a modal (an XMLHttpRequest) it answers with the form alone and, on
    save, with JSON; opened as a page of its own it behaves as before."""
    indicator = get_object_or_404(Indicator, id=pk)
    if not can_edit_indicator(request.user, indicator):
        raise PermissionDenied("You do not have permission to edit this indicator.")
    in_modal = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if request.method == 'POST':
        form = IndicatorForm(request.POST, request.FILES, instance=indicator)
        if form.is_valid():
            form.save()
            if in_modal:
                return JsonResponse({'ok': True, 'title': indicator.title_ENG})
            messages.success(request, 'Indicator updated successfully.')
            return redirect('data_indicators')
        elif not in_modal:
            # 🔥 SHOW EXACT ERRORS
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = IndicatorForm(instance=indicator)

    if in_modal:
        # 422 tells the modal the form came back with errors to show.
        return render(
            request,
            'data_management/_indicator_modal_form.html',
            {'form': form, 'indicator': indicator},
            status=422 if form.is_bound else 200,
        )
    return render(request, 'data_management/indicator_form_page.html', {'form': form, 'indicator': indicator})


@login_required
def add_indicator(request):
    user = request.user

    if request.method == 'POST':
        title = request.POST.get('title')
        code = request.POST.get('code')
        category_id = request.POST.get('category')
        unit = request.POST.get('unit')
        frequency = request.POST.get('frequency')
        if user.is_category_manager:
            is_verified = True
        else:
            is_verified = False


        category = get_object_or_404(Category, id=category_id)

        Indicator.objects.create(
            title_ENG=title,
            code=code,
            for_category=category,
            measurement_units=unit,
            frequency=frequency,
            is_verified=is_verified
        )
        messages.success(request, 'Indicator added successfully.')
    return redirect('indicators')

@login_required
def edit_indicator(request, pk):
    indicator = get_object_or_404(Indicator, id=pk)
    if not can_edit_indicator(request.user, indicator):
        raise PermissionDenied("You do not have permission to edit this indicator.")
    if request.method == 'POST':
        indicator.title_ENG = request.POST.get('title')
        indicator.code = request.POST.get('code')
        category_id = request.POST.get('category')
        indicator.for_category = get_object_or_404(Category, id=category_id)
        indicator.measurement_units = request.POST.get('unit')
        indicator.frequency = request.POST.get('frequency')
        indicator.save()
        messages.success(request, 'Indicator updated successfully.')
    return redirect('indicators')



######## Verification #########
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import render
from .utils import (
    get_manager_indicators,
    get_unverified_indicators,
    get_unverified_annual_data,
    get_unverified_quarter_data,
    get_unverified_month_data,
    get_action_context,
    get_field_changes_summary,
    get_related_object_info,
    

)

def is_category_manager(user):
    return user.is_authenticated and user.is_category_manager


def is_project_manager(user):
    """Full project access: superusers and global project managers."""
    return user.is_authenticated and (user.is_project_manager or user.is_superuser)


def can_access_projects_section(user):
    """Who may open the Projects area: full-access users, or a category manager
    who has been assigned at least one project."""
    return user.is_authenticated and (
        user.is_superuser
        or getattr(user, 'is_project_manager', False)
        or user.managed_projects.exists()
    )


def user_can_fill_project(user, project):
    """Whether `user` may fill/edit data for a specific project."""
    if not user.is_authenticated:
        return False
    if user.is_superuser or getattr(user, 'is_project_manager', False):
        return True
    if project is None:
        return False       # a sub-project that has lost its project belongs to nobody
    return project.managers.filter(pk=user.pk).exists()

def _review_filters(request, source):
    """The Quality Control tab and filters named in a query string or a posted form."""
    from . import quality
    kind = source.get('kind') if source.get('kind') in quality.KINDS else None
    query = (source.get('q') or '').strip()
    category = int(source['category']) if (source.get('category') or '').isdigit() else None
    return kind, query, category


@login_required
def verification_dashboard(request):
    """Quality Control: what is waiting for this reviewer, one tab per frequency plus new indicators."""
    from . import quality
    user = request.user
    if not quality.can_review(user):
        raise PermissionDenied("Only category managers and administrators review data.")
    kind, query, category = _review_filters(request, request.GET)
    totals = quality.counts(user)
    if kind is None:
        kind = next((k for k in quality.KINDS if totals[k]), 'annual')      # open on the first tab with work in it
    rows = quality.pending(user, kind, query, category)
    paginator = Paginator(rows, 50)
    page_obj = paginator.get_page(request.GET.get('page'))
    if kind != 'indicator':
        page_obj.object_list = quality.describe(page_obj.object_list, kind)

    scope = quality.review_categories(user)
    categories = Category.objects.filter(is_deleted=False).order_by('name_ENG')
    if scope is not None:
        categories = categories.filter(id__in=scope)
    filters = '&'.join(f'{k}={v}' for k, v in (('q', query), ('category', category or '')) if v)
    context = {
        'kind': kind,
        'kind_label': quality.KINDS[kind][1],
        'tabs': [{'key': k, 'label': spec[1], 'count': totals[k]} for k, spec in quality.KINDS.items()],
        'waiting': sum(totals.values()),
        'rows': page_obj, 'page_obj': page_obj, 'paginator': paginator,
        'shown': paginator.count,
        'query': query, 'category': category, 'categories': categories, 'filters': filters,
        'nothing_assigned': scope is not None and not scope,
    }
    return render(request, "data_management/verifications.html", context)


@login_required
def bulk_verify(request, model):
    """Approve or send back rows of one kind. Posted by the Quality Control page: `ids` with
    action=verify|reject, or row_verify / row_reject for a single row, or everything=1 for the whole
    filtered queue. Rows outside the reviewer's categories are left alone whatever is sent."""
    from . import quality
    from django.http import Http404
    from django.utils.http import url_has_allowed_host_and_scheme
    user = request.user
    if not quality.can_review(user):
        raise PermissionDenied("Only category managers and administrators review data.")
    if model not in quality.KINDS:
        raise Http404("Unknown kind of record.")
    if request.method == 'POST':
        post = request.POST
        action, ids = ('reject' if post.get('action') == 'reject' else 'verify'), post.getlist('ids')
        if post.get('row_verify'):
            action, ids = 'verify', [post['row_verify']]
        elif post.get('row_reject'):
            action, ids = 'reject', [post['row_reject']]
        _, query, category = _review_filters(request, post)
        done = quality.decide(user, model, ids, action, everything=post.get('everything') == '1' and action == 'verify', query=query, category=category)
        noun = 'indicator' if model == 'indicator' else 'value'
        if done:
            messages.success(request, f"{done} {noun}{'' if done == 1 else 's'} {'sent back' if action == 'reject' else 'approved'}.")
        else:
            messages.warning(request, "Nothing was changed. Select at least one row that is still waiting.")
        back = post.get('next') or ''
        if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
            return redirect(back)
    return redirect("verification_dashboard")


######## Documents ##########
from .forms import DocumentForm

def _document_categories(user):
    """The categories whose documents a person may file and change: None for an administrator (all of
    them), the assigned ones for a category manager or importer, and none at all for anyone else."""
    if user.is_superuser:
        return None
    if user.is_category_manager or user.is_importer:
        return Category.objects.filter(category_managers__manager=user, is_deleted=False).distinct()
    return Category.objects.none()


def _can_change_document(user, doc, mine):
    return mine is None or (doc.category_id is not None and mine.filter(id=doc.category_id).exists())


@login_required
def data_documents(request):
    user = request.user
    topic_id = request.GET.get('topic') if (request.GET.get('topic') or '').isdigit() else None
    query = (request.GET.get('q') or '').strip()

    # Base topics
    base_topics_qs = Topic.objects.prefetch_related('categories')

    if user.is_category_manager and not user.is_superuser:
        assigned_category_ids = CategoryAssignment.objects.filter(
            manager=user
        ).values_list('category_id', flat=True)
        topics_qs = base_topics_qs.filter(
            categories__id__in=assigned_category_ids
        ).distinct()
        categories_qs = Category.objects.filter(
            id__in=assigned_category_ids
        ).select_related('topic')
    else:
        topics_qs = base_topics_qs
        categories_qs = Category.objects.select_related('topic')
    if topic_id:
        categories_qs = categories_qs.filter(topic_id=topic_id)

    if user.is_superuser:
        documents_qs = Document.objects.all()      # including documents filed under no category
    else:
        documents_qs = Document.objects.filter(category__in=categories_qs)
    total = documents_qs.count() if not topic_id else None
    if topic_id:
        documents_qs = documents_qs.filter(topic_id=topic_id)
    if query:
        documents_qs = documents_qs.filter(
            Q(title_ENG__icontains=query) | Q(title_AMH__icontains=query)
            | Q(category__name_ENG__icontains=query) | Q(document_category__name_ENG__icontains=query)
        )
    documents_qs = documents_qs.select_related('topic', 'category', 'document_category').order_by('-id')

    mine = _document_categories(user)
    my_ids = None if mine is None else set(mine.values_list('id', flat=True))
    paginator = Paginator(documents_qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    for doc in page_obj:
        doc.can_edit = my_ids is None or doc.category_id in my_ids
        name = doc.file.name.rsplit('/', 1)[-1] if doc.file else ''
        doc.extension = name.rsplit('.', 1)[-1].upper()[:5] if '.' in name else ''

    context = {
        'topics': topics_qs,
        'categories': categories_qs,
        'category_count': categories_qs.count(),
        'selected_topic': int(topic_id) if topic_id else None,
        'documents': page_obj,
        'page_obj': page_obj,
        'paginator': paginator,
        'query': query,
        'filters': '&'.join(f'{k}={v}' for k, v in (('q', query), ('topic', topic_id)) if v),
        'total_count': total if total is not None else paginator.count,
        'can_add': mine is None or mine.exists(),
    }
    return render(request, 'data_management/documents.html', context)


def _document_form(request, doc=None):
    """Add or change a document, in the modal or on a page of its own. An administrator files anywhere;
    a category manager or importer only under the categories assigned to them, and an importer's
    document waits for a manager to mark it verified."""
    user = request.user
    mine = _document_categories(user)
    if mine is not None and not mine.exists():
        raise PermissionDenied("Only administrators, category managers and data importers can file documents.")
    if doc is not None and not _can_change_document(user, doc, mine):
        raise PermissionDenied("This document is filed under a category that is not assigned to you.")

    form = DocumentForm(request.POST or None, request.FILES or None, instance=doc)
    labels = {'title_ENG': 'Title', 'title_AMH': 'Title in Amharic', 'document_category': 'Document group', 'file_type': 'Kind of file', 'is_verified': 'Verified'}
    for name, label in labels.items():
        form.fields[name].label = label
    form.fields['is_verified'].help_text = 'Checked and ready for others to use.'
    form.fields['category'].queryset = (Category.objects.filter(is_deleted=False) if mine is None else mine).select_related('topic').order_by('topic__title_ENG', 'name_ENG')
    form.fields['category'].label_from_instance = lambda c: f'{c.name_ENG} ({c.topic.title_ENG})' if c.topic else c.name_ENG
    if mine is not None:
        form.fields['category'].required = True        # outside their categories they could not open it again
        form.fields['topic'].queryset = Topic.objects.filter(categories__in=mine).distinct()
    if not (user.is_superuser or user.is_category_manager):
        del form.fields['is_verified']

    def save(form):
        document = form.save(commit=False)
        if 'is_verified' not in form.fields and doc is None:
            document.is_verified = False
        if document.category_id and not document.topic_id:
            document.topic_id = document.category.topic_id
        document.save()
        return document

    return _pf_modal_form(
        request, form,
        heading='Edit document' if doc else 'Add a document',
        subheading=doc.title_ENG if doc else 'Upload a file and say where it belongs, so others can find it.',
        submit_label='Save changes' if doc else 'Add document',
        back_url=reverse('data_documents'),
        save=save,
    )


@login_required
def add_document(request):
    return _document_form(request)


@login_required
def edit_document(request, doc_id):
    return _document_form(request, get_object_or_404(Document, id=doc_id))



######## User Management Dashboard ##########

from django.contrib.auth import update_session_auth_hash

USER_ROLES = [
    ('admin', 'Administrators', 'Administrator'),
    ('manager', 'Category managers', 'Category manager'),
    ('importer', 'Data importers', 'Data importer'),
]
USER_ROLE_FILTERS = {
    'admin': Q(is_superuser=True),
    'manager': Q(is_category_manager=True, is_superuser=False),
    'importer': Q(is_importer=True, is_superuser=False),
}


def _manageable_users(user):
    """The accounts a person may see and change under User Management: an administrator all of them, a
    category manager the importers who report to them. Anyone else has no business here."""
    if user.is_superuser:
        return CustomUser.objects.all()
    if user.is_category_manager:
        return CustomUser.objects.filter(manager=user, is_importer=True)
    raise PermissionDenied("Only administrators and category managers can manage users.")


def _random_password():
    """A password for a new account or a reset: 14 characters, without the look-alikes (0/O, 1/l/I)."""
    import secrets
    alphabet = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(14))


def _assignable_categories(user):
    """The categories a person may hand to someone else: an administrator any, a manager their own."""
    categories = Category.objects.filter(is_deleted=False).select_related('topic')
    if not user.is_superuser:
        categories = categories.filter(category_managers__manager=user).distinct()
    return categories.order_by('topic__title_ENG', 'name_ENG')


@login_required
def user_management_dashboard(request):
    user = request.user
    try:
        scope = _manageable_users(user)
    except PermissionDenied:
        messages.error(request, "Access Denied.")
        return redirect('dashboard_index')

    query = (request.GET.get('q') or '').strip()
    role = request.GET.get('role') if request.GET.get('role') in USER_ROLE_FILTERS or request.GET.get('role') == 'inactive' else ''

    people = scope
    if query:
        people = people.filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(email__icontains=query)
            | Q(managed_categories__category__name_ENG__icontains=query)
        ).distinct()
    if role == 'inactive':
        people = people.filter(is_active=False)
    elif role:
        people = people.filter(USER_ROLE_FILTERS[role])
    people = people.select_related('manager').prefetch_related(
        Prefetch('managed_categories', queryset=CategoryAssignment.objects.select_related('category').order_by('category__name_ENG'))
    ).order_by('-is_active', 'first_name', 'last_name', 'email')

    paginator = Paginator(people, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    for person in page_obj:
        # An administrator can do everything, so their other roles add nothing to say.
        person.roles = ['Administrator'] if person.is_superuser else [
            label for flag, label in (
                (person.is_category_manager, 'Category manager'), (person.is_importer, 'Data importer'),
                (person.is_project_manager, 'Project manager'),
            ) if flag
        ]
        names = [a.category.name_ENG for a in person.managed_categories.all()]
        person.category_names = names[:3]
        person.more_categories = max(0, len(names) - 3)
        person.all_categories = ', '.join(names)
        person.initials = ((person.first_name[:1] + person.last_name[:1]) or person.email[:2]).upper()
        person.is_self = person.id == user.id

    # The role tabs double as the page's summary: each carries its own count.
    tabs = [{'key': '', 'label': 'Everyone', 'count': scope.count()}]
    if user.is_superuser:
        tabs += [{'key': key, 'label': label, 'count': scope.filter(USER_ROLE_FILTERS[key]).count()} for key, label, _ in USER_ROLES]
    inactive = scope.filter(is_active=False).count()
    if inactive or role == 'inactive':
        tabs.append({'key': 'inactive', 'label': 'Deactivated', 'count': inactive})

    uncovered = []
    if user.is_superuser:
        uncovered = list(Category.objects.filter(is_deleted=False, category_managers__isnull=True).select_related('topic').order_by('topic__title_ENG', 'name_ENG'))

    filters = '&'.join(f'{k}={v}' for k, v in (('q', query), ('role', role)) if v)
    context = {
        'people': page_obj, 'page_obj': page_obj, 'paginator': paginator,
        'tabs': tabs, 'role': role, 'query': query, 'filters': filters,
        'total': scope.count(),
        'uncovered': uncovered,
        'adds': 'user' if user.is_superuser else 'data importer',
    }
    return render(request, 'data_management/user_management.html', context)


@login_required
def manage_user_form(request, user_id=None):
    """Add or edit an account, in the modal (static/assets/js/modal_form.js) or on a page of its own.
    An administrator adds category managers and may edit anyone; a category manager adds and edits the
    importers who report to them, and can only hand out categories they manage themselves."""
    user = request.user
    scope = _manageable_users(user)
    instance = get_object_or_404(scope, id=user_id) if user_id else None
    form = UserAccountForm(
        request.POST or None, instance=instance, editor=user,
        categories=_assignable_categories(user),
        projects=ProjectInitiatives.objects.filter(is_initiative=False).order_by('title_ENG') if user.is_superuser else None,
    )
    in_modal = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        new_password = None
        with transaction.atomic():
            if instance:
                target = instance
                target.email, target.first_name, target.last_name = data['email'], data['first_name'], data['last_name']
                if 'is_active' in form.fields:
                    target.is_active = data['is_active']
                target.save()
            else:
                # A new account gets a password of its own, shown once to whoever created it.
                new_password = _random_password()
                base =data['email'].split('@')[0][:140] or 'user'
                username, n = base, 1
                while CustomUser.objects.filter(username=username).exists():
                    n += 1
                    username = f'{base}{n}'
                target = CustomUser.objects.create_user(
                    username=username, email=data['email'], first_name=data['first_name'], last_name=data['last_name'],
                    password=new_password,
                )
                if not user.is_superuser:
                    target.is_importer = True
                    target.manager = user
                    target.save()

            if 'role' in form.fields:
                # An administrator chose the role. Administrators also get is_staff, which the older
                # user pages and the Django admin site check.
                role = data['role']
                target.is_superuser = target.is_staff = role == 'admin'
                target.is_category_manager = role == 'manager'
                target.is_importer = role == 'importer'
                target.manager = data['reports_to'] if role == 'importer' else None
                target.save()

            # Replace only the assignments this editor is allowed to hand out; anything else stays.
            allowed = set(form.fields['categories'].queryset.values_list('id', flat=True))
            chosen = {c.id for c in data['categories']}
            held = set(CategoryAssignment.objects.filter(manager=target, category_id__in=allowed).values_list('category_id', flat=True))
            CategoryAssignment.objects.filter(manager=target, category_id__in=held - chosen).delete()
            CategoryAssignment.objects.bulk_create([CategoryAssignment(manager=target, category_id=i) for i in chosen - held])
            if 'projects' in form.fields:
                target.managed_projects.set(data['projects'])

            if instance and data.get('reset_password'):
                new_password = _random_password()
                target.set_password(new_password)
                target.last_reset_password = timezone.now()
                target.save(update_fields=['password', 'last_reset_password'])

        name = target.get_full_name() or target.email
        if in_modal:
            reply = {'ok': True, 'title': name}
            if new_password:
                # Shown once in the modal and never stored anywhere readable.
                reply['secret'] = {
                    'heading': f'Password for {name}',
                    'text': f'Give this to them yourself. It is shown only now. They sign in with {target.email} and can change it under Edit Profile.',
                    'value': new_password,
                }
            return JsonResponse(reply)
        if new_password:
            messages.success(request, f"User {name} saved. Their password is {new_password} (shown only now).")
            return redirect('user_management_dashboard')
        messages.success(request, f"User {name} saved successfully.")
        return redirect('user_management_dashboard')

    context = {
        'form': form,
        'instance': instance,
        'heading': 'Edit user' if instance else 'Add a user' if user.is_superuser else 'Add a data importer',
        'subheading': instance.email if instance else (
            'Choose what they are allowed to do, then the categories they work on.' if user.is_superuser
            else 'They will enter data for the categories you choose, and report to you.'
        ),
        'submit_label': 'Save changes' if instance else 'Add user',
        'action': request.path,
        'list_url': reverse('user_management_dashboard'),
    }
    if in_modal:
        return render(request, 'data_management/_user_modal_form.html', context, status=422 if form.is_bound else 200)
    return render(request, 'data_management/user_form.html', context)



@login_required
def edit_profile(request):
    user = request.user

    # Two forms on one page, told apart by `action`: who you are, and your password. Each saves on its own,
    # so a mistake in one never blocks the other. The password form is Django's own, with its validators.
    from django.contrib.auth.forms import PasswordChangeForm
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError

    action = request.POST.get('action') if request.method == 'POST' else ''
    profile = {'first_name': user.first_name, 'last_name': user.last_name, 'email': user.email}
    profile_errors = {}
    password_form = PasswordChangeForm(user, request.POST if action == 'password' else None)
    for field in password_form.fields.values():
        field.widget.attrs.pop('autofocus', None)

    if action == 'profile':
        profile = {key: (request.POST.get(key) or '').strip() for key in profile}
        if not profile['first_name']:
            profile_errors['first_name'] = 'Enter your first name.'
        if not profile['last_name']:
            profile_errors['last_name'] = 'Enter your last name.'
        try:
            validate_email(profile['email'])
        except ValidationError:
            profile_errors['email'] = 'Enter a valid email address.'
        else:
            if CustomUser.objects.filter(email__iexact=profile['email']).exclude(pk=user.pk).exists():
                profile_errors['email'] = 'Another account already uses this email.'
        if not profile_errors:
            user.first_name, user.last_name, user.email = profile['first_name'], profile['last_name'], profile['email']
            user.save(update_fields=['first_name', 'last_name', 'email'])
            messages.success(request, "Profile saved.")
            return redirect('edit_profile')
    elif action == 'password' and password_form.is_valid():
        password_form.save()
        update_session_auth_hash(request, user)  # keeps user logged in
        messages.success(request, "Password changed.")
        return redirect('edit_profile')

    return render(request, 'data_management/edit_profile.html', {
        'user_obj': user,
        'profile': profile,
        'profile_errors': profile_errors,
        'password_form': password_form,
        'role_name': 'Administrator' if user.is_superuser else 'Category manager' if user.is_category_manager
        else 'Data importer' if user.is_importer else 'Project manager' if user.is_project_manager else 'Viewer',
    }, status=422 if profile_errors or (action == 'password' and password_form.errors) else 200)



######### Logging ##########
from auditlog.models import LogEntry
from django.db.models import Q


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser, login_url='/user-management/login/')
def audit_log_view(request):
    """Display audit log for admin - shows all actions by data importers and category managers"""
    # Filter to only show actions by data importers and category managers
    # Use select_related for better performance
    # Note: We filter by actor to ensure we only show actions by importers/managers
    # For delete actions, the actor should be captured by AuditlogMiddleware
    from . import audit_display
    # Everyone's actions are shown, administrators' included: a log that leaves some people out is not a log.
    logs = LogEntry.objects.select_related('actor', 'content_type').order_by('-timestamp')
    
    # Get filter parameters
    action_type = request.GET.get('action', '')
    user_type = request.GET.get('user_type', '')
    user_id = request.GET.get('user', '')
    model_name = request.GET.get('model', '')
    
    # Apply filters
    if action_type in ('0', '1', '2'):
        logs = logs.filter(action=action_type)
    if user_type == 'importer':
        logs = logs.filter(actor__is_importer=True)
    elif user_type == 'manager':
        logs = logs.filter(actor__is_category_manager=True)
    elif user_type == 'admin':
        logs = logs.filter(actor__is_superuser=True)
    if user_id.isdigit():
        logs = logs.filter(actor_id=user_id)
    if model_name:
        logs = logs.filter(content_type__model=model_name.lower())
    
    # Pagination
    paginator = Paginator(logs, 50)  # Show 50 entries per page
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # Enrich logs with additional context
    enriched_logs = []
    for log in page_obj:
        log_data = {
            'log': log,
            'context': get_action_context(log),
            'field_changes': get_field_changes_summary(log),
            'related_object': get_related_object_info(log),
            'record': audit_display.record_label(log.content_type.model),
        }
        log_data['changes'], log_data['more_changes'] = audit_display.changes(log)
        enriched_logs.append(log_data)
    
    # Get all importers and managers for filter dropdown
    importers = CustomUser.objects.filter(is_importer=True).order_by('email')
    managers = CustomUser.objects.filter(is_category_manager=True).order_by('email')
    people = CustomUser.objects.filter(id__in=LogEntry.objects.exclude(actor=None).values('actor_id').distinct()).order_by('first_name', 'last_name', 'email')
    
    # Get model names for filter
    model_names = ['Indicator', 'AnnualData', 'MonthData', 'QuarterData', 'KPIRecord']
    
    # Get topics for navigation (same logic as other views)
    if request.user.is_superuser:
        topics = Topic.objects.prefetch_related('categories').filter(is_initiative=False)
    else:
        # For non-superusers, get topics based on category assignments
        if request.user.is_importer and hasattr(request.user, 'manager') and request.user.manager:
            target_manager = request.user.manager
        else:
            target_manager = request.user
        
        assigned_category_ids = CategoryAssignment.objects.filter(manager=target_manager).values_list('category_id', flat=True)
        topics = Topic.objects.filter(
            categories__id__in=assigned_category_ids,
            is_initiative=False
        ).prefetch_related(
            Prefetch(
                'categories',
                queryset=Category.objects.filter(id__in=assigned_category_ids).prefetch_related('indicators'),
                to_attr='prefetched_categories'
            )
        ).distinct()
    
    context = {
        'page_obj': page_obj,
        'logs': enriched_logs,
        'importers': importers,
        'managers': managers,
        'model_names': model_names,
        'action_type': action_type,
        'user_type': user_type,
        'user_id': user_id,
        'model_name': model_name,
        'people': people,
        'records': [(name, audit_display.record_label(name)) for name in model_names],
        'filters': '&'.join(f'{k}={v}' for k, v in (('action', action_type), ('user_type', user_type), ('user', user_id), ('model', model_name)) if v),
        'topics': topics,  # Add topics for navigation
    }

    return render(request, 'data_management/audit_log.html', context)








############## Projects ############

# Standard sub-project table columns. New sub-projects are seeded with these
# headers plus a number of empty rows so the detail grid opens ready to fill.
SUBPROJECT_HEADERS = [
    "Name", "Pictures", "Description", "Location", "Amount of investment", "Potential",
    "Start date", "End date", "Number of beneficiaries",
    "UDPP-Plan", "UDPP-Performance", "UDPP-Percentage",
    "UDFP-Plan", "UDFP-Performance", "UDFP-Percentage",
    "List of major challengs"
]
SUBPROJECT_DEFAULT_ROWS = 8


def default_subproject_content(empty_rows=SUBPROJECT_DEFAULT_ROWS):
    """Headers + N blank rows, as the JSON string SubProject.content expects."""
    blank_row = ["" for _ in SUBPROJECT_HEADERS]
    content = [SUBPROJECT_HEADERS] + [list(blank_row) for _ in range(empty_rows)]
    return json.dumps(content)


def _pf_modal_form(request, form, *, heading, subheading, submit_label, back_url, save=None):
    """_modal_form for lists whose address takes arguments: `back_url` is a path, not a URL name, and
    `save` may finish the record itself (it is given the valid form and returns what was saved)."""
    in_modal = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.method == 'POST' and form.is_valid():
        saved = save(form) if save else form.save()
        title = getattr(saved, 'title_ENG', None) or str(saved)
        if in_modal:
            return JsonResponse({'ok': True, 'title': title})
        messages.success(request, f'Saved: {title}')
        return redirect(back_url)
    context = {
        'form': form, 'heading': heading, 'subheading': subheading, 'submit_label': submit_label,
        'action': request.path, 'list_url': back_url,
    }
    if in_modal:
        return render(request, 'data_management/_modal_form.html', context, status=422 if form.is_bound else 200)
    return render(request, 'data_management/form_page.html', context)


def _project_form_labels(form):
    labels = {'title_ENG': 'Name', 'title_AMH': 'Name in Amharic', 'image': 'Picture', 'image_icons': 'Icon'}
    for name, label in labels.items():
        if name in form.fields:
            form.fields[name].label = label
    if 'description' in form.fields:
        form.fields['description'].widget.attrs['rows'] = 4
    return form


def _record_progress(sub_project):
    """How much of a sub-project's record is filled in: (filled, fields), counting only the fields
    typed on its page (Name, Pictures and Description come from the sub-project itself)."""
    try:
        content = json.loads(sub_project.content) if isinstance(sub_project.content, str) else (sub_project.content or [])
        headers, row = content[0], (content[1] if len(content) > 1 else [])
    except (ValueError, TypeError, IndexError, KeyError):
        return 0, 0
    own = [i for i, h in enumerate(headers) if h not in ('Name', 'Pictures', 'Description')]
    return sum(1 for i in own if i < len(row) and str(row[i] or '').strip()), len(own)


@login_required
@user_passes_test(can_access_projects_section, login_url='/data-management/')
def projects(request):
    query = (request.GET.get('q') or '').strip()
    # Only real projects (not initiatives) are listed here.
    projects = ProjectInitiatives.objects.filter(is_initiative=False)
    # Full-access users see all; assigned category managers see only theirs.
    full_access = request.user.is_superuser or request.user.is_project_manager
    if not full_access:
        projects = projects.filter(managers=request.user)
    total = projects.count()
    if query:
        projects = projects.filter(Q(title_ENG__icontains=query) | Q(title_AMH__icontains=query) | Q(description__icontains=query))
    projects = projects.annotate(sub_count=Count('sub_projects', distinct=True)).prefetch_related('managers').order_by('title_ENG')
    return render(request, 'data_management/projects.html', {
        "projects": projects,
        "total_count": total,
        "query": query,
        "can_manage": full_access,
    })

@login_required
@user_passes_test(is_project_manager, login_url='/data-management/')
def manage_project(request, pk=None):
    # If pk is provided, we are editing; otherwise, adding. Initiatives are not managed here.
    project = get_object_or_404(ProjectInitiatives, pk=pk, is_initiative=False) if pk else None
    form = _project_form_labels(ProjectInitiativesForm(request.POST or None, request.FILES or None, instance=project))
    return _pf_modal_form(
        request, form,
        heading='Edit project' if project else 'New project',
        subheading=project.title_ENG if project else 'A project holds the sub-projects whose progress is reported.',
        submit_label='Save changes' if project else 'Create project',
        back_url=reverse('projects_data_management'),
    )


@login_required
def sub_projects(request , id):
    parent_project = get_object_or_404(ProjectInitiatives, id=id)
    if not user_can_fill_project(request.user, parent_project):
        messages.error(request, "You are not assigned to this project.")
        return redirect('projects_data_management')
    if request.method == 'POST':
        # Handle form submission for adding a new project
        form = SubProjectForm(request.POST)
        if form.is_valid():
            sub_project = form.save(commit=False)
            sub_project.project = parent_project
            sub_project.content = default_subproject_content()
            sub_project.save()  # Save the new project
            return redirect('sub_projects_data_management' , id=id)  # Redirect to the list of projects after saving
    query = (request.GET.get('q') or '').strip()
    projects = SubProject.objects.filter(project__id=id).order_by('title_ENG')
    total = projects.count()
    if query:
        projects = projects.filter(Q(title_ENG__icontains=query) | Q(title_AMH__icontains=query) | Q(description__icontains=query))
    projects = list(projects)
    for sub in projects:
        sub.filled, sub.fields = _record_progress(sub)
        sub.filled_percent = round(100 * sub.filled / sub.fields) if sub.fields else 0
    context = {
        "parent_project" : parent_project,
        "projects" : projects,
        "total_count": total,
        "query": query,
        "can_manage": is_project_manager(request.user),
        "form" : SubProjectForm(),
    }
    return render(request , 'data_management/sub_projects.html' , context)


@login_required
def manage_sub_project(request, parent_id, pk=None):
    parent_project = get_object_or_404(ProjectInitiatives, id=parent_id)
    if not user_can_fill_project(request.user, parent_project):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            raise PermissionDenied("You are not assigned to this project.")
        messages.error(request, "You are not assigned to this project.")
        return redirect('projects_data_management')
    # A sub-project is reached only through its own project, so nobody edits another project's by its number.
    sub_project = get_object_or_404(SubProject, pk=pk, project=parent_project) if pk else None

    # Editing also offers the picture and icon; a new one is seeded with the standard record.
    form_class = SubProjectDetailForm if sub_project else SubProjectForm
    form = _project_form_labels(form_class(request.POST or None, request.FILES or None, instance=sub_project))

    def save(form):
        instance = form.save(commit=False)
        instance.project = parent_project
        if not sub_project:
            instance.content = default_subproject_content()
        instance.save()
        return instance

    back = request.GET.get('next') or ''
    if not (back.startswith('/') and not back.startswith('//')):
        back = reverse('sub_projects_data_management', args=[parent_id])
    return _pf_modal_form(
        request, form,
        heading='Edit sub-project' if sub_project else 'New sub-project',
        subheading=sub_project.title_ENG if sub_project else f'Under {parent_project.title_ENG}. Its record opens ready to fill in.',
        submit_label='Save changes' if sub_project else 'Create sub-project',
        back_url=back,
        save=save,
    )




@login_required
def sub_project_detail(request, id):
    project = get_object_or_404(SubProject, id=id)
    if not user_can_fill_project(request.user, project.project):
        if request.method == "POST":
            return JsonResponse({"error": "Not allowed"}, status=403)
        messages.error(request, "You are not assigned to this project.")
        return redirect('projects_data_management')

    if request.method == "POST":
        try:
            data = json.loads(request.body)  # Parse JSON from request
            project.content = json.dumps(data.get("data", []))  # Update content
            project.save()  # Save the changes
            return JsonResponse({"message": "Project updated successfully"}, status=200)
        except json.JSONDecodeError:
            return JsonResponse({"error": "Invalid JSON format"}, status=400)

    # Handling GET request
    if hasattr(project, "content"):
        if isinstance(project.content, str):
            try:
                projects_json = json.loads(project.content)
            except json.JSONDecodeError:
                projects_json = {"error": "Invalid JSON format in content field"}
        else:
            projects_json = project.content  
    else:
        projects_json = json.loads(serialize("json", [project]))[0]["fields"]

    context = {
        "projects": json.dumps(projects_json),
        "projects_data": projects_json,
        "project" : project,
        "field_form": SubProjectDetailForm(instance=project),
    }
    return render(request, "data_management/sub_project_detail.html", context)


@login_required
def update_sub_project_fields(request, id):
    """Save the sub-project's own fields (title/description/images) from the detail page."""
    sub_project = get_object_or_404(SubProject, id=id)
    if not user_can_fill_project(request.user, sub_project.project):
        messages.error(request, "You are not assigned to this project.")
        return redirect('projects_data_management')
    if request.method == 'POST':
        form = SubProjectDetailForm(request.POST, request.FILES, instance=sub_project)
        if form.is_valid():
            form.save()  # content/data are untouched here; save() re-derives data
            messages.success(request, 'Sub-project details updated.')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    return redirect('detail_sub_project', id=id)


# -------- Excel import / template for sub-project data grid --------

def _read_uploaded_table(uploaded_file):
    """Return the uploaded sheet as a list of string rows (xlsx or csv)."""
    name = (uploaded_file.name or "").lower()
    rows = []
    if name.endswith(".csv"):
        import csv, io
        text = uploaded_file.read().decode("utf-8-sig", errors="replace")
        for row in csv.reader(io.StringIO(text)):
            rows.append(["" if c is None else str(c).strip() for c in row])
    else:
        import openpyxl
        wb = openpyxl.load_workbook(uploaded_file, data_only=True)
        ws = wb.active
        for row in ws.iter_rows(values_only=True):
            rows.append(["" if c is None else str(c).strip() for c in row])
    return rows


@login_required
def import_sub_project(request, id):
    """Replace a sub-project's data grid from an uploaded Excel/CSV file."""
    sub_project = get_object_or_404(SubProject, id=id)
    if not user_can_fill_project(request.user, sub_project.project):
        messages.error(request, "You are not assigned to this project.")
        return redirect('projects_data_management')

    if request.method == 'POST' and request.FILES.get('file'):
        try:
            rows = _read_uploaded_table(request.FILES['file'])
        except Exception:
            messages.error(request, "Could not read the file. Please upload a valid .xlsx or .csv.")
            return redirect('detail_sub_project', id=id)

        if not rows:
            messages.error(request, "The uploaded file is empty.")
            return redirect('detail_sub_project', id=id)

        # Map the file's columns onto our canonical headers (by name, case-insensitive),
        # so column order/extra columns in the file don't matter.
        file_headers = [h.strip() for h in rows[0]]
        header_lookup = {h.lower(): i for i, h in enumerate(file_headers)}

        content = [list(SUBPROJECT_HEADERS)]
        for raw in rows[1:]:
            if not any(cell.strip() for cell in raw):
                continue  # skip fully blank rows
            mapped = []
            for header in SUBPROJECT_HEADERS:
                idx = header_lookup.get(header.lower())
                mapped.append(raw[idx] if idx is not None and idx < len(raw) else "")
            content.append(mapped)

        sub_project.content = json.dumps(content)
        sub_project.save()  # SubProject.save() re-derives `data` from `content`
        messages.success(request, f"Imported {len(content) - 1} row(s) from {request.FILES['file'].name}.")
    else:
        messages.error(request, "Please choose a file to import.")

    return redirect('detail_sub_project', id=id)


@login_required
@user_passes_test(can_access_projects_section, login_url='/data-management/')
def sub_project_template(request):
    """Download a blank .xlsx with the standard sub-project columns."""
    import openpyxl
    from django.http import HttpResponse

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SubProject"
    ws.append(list(SUBPROJECT_HEADERS))
    for _ in range(SUBPROJECT_DEFAULT_ROWS):
        ws.append(["" for _ in SUBPROJECT_HEADERS])

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = 'attachment; filename="sub_project_template.xlsx"'
    wb.save(response)
    return response


# @login_required
# @api_view(['POST'])
# def edit_project(request):
#     id = request.POST.get('id') 
#     title_ENG = request.POST.get('title_ENG')
#     title_AMH = request.POST.get('title_AMH')
#     description = request.POST.get('description')
#     is_initiative = request.POST.get('is_initiative')  # Will be "on" if checked, None if not

#     # Convert checkbox value to boolean
#     is_initiative = True if is_initiative in ["on", "true", "True", True] else False

#     print("ID:", id)
#     print("Title ENG:", title_ENG)      
#     print("Title AMH:", title_AMH)
#     print("Description:", description)
#     print("Is Initiative:", is_initiative)

#     try:
#         project = ProjectInitiatives.objects.get(id=id)
#         project.title_ENG = title_ENG
#         project.title_AMH = title_AMH
#         project.description = description
#         project.is_initiative = is_initiative  # save it
#         project.save()
#         response = {'success': True}
#     except Exception as e:
#         print("Error:", e)
#         response = {'success': False}

#     return Response(response)


# @login_required
# @api_view(['POST'])
# def edit_sub_project(request):    
#     id = request.POST.get('id') 
#     title_ENG = request.POST.get('title_ENG')
#     title_AMH = request.POST.get('title_AMH')
#     description = request.POST.get('description')
#     is_regional = request.POST.get('is_regional')  # Will be "true" or "false" as string



#     try:
#         project = SubProject.objects.get(id=id)
#         project.title_ENG = title_ENG
#         project.title_AMH = title_AMH
#         project.description = description
        
#         # Convert "true"/"false" string to boolean
#         project.is_regional = str(is_regional).lower() == "true"

#         project.save()
#         response = {'success': True}
#     except SubProject.DoesNotExist:
#         response = {'success': False, 'error': 'Project not found'}
#     except Exception as e:
#         response = {'success': False, 'error': str(e)}

#     return Response(response)

  

# @login_required
# def delete_project(request, id):
#     project = ProjectInitiatives.objects.get(id=id)    
#     project.delete()
#     messages.success(request, '😀 Hello User, Project Successfully Deleted')
#     return redirect('projects')

# @login_required
# def delete_sub_project(request, id):
#     project = SubProject.objects.get(id=id)  
#     parent_id = project.project.id  
#     project.delete()
#     messages.success(request, '😀 Hello User, Project Successfully Deleted')
#     return redirect('sub_projects' , id=parent_id)
