/* The Data Explorer: tick indicators, pick a frequency, read the values. No library needed.
   The selection and frequency live in the address (?ind=4,6&mode=monthly), so a view can be reloaded or
   shared, and the browser's back button returns to it. */
(function () {
    'use strict';
    var root = document.getElementById('explorer');
    if (!root) return;

    var detailBase = root.dataset.detailBase || '/indicator/';
    var boxes = Array.prototype.slice.call(root.querySelectorAll('.ex-ind-box'));
    var search = document.getElementById('ex-search');
    var countEl = document.getElementById('ex-count');
    var clearBtn = document.getElementById('ex-clear');
    var statusEl = document.getElementById('ex-status');
    var exportBtn = document.getElementById('ex-export');
    var emptyEl = document.getElementById('ex-empty');
    var wrap = document.getElementById('ex-table-wrap');
    var table = document.getElementById('ex-table');
    var foot = document.getElementById('ex-foot');
    var results = root.querySelector('.ex-results');
    var noMatch = document.getElementById('ex-no-match');

    var MODES = { annual: 'all_annual', quarterly: 'quarterly', monthly: 'monthly', weekly: 'weekly', daily: 'daily' };
    var PERIOD_WORD = { annual: ['year', 'years'], quarterly: ['quarter', 'quarters'], monthly: ['month', 'months'], weekly: ['week', 'weeks'], daily: ['day', 'days'] };
    var number = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
    var selected = [];          // indicator ids, in the order they were ticked
    var mode = 'annual';
    var view = null;            // what is on screen, kept for the CSV
    var request = 0;
    var timer = null;

    function esc(text) {
        return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function cookie(name) {
        var m = document.cookie.match('(?:^|;)\\s*' + name + '=([^;]+)');
        return m ? decodeURIComponent(m[1]) : '';
    }
    function info(id) {
        var box = root.querySelector('.ex-ind-box[value="' + id + '"]');
        if (!box) return null;
        var d = box.dataset;
        var unit = mode === 'quarterly' ? (d.unitQuarterly || d.unitAnnual) : mode === 'annual' ? d.unitAnnual : (d.unitMonthly || d.unitAnnual);
        return { id: id, title: d.title, code: d.code, category: d.category, unit: unit || '' };
    }

    // ---------------------------------------------------------------- selection
    function syncBoxes() {
        boxes.forEach(function (b) { b.checked = selected.indexOf(Number(b.value)) !== -1; });
        root.querySelectorAll('.ex-cat').forEach(function (cat) {
            var all = cat.querySelector('.ex-cat-all');
            var inds = cat.querySelectorAll('.ex-ind-box');
            var on = cat.querySelectorAll('.ex-ind-box:checked').length;
            all.checked = on > 0 && on === inds.length;
            all.indeterminate = on > 0 && on < inds.length;
            var count = cat.querySelector('.ex-cat-count');
            count.textContent = on ? on + ' of ' + inds.length : inds.length;
            count.classList.toggle('has-picked', on > 0);
        });
        var n = selected.length;
        countEl.textContent = n ? n + ' indicator' + (n === 1 ? '' : 's') + ' selected' : 'No indicators selected';
        clearBtn.hidden = !n;
    }
    function setSelected(id, on) {
        var at = selected.indexOf(id);
        if (on && at === -1) selected.push(id);
        if (!on && at !== -1) selected.splice(at, 1);
    }
    function changed() {
        syncBoxes();
        var params = new URLSearchParams(location.search);
        if (selected.length) params.set('ind', selected.join(',')); else params.delete('ind');
        if (mode !== 'annual') params.set('mode', mode); else params.delete('mode');
        var q = params.toString();
        history.replaceState(null, '', location.pathname + (q ? '?' + q : ''));
        clearTimeout(timer);
        timer = setTimeout(load, 200);       // several quick ticks make one request
    }

    root.addEventListener('change', function (event) {
        var t = event.target;
        if (t.classList.contains('ex-ind-box')) {
            setSelected(Number(t.value), t.checked);
            changed();
        } else if (t.classList.contains('ex-cat-all')) {
            t.closest('.ex-cat').querySelectorAll('.ex-ind:not([hidden]) .ex-ind-box').forEach(function (b) {
                setSelected(Number(b.value), t.checked);
            });
            changed();
        } else if (t.name === 'ex-mode') {
            mode = t.value;
            changed();
        }
    });
    clearBtn.addEventListener('click', function () { selected = []; changed(); search.focus(); });
    table.addEventListener('click', function (event) {
        var btn = event.target.closest('.ex-remove');
        if (!btn) return;
        setSelected(Number(btn.dataset.id), false);
        changed();
    });

    // ---------------------------------------------------------------- search
    search.addEventListener('input', function () {
        var q = search.value.trim().toLowerCase();
        var any = false;
        root.querySelectorAll('.ex-topic').forEach(function (topic) {
            var topicHit = false;
            topic.querySelectorAll('.ex-cat').forEach(function (cat) {
                var catHit = false;
                cat.querySelectorAll('.ex-ind').forEach(function (row) {
                    var b = row.querySelector('.ex-ind-box');
                    var hit = !q || (b.dataset.title + ' ' + b.dataset.code).toLowerCase().indexOf(q) !== -1;
                    row.hidden = !hit;
                    catHit = catHit || hit;
                });
                cat.hidden = !catHit;
                if (q && catHit) cat.open = true;          // a search shows its matches without more clicks
                topicHit = topicHit || catHit;
            });
            topic.hidden = !topicHit;
            if (q && topicHit) topic.open = true;
            any = any || topicHit;
        });
        noMatch.hidden = any || !boxes.length;
    });

    // ---------------------------------------------------------------- periods
    // Each frequency: a key that orders its periods (oldest first, so a series reads left to right the way
    // it is charted), and how its column is headed.
    function periodsOf(rows) {
        var seen = {}, list = [];
        rows.forEach(function (r) {
            (r[MODES[mode]] || []).forEach(function (p) {
                var key, sort, label, group = null, sub = '';
                if (mode === 'annual') { key = String(p.year_ec); sort = p.year_ec; label = String(p.year_ec); sub = p.year_gc || ''; }
                else if (mode === 'quarterly') { key = p.year_ec + '-' + p.quarter_number; sort = p.year_ec * 10 + p.quarter_number; label = 'Q' + p.quarter_number; group = p.year_ec; }
                else if (mode === 'monthly') { key = p.year_ec + '-' + p.month_number; sort = p.year_ec * 100 + p.month_number; label = p.month || ('Month ' + p.month_number); group = p.year_ec; }
                else if (mode === 'weekly') { key = p.date; sort = Date.parse(p.date); label = p.week_label || p.date; sub = p.date; }
                else { key = p.date; sort = Date.parse(p.date); label = p.ethio_date || p.date; sub = p.greg_date_formatted || p.date; }
                if (!seen[key]) { seen[key] = true; list.push({ key: key, sort: sort, label: label, sub: sub, group: group }); }
            });
        });
        return list.sort(function (a, b) { return a.sort - b.sort; });
    }
    function keyOf(p) {
        if (mode === 'annual') return String(p.year_ec);
        if (mode === 'quarterly') return p.year_ec + '-' + p.quarter_number;
        if (mode === 'monthly') return p.year_ec + '-' + p.month_number;
        return p.date;
    }

    // ---------------------------------------------------------------- loading
    function show(state, title, text) {
        emptyEl.hidden = state === 'table';
        wrap.hidden = foot.hidden = state !== 'table';
        emptyEl.classList.toggle('is-error', state === 'error');
        if (state !== 'table') {
            emptyEl.querySelector('strong').textContent = title;
            emptyEl.querySelector('span').textContent = text;
            statusEl.textContent = '';
            exportBtn.disabled = true;
            view = null;
        }
    }
    function load() {
        var mine = ++request;
        if (!selected.length) {
            show('empty', 'Nothing to show yet', "Open a category and tick its indicators, or tick the category's box to add everything in it.");
            return;
        }
        results.classList.add('is-loading');
        statusEl.textContent = 'Loading…';
        fetch('/api/indicators-bulk/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') },
            credentials: 'same-origin',
            body: JSON.stringify({ records: selected, record_type: mode })
        }).then(function (r) {
            if (!r.ok) throw new Error(r.status);
            return r.json();
        }).then(function (data) {
            if (mine === request) render(data.results || []);
        }).catch(function () {
            if (mine === request) show('error', 'The values could not be loaded', 'Check your connection, then change the selection or reload the page to try again.');
        }).finally(function () {
            if (mine === request) results.classList.remove('is-loading');
        });
    }

    function render(rows) {
        var byId = {};
        rows.forEach(function (r) { byId[r.id] = r; });
        var inds = selected.map(info).filter(Boolean);
        var word = PERIOD_WORD[mode];
        var valuesOf = {};
        inds.forEach(function (ind) {
            var values = valuesOf[ind.id] = {};
            ((byId[ind.id] || {})[MODES[mode]] || []).forEach(function (p) {
                if (p.value !== null && p.value !== undefined && p.value !== '') values[keyOf(p)] = p.value;
            });
        });
        // Periods nobody has reported yet (the months still to come this year, say) are left off both ends,
        // so the table neither opens nor ends on a run of dashes. Gaps in between stay.
        var periods = periodsOf(rows);
        var filled = function (p) { return inds.some(function (ind) { return p.key in valuesOf[ind.id]; }); };
        while (periods.length && !filled(periods[0])) periods.shift();
        while (periods.length && !filled(periods[periods.length - 1])) periods.pop();

        if (!periods.length) {
            var name = { annual: 'yearly', quarterly: 'quarterly', monthly: 'monthly', weekly: 'weekly', daily: 'daily' }[mode];
            show('empty', 'No ' + name + ' values recorded', inds.length === 1
                ? 'This indicator has no ' + name + ' values. Try another frequency.'
                : 'None of the selected indicators has ' + name + ' values. Try another frequency.');
            return;
        }

        var grouped = periods[0].group !== null;
        var head = '';
        if (grouped) {
            var runs = [];
            periods.forEach(function (p) {
                var last = runs[runs.length - 1];
                if (last && last.year === p.group) last.span++; else runs.push({ year: p.group, span: 1 });
            });
            head += '<tr class="ex-years"><th class="ex-name" rowspan="2" scope="col">Indicator</th>' +
                runs.map(function (r) { return '<th colspan="' + r.span + '" scope="colgroup">' + r.year + ' E.C.</th>'; }).join('') + '</tr>';
            head += '<tr class="ex-sub">' + periods.map(function (p) { return '<th scope="col">' + esc(p.label) + '</th>'; }).join('') + '</tr>';
        } else {
            head += '<tr><th class="ex-name" scope="col">Indicator</th>' + periods.map(function (p) {
                return '<th scope="col">' + esc(p.label) + (p.sub ? '<small>' + esc(p.sub) + '</small>' : '') + '</th>';
            }).join('') + '</tr>';
        }

        var matrix = [];
        var body = inds.map(function (ind) {
            var values = valuesOf[ind.id];
            var line = periods.map(function (p) { return p.key in values ? values[p.key] : null; });
            matrix.push(line);
            var meta = [ind.code, ind.unit].filter(Boolean).map(esc).join(' · ');
            return '<tr><th class="ex-name" scope="row"><div class="ex-row-head"><div>' +
                '<a href="' + esc(detailBase + ind.id + '/') + '">' + esc(ind.title) + '</a>' +
                (meta ? '<span class="ex-meta">' + meta + '</span>' : '') + '</div>' +
                '<button type="button" class="ex-remove" data-id="' + ind.id + '" title="Remove from the table" aria-label="Remove ' + esc(ind.title) + ' from the table">' +
                '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div></th>' +
                line.map(function (v) {
                    return v === null ? '<td class="is-blank">–</td>' : '<td>' + (typeof v === 'number' ? number.format(v) : esc(v)) + '</td>';
                }).join('') + '</tr>';
        }).join('');

        table.innerHTML = '<thead>' + head + '</thead><tbody>' + body + '</tbody>';
        show('table');
        view = { inds: inds, periods: periods, matrix: matrix, grouped: grouped };
        exportBtn.disabled = false;
        statusEl.textContent = inds.length + ' indicator' + (inds.length === 1 ? '' : 's') + ', ' +
            periods.length + ' ' + (periods.length === 1 ? word[0] : word[1]) + ', oldest first';
        // The second header row sits under the first, whatever height the first takes.
        var first = table.querySelector('thead tr.ex-years');
        if (first) table.querySelectorAll('thead tr.ex-sub th').forEach(function (th) { th.style.top = first.offsetHeight + 'px'; });
    }

    // ---------------------------------------------------------------- CSV
    exportBtn.addEventListener('click', function () {
        if (!view) return;
        var cell = function (v) { v = v === null || v === undefined ? '' : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
        var header = ['Indicator', 'Code', 'Category', 'Unit'].concat(view.periods.map(function (p) {
            return view.grouped ? p.group + ' E.C. ' + p.label : p.label + (mode === 'annual' ? ' E.C.' : '') + (mode === 'daily' && p.sub ? ' (' + p.sub + ')' : '');
        }));
        var lines = [header].concat(view.inds.map(function (ind, i) {
            return [ind.title, ind.code, ind.category, ind.unit].concat(view.matrix[i]);
        }));
        var csv = '﻿' + lines.map(function (l) { return l.map(cell).join(','); }).join('\r\n');   // BOM: Excel reads the accents
        var link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
        link.download = 'data-explorer-' + mode + '.csv';
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
    });

    // ---------------------------------------------------------------- start from the address
    var params = new URLSearchParams(location.search);
    var known = {};
    boxes.forEach(function (b) { known[b.value] = true; });
    (params.get('ind') || '').split(',').forEach(function (v) { if (known[v] && selected.indexOf(Number(v)) === -1) selected.push(Number(v)); });
    if (MODES[params.get('mode')]) {
        mode = params.get('mode');
        root.querySelector('input[name="ex-mode"][value="' + mode + '"]').checked = true;
    }
    // Open the topics and categories that hold a ticked indicator.
    selected.forEach(function (id) {
        var b = root.querySelector('.ex-ind-box[value="' + id + '"]');
        if (b) { b.closest('.ex-topic').open = true; b.closest('.ex-cat').open = true; }
    });
    syncBoxes();
    load();
})();
