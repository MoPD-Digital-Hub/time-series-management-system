/* Charts for Admas AI replies, drawn as inline SVG with no library.
   admasChart(element, {type: "bar"|"line", labels: [...], data: [...], label: "..."}).
   Any other type is drawn as bars. Colours come from the page's --ts-* tokens, so light and dark both work.
   Styles: .ai-chart in static/assets/css/auth.css is not needed; everything is set here. */
(function () {
    'use strict';
    var NS = 'http://www.w3.org/2000/svg';
    var fmt = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
    var compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });

    function el(name, attrs, text) {
        var node = document.createElementNS(NS, name);
        for (var key in attrs) node.setAttribute(key, attrs[key]);
        if (text !== undefined) node.textContent = text;
        return node;
    }

    // Round the top of the scale up to 1, 2, 2.5 or 5 times a power of ten.
    function niceMax(value) {
        if (value <= 0) return 1;
        var power = Math.pow(10, Math.floor(Math.log10(value)));
        var steps = [1, 2, 2.5, 5, 10];
        for (var i = 0; i < steps.length; i++) if (value <= steps[i] * power) return steps[i] * power;
        return 10 * power;
    }

    window.admasChart = function (host, cfg) {
        var labels = Array.isArray(cfg.labels) ? cfg.labels.map(String) : [];
        var values = (Array.isArray(cfg.data) ? cfg.data : []).map(function (v) {
            var n = typeof v === 'number' ? v : parseFloat(String(v).replace(/,/g, ''));
            return isFinite(n) ? n : null;
        });
        var count = Math.max(labels.length, values.length);
        host.textContent = '';
        host.className = 'ai-chart';
        host.style.cssText = 'margin:14px 0;width:520px;max-width:100%;';   // a width of its own: the reply bubble shrinks to its text
        if (!count || !values.some(function (v) { return v !== null; })) {
            host.textContent = 'This chart has no numbers to draw.';
            host.style.cssText += 'font-size:0.8125rem;color:var(--ts-muted);';
            return;
        }
        if (cfg.label) {
            var title = document.createElement('div');
            title.textContent = cfg.label;
            title.style.cssText = 'margin-bottom:6px;font-size:0.8125rem;font-weight:600;color:var(--ts-ink);';
            host.appendChild(title);
        }

        var W = 640, H = 280, left = 52, right = 12, top = 10, bottom = 46;
        var plotW = W - left - right, plotH = H - top - bottom;
        var present = values.filter(function (v) { return v !== null; });
        var low = Math.min(0, Math.min.apply(null, present));
        var high = niceMax(Math.max(0, Math.max.apply(null, present)));
        if (low < 0) low = -niceMax(-low);
        var y = function (v) { return top + plotH - (v - low) / (high - low) * plotH; };
        var band = plotW / count;
        var x = function (i) { return left + band * (i + 0.5); };

        var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', width: '100%', style: 'display:block;height:auto;max-height:320px;font-family:inherit;' });
        svg.setAttribute('aria-label', (cfg.label ? cfg.label + ': ' : '') + labels.map(function (l, i) {
            return l + ' ' + (values[i] === null || values[i] === undefined ? 'no value' : fmt.format(values[i]));
        }).join(', '));

        for (var t = 0; t <= 4; t++) {
            var tick = low + (high - low) * t / 4, ty = y(tick);
            svg.appendChild(el('line', { x1: left, x2: W - right, y1: ty, y2: ty, stroke: 'var(--ts-line)', 'stroke-width': tick === 0 ? 1.5 : 1 }));
            svg.appendChild(el('text', { x: left - 8, y: ty + 4, 'text-anchor': 'end', 'font-size': 11, fill: 'var(--ts-muted)' }, compact.format(tick)));
        }

        // Label every bar when they fit; otherwise every second, third… so they never collide.
        var every = Math.ceil(count / Math.max(1, Math.floor(plotW / 64)));
        labels.forEach(function (label, i) {
            if (i % every) return;
            var shown = label.length > 14 ? label.slice(0, 13) + '…' : label;
            svg.appendChild(el('text', { x: x(i), y: H - bottom + 18, 'text-anchor': 'middle', 'font-size': 11, fill: 'var(--ts-muted)' }, shown));
        });

        var tip = function (node, i) {
            node.appendChild(el('title', {}, (labels[i] || '') + ': ' + fmt.format(values[i])));
            return node;
        };
        if (cfg.type === 'line') {
            var d = '', pen = false;
            values.forEach(function (v, i) {
                if (v === null || v === undefined) { pen = false; return; }
                d += (pen ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1);
                pen = true;
            });
            svg.appendChild(el('path', { d: d, fill: 'none', stroke: 'var(--ts-accent)', 'stroke-width': 2.5, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
            values.forEach(function (v, i) {
                if (v === null || v === undefined) return;
                svg.appendChild(tip(el('circle', { cx: x(i), cy: y(v), r: 4, fill: 'var(--ts-surface)', stroke: 'var(--ts-accent)', 'stroke-width': 2 }), i));
            });
        } else {
            var width = Math.min(56, band * 0.66);
            values.forEach(function (v, i) {
                if (v === null || v === undefined) return;
                var y0 = y(0), y1 = y(v);
                svg.appendChild(tip(el('rect', { x: x(i) - width / 2, y: Math.min(y0, y1), width: width, height: Math.max(1, Math.abs(y1 - y0)), rx: 3, fill: 'var(--ts-accent)' }), i));
                if (count <= 12) {
                    svg.appendChild(el('text', { x: x(i), y: (v >= 0 ? y1 - 5 : y1 + 13), 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 600, fill: 'var(--ts-ink)' }, compact.format(v)));
                }
            });
        }
        host.appendChild(svg);
    };
})();
