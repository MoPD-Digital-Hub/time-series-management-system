/* A searchable dropdown. Any <select data-combo> becomes a box you can type in: the list narrows as you
   type, the arrow keys and Enter choose, Escape closes. The select itself stays in the form and keeps its
   own change handler, so choosing here does exactly what choosing in the select did. Without JavaScript
   the plain select remains. */
(function () {
    'use strict';
    var CHEVRON = '<svg class="cb-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
    var CLEAR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>';
    var count = 0;

    function build(select) {
        var id = 'cb-' + (++count);
        var options = Array.prototype.slice.call(select.options).map(function (o) { return { value: o.value, label: o.textContent.trim() }; });
        var blank = options.filter(function (o) { return o.value === ''; })[0];
        var label = (document.querySelector('label[for="' + select.id + '"]') || {}).textContent || select.name;

        var box = document.createElement('div');
        box.className = 'cb';
        box.innerHTML =
            '<input type="text" class="cb-input" role="combobox" autocomplete="off" spellcheck="false" aria-autocomplete="list" aria-expanded="false" aria-controls="' + id + '">' +
            '<button type="button" class="cb-clear" tabindex="-1" hidden aria-label="Clear">' + CLEAR + '</button>' + CHEVRON +
            '<ul class="cb-list" id="' + id + '" role="listbox" hidden></ul>';
        var input = box.querySelector('.cb-input'), list = box.querySelector('.cb-list'), clear = box.querySelector('.cb-clear');
        input.setAttribute('aria-label', label.trim());
        input.placeholder = blank ? blank.label : 'Choose';
        select.parentNode.insertBefore(box, select);
        select.hidden = true;
        select.classList.add('cb-native');

        var shown = [], active = -1, open = false;
        function current() { return options.filter(function (o) { return o.value === select.value; })[0]; }
        function rest() {                       // show what is chosen
            var now = current();
            input.value = now && now.value !== '' ? now.label : '';
            clear.hidden = !(now && now.value !== '');
            box.classList.toggle('has-value', !clear.hidden);
        }
        function paint() {
            var q = open && input.value !== (current() && current().value !== '' ? current().label : '') ? input.value.trim().toLowerCase() : '';
            shown = options.filter(function (o) { return !q || o.label.toLowerCase().indexOf(q) !== -1; });
            // Names that start with what was typed come first.
            if (q) shown.sort(function (a, b) { return (a.label.toLowerCase().indexOf(q) === 0 ? 0 : 1) - (b.label.toLowerCase().indexOf(q) === 0 ? 0 : 1); });
            if (active >= shown.length) active = shown.length - 1;
            list.innerHTML = shown.length ? shown.map(function (o, i) {
                var text = o.label.replace(/[&<>]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]; });
                if (q) {
                    var at = o.label.toLowerCase().indexOf(q);
                    if (at !== -1) text = text.slice(0, at) + '<mark>' + text.slice(at, at + q.length) + '</mark>' + text.slice(at + q.length);
                }
                return '<li role="option" id="' + id + '-' + i + '" data-index="' + i + '"' +
                    (o.value === select.value ? ' aria-selected="true"' : ' aria-selected="false"') +
                    (i === active ? ' class="is-active"' : '') + '>' + text + '</li>';
            }).join('') : '<li class="cb-none" role="presentation">Nothing matches “' + input.value.replace(/[&<>]/g, '') + '”</li>';
            input.setAttribute('aria-activedescendant', active >= 0 ? id + '-' + active : '');
            var on = list.querySelector('.is-active');
            if (on) on.scrollIntoView({ block: 'nearest' });
        }
        function show() {
            if (open) return;
            open = true;
            active = -1;
            list.hidden = false;
            box.classList.add('is-open');
            input.setAttribute('aria-expanded', 'true');
            paint();
        }
        function hide() {
            if (!open) return;
            open = false;
            list.hidden = true;
            box.classList.remove('is-open');
            input.setAttribute('aria-expanded', 'false');
            rest();
        }
        function choose(option) {
            var changed = select.value !== option.value;
            select.value = option.value;
            hide();
            if (changed) select.dispatchEvent(new Event('change', { bubbles: true }));
        }

        input.addEventListener('focus', function () { input.select(); show(); });
        input.addEventListener('click', show);
        input.addEventListener('input', function () { open = false; show(); active = shown.length && input.value.trim() ? 0 : -1; paint(); });
        input.addEventListener('keydown', function (event) {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                show();
                active = Math.max(0, Math.min(shown.length - 1, active + (event.key === 'ArrowDown' ? 1 : -1)));
                paint();
            } else if (event.key === 'Enter') {
                if (open && shown[active]) { event.preventDefault(); choose(shown[active]); }
                else if (open) event.preventDefault();          // never submits the filter form half-typed
            } else if (event.key === 'Escape') {
                if (open) { event.preventDefault(); event.stopPropagation(); hide(); }
            }
        });
        input.addEventListener('blur', function () { setTimeout(hide, 120); });       // after a click on the list lands
        list.addEventListener('mousedown', function (event) { event.preventDefault(); });   // keep the focus in the box
        list.addEventListener('click', function (event) {
            var item = event.target.closest('li[data-index]');
            if (item) choose(shown[Number(item.dataset.index)]);
        });
        list.addEventListener('mousemove', function (event) {
            var item = event.target.closest('li[data-index]');
            if (item && Number(item.dataset.index) !== active) { active = Number(item.dataset.index); paint(); }
        });
        clear.addEventListener('click', function () { if (blank) choose(blank); });
        rest();
    }

    document.querySelectorAll('select[data-combo]').forEach(build);
})();
