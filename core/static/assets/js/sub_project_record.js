/* A sub-project's record: one row of named fields, drawn from the record's own column names and saved
   together with the Save button (or Ctrl/Cmd+S). Name, Pictures and Description belong to the
   sub-project itself and are shown above, not typed here; they are still written into the row.
   Page: templates/data_management/sub_project_detail.html. */
(function () {
    'use strict';
    var root = document.getElementById('pf-record');
    var holder = document.getElementById('pf-fields');
    if (!root || !holder) return;

    function read(id, fallback) {
        try { return JSON.parse(document.getElementById(id).textContent); } catch (e) { return fallback; }
    }
    var DEFAULT_HEADERS = ['Name', 'Pictures', 'Description', 'Location', 'Amount of investment', 'Potential',
        'Start date', 'End date', 'Number of beneficiaries', 'UDPP-Plan', 'UDPP-Performance', 'UDPP-Percentage',
        'UDFP-Plan', 'UDFP-Performance', 'UDFP-Percentage', 'List of major challengs'];
    var raw = read('pf-data', []);
    if (!Array.isArray(raw)) raw = [];
    var headers = (raw.length && Array.isArray(raw[0])) ? raw[0] : DEFAULT_HEADERS;
    var row = (raw.length > 1 && Array.isArray(raw[1])) ? raw[1] : [];
    var rest = raw.slice(2);                      // further rows (from an import) are kept as they are
    var own = { 'Name': read('pf-name', ''), 'Description': read('pf-description', ''), 'Pictures': read('pf-picture', '') };

    // Where each known column goes; anything else lands in "Other details".
    var GROUPS = [
        { title: 'Place and scale', fields: ['Location', 'Amount of investment', 'Number of beneficiaries', 'Potential'] },
        { title: 'Schedule', fields: ['Start date', 'End date'] },
        { title: 'UDPP', note: 'Plan, performance and the percentage achieved', fields: ['UDPP-Plan', 'UDPP-Performance', 'UDPP-Percentage'] },
        { title: 'UDFP', note: 'Plan, performance and the percentage achieved', fields: ['UDFP-Plan', 'UDFP-Performance', 'UDFP-Percentage'] },
        { title: 'Challenges', fields: ['List of major challengs'] }
    ];
    var LABELS = { 'List of major challengs': 'Major challenges', 'UDPP-Plan': 'Plan', 'UDPP-Performance': 'Performance', 'UDPP-Percentage': 'Percentage',
        'UDFP-Plan': 'Plan', 'UDFP-Performance': 'Performance', 'UDFP-Percentage': 'Percentage' };
    var LONG = { 'List of major challengs': 1, 'Potential': 1 };
    var HINTS = { 'Start date': 'For example Meskerem 2017', 'End date': 'For example Sene 2019', 'UDPP-Percentage': '%', 'UDFP-Percentage': '%' };
    var NUMBER = /-(Plan|Performance|Percentage)$|^Number of|^Amount of/;

    function field(header, index) {
        var wrap = document.createElement('div');
        var long = !!LONG[header];
        wrap.className = 'pf-field' + (long ? ' is-wide' : '') + (NUMBER.test(header) ? ' is-number' : '');
        var label = document.createElement('label');
        label.htmlFor = 'pf-f' + index;
        label.textContent = LABELS[header] || header;
        var input = document.createElement(long ? 'textarea' : 'input');
        if (!long) { input.type = 'text'; if (NUMBER.test(header)) input.inputMode = 'decimal'; }
        input.id = 'pf-f' + index;
        input.dataset.idx = index;
        input.autocomplete = 'off';
        if (HINTS[header]) input.placeholder = HINTS[header];
        input.value = row[index] == null ? '' : row[index];
        wrap.appendChild(label);
        wrap.appendChild(input);
        return wrap;
    }
    function group(title, note, items) {
        var box = document.createElement('section');
        box.className = 'pf-group';
        var head = document.createElement('header');
        var h = document.createElement('h2');
        h.textContent = title;
        head.appendChild(h);
        if (note) { var small = document.createElement('small'); small.textContent = note; head.appendChild(small); }
        var grid = document.createElement('div');
        grid.className = 'pf-grid';
        items.forEach(function (item) { grid.appendChild(field(item[0], item[1])); });
        box.appendChild(head);
        box.appendChild(grid);
        return box;
    }

    var placed = {};
    holder.textContent = '';
    GROUPS.forEach(function (g) {
        var items = [];
        g.fields.forEach(function (name) {
            var i = headers.indexOf(name);
            if (i > -1) { items.push([name, i]); placed[i] = true; }
        });
        if (items.length) holder.appendChild(group(g.title, g.note, items));
    });
    var others = [];
    headers.forEach(function (name, i) { if (!placed[i] && !(name in own)) others.push([name, i]); });
    if (others.length) holder.appendChild(group('Other details', '', others));

    // ---- Save ----
    var saveBtn = document.getElementById('pf-save');
    var state = document.getElementById('pf-state');
    var dirty = false, saving = false;
    function show(text, kind) { state.textContent = text; state.className = 'pf-state' + (kind ? ' is-' + kind : ''); }
    function mark() {
        if (dirty) return;
        dirty = true;
        saveBtn.disabled = false;
        show('Unsaved changes', 'dirty');
    }
    holder.addEventListener('input', mark);
    holder.addEventListener('submit', function (event) { event.preventDefault(); });
    window.addEventListener('beforeunload', function (event) { if (dirty) { event.preventDefault(); event.returnValue = ''; } });

    function collect() {
        return headers.map(function (name, i) {
            if (name in own) return own[name];
            var input = holder.querySelector('[data-idx="' + i + '"]');
            return input ? input.value : (row[i] == null ? '' : row[i]);
        });
    }
    function save() {
        if (saving || !dirty) return;
        saving = true;
        saveBtn.disabled = true;
        saveBtn.textContent = 'Saving…';
        var current = collect();
        fetch(root.dataset.saveUrl, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf },
            body: JSON.stringify({ data: [headers, current].concat(rest) })
        }).then(function (r) {
            if (!r.ok) throw new Error(r.status);
            row = current;
            dirty = false;
            show('Saved', 'ok');
        }).catch(function (error) {
            saveBtn.disabled = false;
            show(error.message === '403' ? 'Not saved. You are not assigned to this project.' : 'Not saved. Check your connection and press Save again.', 'bad');
        }).then(function () {
            saving = false;
            saveBtn.textContent = 'Save';
        });
    }
    saveBtn.addEventListener('click', save);
    document.addEventListener('keydown', function (event) {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && !document.querySelector('dialog[open]')) { event.preventDefault(); save(); }
    });
})();
