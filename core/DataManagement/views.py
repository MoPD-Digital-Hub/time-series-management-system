import json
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
    indicators_with_any_data = AnnualData.objects.values('indicator').distinct().count()
    data_gap_count = total_indicators - indicators_with_any_data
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
    topics = Topic.objects.prefetch_related('categories__indicators').filter()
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
    topics_list = list(base_query.prefetch_related(Prefetch('categories', queryset=cats, to_attr='shown_categories')))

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

@login_required
def data_entry(request):
    user = request.user

    # ----------------------------
    # Filters — all state lives in the querystring so it survives paging,
    # year navigation and re-filtering.
    # ----------------------------
    def _param(name):
        value = request.GET.get(name)
        return value if value not in (None, '', 'None') else None

    topic_id = _param('topic')
    category_id = _param('category')
    indicator_ids = [i for i in request.GET.getlist('indicators') if i]

    # ----------------------------
    # STEP 1: User scope
    # ----------------------------
    # An administrator enters data for any indicator, whatever other roles the account has.
    if not user.is_superuser and (user.is_category_manager or user.is_importer):
        user_category_ids = CategoryAssignment.objects.filter(
            manager=user
        ).values_list('category', flat=True)

        topics_qs = Topic.objects.filter(
            categories__id__in=user_category_ids
        ).distinct()

        base_categories = Category.objects.filter(id__in=user_category_ids)
    else:
        topics_qs = Topic.objects.all()
        base_categories = Category.objects.all()

    # ----------------------------
    # STEP 2: Categories for the dropdown (scoped by topic)
    # ----------------------------
    categories_qs = base_categories
    if topic_id:
        categories_qs = categories_qs.filter(topic_id=topic_id)

    # ----------------------------
    # STEP 3: Indicators list (dropdown) — narrowed by the chosen category too
    # ----------------------------
    indicator_categories = categories_qs
    if category_id:
        indicator_categories = categories_qs.filter(id=category_id)

    base_indicator_qs = Indicator.objects.filter(
        for_category__in=indicator_categories,
        is_verified=True
    ).distinct()

    # -------------------------------
    # STEP 4: Table indicators (apply user selection)
    # -------------------------------
    if indicator_ids:
        indicators_qs = base_indicator_qs.filter(id__in=indicator_ids)
    else:
        indicators_qs = base_indicator_qs

    # ----------------------------
    # STEP 5: Pagination
    # ----------------------------
    page = request.GET.get('page', 1)
    paginator = Paginator(indicators_qs, 100)  # 100 indicators per page
    try:
        indicators_page = paginator.page(page)
    except PageNotAnInteger:
        indicators_page = paginator.page(1)
    except EmptyPage:
        indicators_page = paginator.page(paginator.num_pages)

    # ----------------------------
    # Time dimensions (dynamic, navigable window of years by Ethiopian year)
    # ----------------------------
    from django.db.models import Max
    ANNUAL_WIN, QUARTER_WIN, MONTH_WIN, STEP = 5, 1, 1, 5

    latest = DataPoint.objects.aggregate(mx=Max('year_EC'))['mx']
    default_end = latest or 2017
    try:
        year_end = int(request.GET.get('yend', default_end))
    except (TypeError, ValueError):
        year_end = default_end

    def year_window(win):
        # Ascending list ending at year_end; GC derived like DataPoint.save().
        return [{'ec': y, 'gc': f'{y + 7}/{y + 8}'}
                for y in range(year_end - win + 1, year_end + 1)]

    years_annual = year_window(ANNUAL_WIN)
    years_quarterly = year_window(QUARTER_WIN)
    years_monthly = year_window(MONTH_WIN)

    # Prev/Next links preserve the current filters (topic, category, ...).
    nav = request.GET.copy()
    nav['yend'] = year_end - STEP
    years_prev_url = '?' + nav.urlencode()
    nav['yend'] = year_end + STEP
    years_next_url = '?' + nav.urlencode()

    # Query string (minus page) so pagination keeps the active filters.
    keep = request.GET.copy()
    keep.pop('page', None)
    base_qs = keep.urlencode()

    quarters = Quarter.objects.all().order_by('number')
    months = Month.objects.all().order_by('number')

    # ----------------------------
    # Data maps (keyed by year_EC so any year renders, even unsaved ones)
    # ----------------------------
    annual_map = {}
    for row in AnnualData.objects.filter(indicator__in=indicators_page).select_related('for_datapoint'):
        if row.for_datapoint:
            annual_map.setdefault(row.indicator_id, {})[row.for_datapoint.year_EC] = row.performance

    quarter_map = {}
    for row in QuarterData.objects.filter(indicator__in=indicators_page).select_related('for_datapoint'):
        if row.for_datapoint:
            quarter_map.setdefault(row.indicator_id, {}) \
                       .setdefault(row.for_datapoint.year_EC, {})[row.for_quarter_id] = row.performance

    month_map = {}
    for row in MonthData.objects.filter(indicator__in=indicators_page).select_related('for_datapoint'):
        if row.for_datapoint:
            month_map.setdefault(row.indicator_id, {}) \
                     .setdefault(row.for_datapoint.year_EC, {})[row.for_month_id] = row.performance

    context = {
        'topics': topics_qs,
        'categories': categories_qs,
        'indicators_list': base_indicator_qs[:300],  # dropdown
        'indicators': indicators_page,  # paginated indicators
        'years_annual': years_annual,
        'years_quarterly': years_quarterly,
        'years_monthly': years_monthly,
        'year_end': year_end,
        'years_prev_url': years_prev_url,
        'years_next_url': years_next_url,
        'base_qs': base_qs,
        'quarters': quarters,
        'months': months,
        'annual_map': annual_map,
        'quarter_map': quarter_map,
        'month_map': month_map,
        'selected_topic': int(topic_id) if topic_id else None,
        'selected_category': int(category_id) if category_id else None,
        'selected_indicators': list(map(int, indicator_ids)),
        'paginator': paginator,
        'page_obj': indicators_page,
    }

    return render(request, 'data_management/data_entry.html', context)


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
    return render(request, 'data_management/add_indicator.html', {'form': form})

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
    return render(
        request,
        'data_management/edit_indicator.html',
        {'form': form, 'indicator': indicator}
    )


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
    return project.managers.filter(pk=user.pk).exists()

@login_required
@user_passes_test(is_category_manager)
def verification_dashboard(request):
    context = {
        "indicators": get_unverified_indicators(request.user),
        "annual_data": get_unverified_annual_data(request.user),
        "quarter_data": get_unverified_quarter_data(request.user),
        "month_data": get_unverified_month_data(request.user),
    }
    return render(request, "data_management/verifications.html", context)

@login_required
@user_passes_test(lambda u: u.is_category_manager)
def bulk_verify(request, model):
    model_map = {
        "indicator": Indicator,
        "annual": AnnualData,
        "quarter": QuarterData,
        "month": MonthData,
    }

    ids = request.POST.getlist("ids")

    model_map[model].objects.filter(
        id__in=ids
    ).update(
        is_verified=True
    )

    return redirect("verification_dashboard")


######## Documents ##########
from .forms import DocumentForm

@login_required
def data_documents(request):
    user = request.user
    topic_id = request.GET.get('topic')

    # Base topics
    base_topics_qs = Topic.objects.prefetch_related('categories')

    if user.is_category_manager and user.is_category_manager:
        assigned_category_ids = CategoryAssignment.objects.filter(
            manager=user
        ).values_list('category_id', flat=True)
        topics_qs = base_topics_qs.filter(
            categories__id__in=assigned_category_ids
        ).distinct()
        categories_qs = Category.objects.filter(
            id__in=assigned_category_ids
        ).select_related('topic')
        if topic_id:
            categories_qs = categories_qs.filter(topic_id=topic_id)
    else:
        topics_qs = base_topics_qs
        categories_qs = Category.objects.select_related('topic')
        if topic_id:
            categories_qs = categories_qs.filter(topic_id=topic_id)

    documents_qs = Document.objects.filter(category__in=categories_qs)
    if topic_id:
        documents_qs = documents_qs.filter(topic_id=topic_id)

    context = {
        'topics': topics_qs,
        'categories': categories_qs,
        'category_count': categories_qs.count(),
        'selected_topic': int(topic_id) if topic_id else None,
        'documents': documents_qs.order_by('-id'),
    }
    return render(request, 'data_management/documents.html', context)



@login_required
def add_document(request):
    if request.method == 'POST':
        form = DocumentForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, "Document added successfully.")
            return redirect('data_documents')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = DocumentForm()
    
    return render(request, 'data_management/add_document.html', {
        'form': form
    })


@login_required
def edit_document(request, doc_id):
    doc = get_object_or_404(Document, id=doc_id)

    if request.method == 'POST':
        form = DocumentForm(request.POST, request.FILES, instance=doc)
        if form.is_valid():
            form.save()
            messages.success(request, "Document updated successfully.")
            return redirect('data_documents')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = DocumentForm(instance=doc)
    
    return render(request, 'data_management/edit_document.html', {
        'form': form,
        'doc': doc
    })



######## User Management Dashboard ##########

from django.contrib.auth import update_session_auth_hash

@login_required
def user_management_dashboard(request):
    user = request.user
    
    if user.is_superuser:
        # Admin sees all Managers
        users_to_manage = CustomUser.objects.filter(is_category_manager=True).prefetch_related('managed_categories__category')
        role_label = "Category Managers"
        
        # Admin Stats
        stats = {
            'total_users': CustomUser.objects.count(),
            'managers': users_to_manage.count(),
            'importers': CustomUser.objects.filter(is_importer=True).count(),
            'unassigned_cats': Category.objects.filter(category_managers__isnull=True).count()
        }
    elif user.is_category_manager:
        # Manager sees only THEIR Importers
        users_to_manage = CustomUser.objects.filter(manager=user, is_importer=True).prefetch_related('managed_categories__category')
        role_label = "Data Importers"
        
        # Manager Stats
        stats = {
            'total_users': users_to_manage.count(),
            'my_cats': CategoryAssignment.objects.filter(manager=user).count(),
            'active_importers': users_to_manage.filter(is_active=True).count()
        }
    else:
        messages.error(request, "Access Denied.")
        return redirect('dashboard_index')

    context = {
        'users': users_to_manage,
        'role_label': role_label,
        'stats': stats,
        'all_topics': Topic.objects.prefetch_related('categories').all()
    }
    return render(request, 'data_management/user_management.html', context)


@login_required
def manage_user_form(request, user_id=None):
    """Handles both Adding and Editing Users"""
    instance = get_object_or_404(CustomUser, id=user_id) if user_id else None
    user = request.user
    
    # Determine what categories can be assigned
    if user.is_superuser:
        available_topics = Topic.objects.prefetch_related('categories').all()
        # Add managed_categories as categories for template consistency
        for topic in available_topics:
            topic.managed_categories = topic.categories.all()
    else:
        # Categories managed by the current user
        my_cats = CategoryAssignment.objects.filter(manager=user).values_list('category_id', flat=True)
        
        # Topics that have at least one of these categories
        available_topics = Topic.objects.filter(categories__id__in=my_cats).distinct()
        
        # Prefetch only the categories the manager can assign
        available_topics = available_topics.prefetch_related(
            Prefetch(
                'categories',
                queryset=Category.objects.filter(id__in=my_cats),
                to_attr='managed_categories'
            )
        )


    if request.method == 'POST':
        email = request.POST.get('email')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        selected_categories = request.POST.getlist('categories')

        # Create or Update User
        if not instance:
            # Create logic (Password defaults to 'mopd@1234' for simplicity)
            target_user = CustomUser.objects.create_user(
                username=email.split('@')[0],
                email=email,
                first_name=first_name,
                last_name=last_name,
                password='mopd@1234'
            )
            # Assign Role based on Creator
            if user.is_superuser:
                target_user.is_category_manager = True
            else:
                target_user.is_importer = True
                target_user.manager = user
            target_user.save()
        else:
            target_user = instance
            target_user.email = email
            target_user.first_name = first_name
            target_user.last_name = last_name
            target_user.save()

        # Handle Category Assignments
        CategoryAssignment.objects.filter(manager=target_user).delete()
        for cat_id in selected_categories:
            CategoryAssignment.objects.create(manager=target_user, category_id=cat_id)

        # Handle Project Assignments (superuser only)
        if user.is_superuser:
            selected_projects = request.POST.getlist('projects')
            target_user.managed_projects.set(
                ProjectInitiatives.objects.filter(id__in=selected_projects, is_initiative=False)
            )

        messages.success(request, f"User {target_user.get_full_name()} saved successfully.")
        return redirect('user_management_dashboard')

    context = {
        'instance': instance,
        'all_topics': available_topics,
        'assigned_cat_ids': instance.managed_categories.values_list('category_id', flat=True) if instance else [],
        'all_projects': ProjectInitiatives.objects.filter(is_initiative=False).order_by('title_ENG'),
        'assigned_project_ids': list(instance.managed_projects.values_list('id', flat=True)) if instance else [],
        'title': "Edit User" if instance else "Add New User"
    }
    return render(request, 'data_management/user_form.html', context)



@login_required
def edit_profile(request):
    user = request.user

    if request.method == 'POST':
        user.first_name = request.POST.get('first_name')
        user.last_name = request.POST.get('last_name')
        user.email = request.POST.get('email')

        password = request.POST.get('password')
        confirm_password = request.POST.get('confirm_password')

        if password:
            if password != confirm_password:
                messages.error(request, "Passwords do not match.")
                return redirect('edit_profile')
            user.set_password(password)
            update_session_auth_hash(request, user)  # keeps user logged in

        user.save()
        messages.success(request, "Profile updated successfully.")
        return redirect('user_management_dashboard')

    return render(request, 'data_management/edit_profile.html', {
        'user_obj': user
    })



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
    logs = LogEntry.objects.select_related('actor', 'content_type').filter(
        Q(actor__is_importer=True) | Q(actor__is_category_manager=True)
    )
    
    # Order by most recent first
    logs = logs.order_by('-timestamp').distinct()
    
    # Get filter parameters
    action_type = request.GET.get('action', '')
    user_type = request.GET.get('user_type', '')
    user_id = request.GET.get('user', '')
    model_name = request.GET.get('model', '')
    
    # Apply filters
    if action_type:
        logs = logs.filter(action=action_type)
    if user_type == 'importer':
        logs = logs.filter(actor__is_importer=True)
    elif user_type == 'manager':
        logs = logs.filter(actor__is_category_manager=True)
    if user_id:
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
            'related_object': get_related_object_info(log)
        }
        enriched_logs.append(log_data)
    
    # Get all importers and managers for filter dropdown
    importers = CustomUser.objects.filter(is_importer=True).order_by('email')
    managers = CustomUser.objects.filter(is_category_manager=True).order_by('email')
    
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


@login_required
@user_passes_test(can_access_projects_section, login_url='/data-management/')
def projects(request):
    # Only real projects (not initiatives) are listed here.
    projects = ProjectInitiatives.objects.filter(is_initiative=False).order_by('title_ENG')
    # Full-access users see all; assigned category managers see only theirs.
    if not (request.user.is_superuser or request.user.is_project_manager):
        projects = projects.filter(managers=request.user)
    return render(request, 'data_management/projects.html', {
        "projects": projects,
    })

@login_required
@user_passes_test(is_project_manager, login_url='/data-management/')
def manage_project(request, pk=None):
    # If pk is provided, we are editing; otherwise, adding.
    project = get_object_or_404(ProjectInitiatives, pk=pk) if pk else None

    if request.method == 'POST':
        form = ProjectInitiativesForm(request.POST, request.FILES, instance=project)
        if form.is_valid():
            form.save()
            messages.success(request,'Project add successfully.')
            return redirect('projects_data_management')
    else:
        form = ProjectInitiativesForm(instance=project)

    return render(request, 'data_management/project_form.html', {
        'form': form,
        'project': project
    })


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
    else:
        form = SubProjectForm()
    projects = SubProject.objects.filter(project__id=id)
    form = SubProjectForm()
    context = {
        "parent_project" : parent_project,
        "projects" : projects,
        "form" : form
    }
    return render(request , 'data_management/sub_projects.html' , context)


@login_required
def manage_sub_project(request, parent_id, pk=None):
    parent_project = get_object_or_404(ProjectInitiatives, id=parent_id)
    if not user_can_fill_project(request.user, parent_project):
        messages.error(request, "You are not assigned to this project.")
        return redirect('projects_data_management')
    sub_project = get_object_or_404(SubProject, pk=pk) if pk else None

    # --- Standard headers + blank rows seeded on creation ---
    default_headers = SUBPROJECT_HEADERS
    default_content = json.loads(default_subproject_content())  # headers + blank rows

    if request.method == 'POST':
        form = SubProjectForm(request.POST, instance=sub_project)
        if form.is_valid():
            instance = form.save(commit=False)
            instance.project = parent_project

            # --- Initialize content with headers + blank rows when creating new ---
            if not sub_project:
                instance.content = default_subproject_content()

            instance.save()
            messages.success(request, 'Sub-project saved successfully.')
            return redirect('sub_projects_data_management', id=parent_id)
    else:
        form = SubProjectForm(instance=sub_project)

    # --- Send content to template for Handsontable ---
    if sub_project and sub_project.content:
        try:
            table_data = json.loads(sub_project.content)
        except Exception:
            table_data = default_content
    else:
        table_data = default_content

    return render(request, 'data_management/sub_project_form.html', {
        'form': form,
        'parent_project': parent_project,
        'sub_project': sub_project,
        'table_headers': default_headers,
        'table_data': json.dumps(table_data),
    })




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
