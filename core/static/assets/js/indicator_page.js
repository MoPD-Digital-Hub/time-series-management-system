/* The indicator detail page: latest values, a line chart and the table of values for one frequency.
   The series arrive in the page itself (see Base/indicator_series.py), oldest first. No chart library. */
(function () {
    'use strict';
    var source = document.getElementById('indicator-series');
    if (!source) return;
    var series = JSON.parse(source.textContent);
    var MODES = ['annual', 'quarterly', 'monthly', 'weekly', 'daily'];
    var NAMES = { annual: 'Latest year', quarterly: 'Latest quarter', monthly: 'Latest month', weekly: 'Latest week', daily: 'Latest day' };
    var number = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
    var compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
    var SVG = 'http://www.w3.org/2000/svg';

    var latestEl = document.getElementById('ind-latest');
    var emptyEl = document.getElementById('ind-empty');
    var bodyEl = document.getElementById('ind-body');
    var chartEl = document.getElementById('ind-chart');
    var rowsEl = document.getElementById('ind-rows');
    var unitEl = document.getElementById('ind-unit');
    var legendTarget = document.getElementById('ind-legend-target');
    var mode = null;

    function esc(text) {
        return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function has(m) { return (series[m] || []).some(function (p) { return p.value !== null; }); }
    function el(name, attrs) {
        var node = document.createElementNS(SVG, name);
        for (var k in attrs) node.setAttribute(k, attrs[k]);
        return node;
    }

    // ---------------------------------------------------------------- latest values
    function latest() {
        var html = '';
        ['annual', 'quarterly', 'monthly'].forEach(function (m) {
            var points = (series[m] || []).filter(function (p) { return p.value !== null; });
            if (!points.length) return;
            var last = points[points.length - 1], before = points[points.length - 2];
            var notes = [];
            if (before && before.value) {
                var change = (last.value - before.value) / Math.abs(before.value) * 100;
                var good = series.direction === 'inc' ? change > 0 : series.direction === 'dec' ? change < 0 : null;
                var tone = change === 0 || good === null ? '' : good ? ' class="is-good"' : ' class="is-bad"';
                notes.push('<b' + tone + '>' + (change > 0 ? '+' : '') + number.format(Math.round(change * 10) / 10) + '%</b> on ' + esc(before.label));
            }
            if (last.target) notes.push(number.format(Math.round(last.value / last.target * 100)) + '% of target');
            html += '<div><dt>' + NAMES[m] + ', ' + esc(last.label) + (m === 'annual' ? ' E.C.' : '') + '</dt>' +
                '<dd>' + number.format(last.value) + (series.units[m] ? ' <small>' + esc(series.units[m]) + '</small>' : '') + '</dd>' +
                (notes.length ? '<span class="ind-note">' + notes.join(' · ') + '</span>' : '') + '</div>';
        });
        latestEl.innerHTML = html;
        latestEl.hidden = !html;
    }

    // ---------------------------------------------------------------- chart
    function ticks(lo, hi) {
        if (lo === hi) { lo -= 1; hi += 1; }
        var span = hi - lo, rough = span / 4, pow = Math.pow(10, Math.floor(Math.log10(rough)));
        var step = [1, 2, 2.5, 5, 10].map(function (f) { return f * pow; }).filter(function (s) { return s >= rough; })[0];
        var start = Math.floor(lo / step) * step, out = [];
        for (var v = start; v < hi + step * 0.999; v += step) out.push(Math.round(v / step) * step);
        return out;
    }
    function draw() {
        // Leading and trailing periods with nothing recorded are left out, like in the Data Explorer.
        var points = (series[mode] || []).slice();
        var blank = function (p) { return p.value === null && p.target === null; };
        while (points.length && blank(points[0])) points.shift();
        while (points.length && points[points.length - 1].value === null) points.pop();
        var withTarget = points.some(function (p) { return p.target !== null; });
        legendTarget.hidden = !withTarget;
        // An indicator with no targets shows no empty Target and Of target columns.
        document.querySelector('.ind-table').classList.toggle('no-target', !withTarget);

        var W = Math.max(chartEl.clientWidth - 24, 280), H = W < 520 ? 220 : 280;
        var m = { l: 52, r: 14, t: 14, b: 30 };
        var all = [];
        points.forEach(function (p) { if (p.value !== null) all.push(p.value); if (p.target !== null) all.push(p.target); });
        var ys = ticks(Math.min.apply(null, all), Math.max.apply(null, all));
        var y0 = ys[0], y1 = ys[ys.length - 1];
        var x = function (i) { return points.length === 1 ? m.l + (W - m.l - m.r) / 2 : m.l + i * (W - m.l - m.r) / (points.length - 1); };
        var y = function (v) { return m.t + (1 - (v - y0) / (y1 - y0)) * (H - m.t - m.b); };
        var path = function (key) {
            var d = '', pen = false;
            points.forEach(function (p, i) {
                if (p[key] === null) { pen = false; return; }
                d += (pen ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[key]).toFixed(1);
                pen = true;
            });
            return d;
        };

        var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Line chart of the values in the table below' });
        ys.forEach(function (v) {
            svg.appendChild(el('line', { class: 'grid', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }));
            var t = el('text', { class: 'axis', x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end' });
            t.textContent = Math.abs(v) >= 10000 ? compact.format(v) : number.format(v);
            svg.appendChild(t);
        });
        var every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor((W - m.l - m.r) / 86))));
        points.forEach(function (p, i) {
            if ((points.length - 1 - i) % every) return;          // count back from the newest, so it is always named
            var t = el('text', { class: 'axis', x: x(i), y: H - 8, 'text-anchor': i === points.length - 1 ? 'end' : i === 0 ? 'start' : 'middle' });
            t.textContent = p.label;
            svg.appendChild(t);
        });
        if (withTarget) svg.appendChild(el('path', { class: 'target', d: path('target') }));
        svg.appendChild(el('path', { class: 'line', d: path('value') }));
        if (points.length <= 36) points.forEach(function (p, i) {
            if (p.value !== null) svg.appendChild(el('circle', { class: 'dot', cx: x(i), cy: y(p.value), r: 3 }));
        });
        var guide = el('line', { class: 'guide', y1: m.t, y2: H - m.b });
        var focus = el('circle', { class: 'focus', r: 5 });
        svg.appendChild(guide);
        svg.appendChild(focus);

        var tip = document.createElement('div');
        tip.className = 'ind-tip';
        chartEl.innerHTML = '';
        chartEl.appendChild(svg);
        chartEl.appendChild(tip);

        function point(event) {
            var box = svg.getBoundingClientRect();
            var px = (event.clientX - box.left) * W / box.width;
            var i = points.length === 1 ? 0 : Math.round((px - m.l) / ((W - m.l - m.r) / (points.length - 1)));
            i = Math.max(0, Math.min(points.length - 1, i));
            var p = points[i];
            guide.setAttribute('x1', x(i)); guide.setAttribute('x2', x(i));
            if (p.value !== null) { focus.setAttribute('cx', x(i)); focus.setAttribute('cy', y(p.value)); focus.style.display = ''; }
            else focus.style.display = 'none';
            tip.innerHTML = '<strong>' + esc(p.label) + (p.sub ? ' <span style="display:inline;font-weight:400">' + esc(p.sub) + '</span>' : '') + '</strong>' +
                '<span>Performance <b>' + (p.value === null ? '–' : number.format(p.value)) + '</b></span>' +
                (withTarget ? '<span>Target <b>' + (p.target === null ? '–' : number.format(p.target)) + '</b></span>' : '');
            var left = x(i) * box.width / W + 12;
            if (left + tip.offsetWidth + 24 > box.width) left = x(i) * box.width / W - tip.offsetWidth - 4;
            tip.style.left = Math.max(12, left + 12) + 'px';
            chartEl.classList.add('is-hover');
        }
        svg.addEventListener('pointermove', point);
        svg.addEventListener('pointerdown', point);
        svg.addEventListener('pointerleave', function () { chartEl.classList.remove('is-hover'); });
    }

    // ---------------------------------------------------------------- table
    function rows() {
        var points = (series[mode] || []).filter(function (p) { return p.value !== null || p.target !== null; }).reverse();
        rowsEl.innerHTML = points.map(function (p) {
            var share = p.value !== null && p.target ? Math.round(p.value / p.target * 100) + '%' : null;
            var cell = function (v) { return v === null ? '<td class="num is-blank">–</td>' : '<td class="num">' + (typeof v === 'number' ? number.format(v) : v) + '</td>'; };
            return '<tr><th scope="row">' + esc(p.label) + (p.sub ? '<small>' + esc(p.sub) + '</small>' : '') + '</th>' +
                cell(p.value) + cell(p.target) + cell(share) + '</tr>';
        }).join('');
    }

    function show(next) {
        mode = next;
        unitEl.textContent = series.units[mode] ? 'Unit: ' + series.units[mode] : '';
        draw();
        rows();
    }

    // ---------------------------------------------------------------- start
    latest();
    var available = MODES.filter(has);
    MODES.forEach(function (m) {
        var input = document.querySelector('input[name="ind-mode"][value="' + m + '"]');
        input.disabled = available.indexOf(m) === -1;
        if (input.disabled) input.parentNode.title = 'No values at this frequency';
        input.addEventListener('change', function () { if (input.checked) show(m); });
    });
    if (!available.length) { emptyEl.hidden = false; return; }
    bodyEl.hidden = false;
    document.querySelector('input[name="ind-mode"][value="' + available[0] + '"]').checked = true;
    show(available[0]);
    var resize;
    window.addEventListener('resize', function () { clearTimeout(resize); resize = setTimeout(draw, 150); });
})();
