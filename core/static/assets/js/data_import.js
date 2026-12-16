/* Importing a Data Entry workbook. The dialog first explains the template and offers it for download.
   A chosen file is sent twice: once to preview it (the sheet is shown back cell by cell, marked new, changed,
   same or skipped, and nothing is saved), then again on "Import", which saves it. */
(function () {
    'use strict';
    var dialog = document.getElementById('de-import');
    var opener = document.getElementById('de-import-open');
    if (!dialog || !opener || !dialog.showModal) return;
    var input = document.getElementById('de-file');
    var drop = document.getElementById('de-drop');
    var nameEl = document.getElementById('de-file-name');
    var result = document.getElementById('de-import-result');
    var status = document.getElementById('de-import-status');
    var go = document.getElementById('de-import-go');
    var number = new Intl.NumberFormat('en', { maximumFractionDigits: 4 });
    var file = null, step = 'check', busy = false, saved = false;

    function esc(text) {
        return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
    var guide = document.getElementById('de-import-guide');
    var back = document.getElementById('de-import-back');
    function reset() {
        file = null; step = 'check'; saved = false;
        input.value = '';
        nameEl.textContent = 'Choose the filled Excel file';
        drop.classList.remove('has-file');
        drop.hidden = false; guide.hidden = false; back.hidden = true;
        dialog.classList.remove('is-preview');
        result.hidden = true; result.innerHTML = '';
        status.textContent = '';
        go.textContent = 'Preview'; go.disabled = true; go.hidden = false;
        dialog.querySelector('.mf-foot [data-close]').textContent = 'Cancel';
    }
    function pick(chosen) {
        if (!chosen) return;
        if (!/\.xlsx$/i.test(chosen.name)) { status.textContent = 'Choose an Excel workbook (.xlsx).'; return; }
        file = chosen; step = 'check';
        nameEl.textContent = chosen.name;
        drop.classList.add('has-file');
        result.hidden = true; result.innerHTML = '';
        status.textContent = '';
        go.textContent = 'Preview'; go.disabled = false;
        go.click();                                   // a chosen file goes straight to its preview
    }
    // An uploaded sheet, cell by cell: what is new, what changes, what stays, what cannot be read.
    function grid(preview, several) {
        var html = several ? '<h3 class="de-sheet-name">Sheet “' + esc(preview.name) + '”' + (preview.covers ? ' <span>' + esc(preview.covers) + '</span>' : '') + '</h3>' : '';
        if (!preview.rows.length || !preview.columns.length) return html + '<p class="de-line">Nothing filled in on this sheet.</p>';
        html += '<div class="de-preview" tabindex="0" role="region" aria-label="Preview of ' + esc(preview.name) + '"><table><thead><tr><th class="pv-row">Row</th><th class="pv-name">Indicator</th>' +
            preview.columns.map(function (c) { return '<th class="num">' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>';
        preview.rows.forEach(function (row) {
            html += '<tr' + (row.problem ? ' class="is-refused" title="' + esc(row.problem) + '"' : '') + '><td class="pv-row">' + row.row + '</td><td class="pv-name">' +
                esc(row.indicator) + (row.code ? '<small>' + esc(row.code) + '</small>' : '') + (row.problem ? '<small class="pv-problem">' + esc(row.problem) + '</small>' : '') + '</td>';
            row.cells.forEach(function (cell) {
                if (!cell) { html += '<td class="num"></td>'; return; }
                var state = cell[0], value = cell[1], old = cell[2], message = cell[3];
                var shown = typeof value === 'number' ? number.format(value) : esc(value);
                if (state === 'changed') html += '<td class="num pv-changed" title="Now ' + number.format(old) + '"><s>' + number.format(old) + '</s> ' + shown + '</td>';
                else html += '<td class="num pv-' + state + '"' + (message ? ' title="' + esc(message) + '"' : '') + '>' + shown + '</td>';
            });
            html += '</tr>';
        });
        html += '</tbody></table></div>';
        if (preview.more) html += '<p class="de-line">The preview shows the first ' + preview.rows.length + ' rows of this sheet. ' + plural(preview.more, 'more row is', 'more rows are') + ' in the file and counted above.</p>';
        return html;
    }
    function show(data) {
        var total = data.new + data.changed, html = '';
        html += '<dl class="de-found">' +
            '<div class="k-new"><dt>New values</dt><dd>' + data.new + '</dd></div>' +
            '<div class="k-changed"><dt>Changed values</dt><dd>' + data.changed + '</dd></div>' +
            '<div><dt>Same as now</dt><dd>' + data.unchanged + '</dd></div>' +
            '<div class="k-error"><dt>Skipped</dt><dd>' + data.error_count + '</dd></div></dl>';
        var sheets = data.sheets || [];
        // Say what the file was recognised as, so there is no doubt which template was read.
        var found = sheets.filter(function (s) { return s.covers; }).map(function (s) { return s.covers; });
        html += '<p class="de-line"><strong>' + esc(file.name) + '</strong>' +
            (found.length ? ' was read as: <strong>' + esc(found.join(' · ')) + '</strong>. ' : ': ') + (total
            ? plural(data.indicators, 'indicator', 'indicators') + ' with values. ' +
              (data.verified ? 'New values will be saved as verified.' : 'New and changed values will wait for review by a category manager.')
            : (sheets.length ? 'Nothing in it differs from what is already recorded.' : '')) + '</p>';
        if (sheets.length) html += '<div class="de-legend"><span class="k-new">New</span><span class="k-changed">Changed</span><span class="k-same">Same as now</span><span class="k-error">Skipped</span></div>';
        sheets.forEach(function (sheet) { html += grid(sheet, sheets.length > 1); });
        if (data.error_count) {
            html += '<h3>' + plural(data.error_count, 'cell or row', 'cells or rows') + ' will be skipped</h3><ul class="de-problems">' +
                data.errors.map(function (e) { return '<li><b>' + esc(e.cell) + '</b><span>' + esc(e.message) + '</span></li>'; }).join('') +
                (data.error_count > data.errors.length ? '<li><b></b><span>and ' + (data.error_count - data.errors.length) + ' more.</span></li>' : '') + '</ul>';
        }
        if (data.notes.length) html += '<h3>Notes</h3><ul class="de-problems">' + data.notes.map(function (n) { return '<li><span>' + esc(n) + '</span></li>'; }).join('') + '</ul>';
        result.innerHTML = html;
        result.hidden = false;
        guide.hidden = true; drop.hidden = true; back.hidden = false;
        dialog.classList.add('is-preview');
        return total;
    }
    function send(action) {
        var body = new FormData();
        body.append('file', file);
        body.append('action', action);
        busy = true; go.disabled = true;
        status.textContent = action === 'save' ? 'Importing…' : 'Reading the file…';
        back.disabled = true;
        return fetch(dialog.dataset.url, { method: 'POST', headers: { 'X-CSRFToken': dialog.dataset.csrf }, credentials: 'same-origin', body: body })
            .then(function (r) { return r.json().then(function (data) { if (!r.ok || !data.ok) throw new Error(data.message || 'The file could not be read.'); return data; }); })
            .finally(function () { busy = false; back.disabled = false; });
    }

    opener.addEventListener('click', function () { reset(); dialog.showModal(); });
    back.addEventListener('click', function () { if (!busy) reset(); });
    input.addEventListener('change', function () { pick(input.files[0]); });
    ['dragenter', 'dragover'].forEach(function (type) {
        drop.addEventListener(type, function (event) { event.preventDefault(); drop.classList.add('is-over'); });
    });
    ['dragleave', 'drop'].forEach(function (type) {
        drop.addEventListener(type, function (event) { event.preventDefault(); drop.classList.remove('is-over'); });
    });
    drop.addEventListener('drop', function (event) { pick(event.dataTransfer.files[0]); });

    go.addEventListener('click', function () {
        if (busy || !file) return;
        if (step === 'check') {
            send('check').then(function (data) {
                var total = show(data);
                status.textContent = '';
                if (total) { step = 'save'; go.textContent = 'Import ' + plural(total, 'value', 'values'); go.disabled = false; }
                else { go.textContent = 'Nothing to import'; go.disabled = true; }
            }).catch(function (error) { status.textContent = error.message; go.disabled = false; });
        } else {
            send('save').then(function (data) {
                saved = true;
                drop.hidden = true; back.hidden = true;
                dialog.classList.remove('is-preview');
                result.innerHTML = '<div class="de-done"><strong>' + plural(data.saved, 'value', 'values') + ' imported</strong><span>' +
                    (data.verified ? 'They are saved as verified.' : 'They are saved and waiting for review.') +
                    (data.error_count ? ' ' + plural(data.error_count, 'cell or row was', 'cells or rows were') + ' skipped.' : '') + '</span></div>';
                status.textContent = '';
                go.hidden = true;
                dialog.querySelector('.mf-foot [data-close]').textContent = 'Done';
            }).catch(function (error) { status.textContent = error.message; go.disabled = false; });
        }
    });
    function close() {
        if (busy) return;
        dialog.close();
        if (saved) window.location.reload();          // show the imported values in the sheet
    }
    dialog.addEventListener('click', function (event) {
        if (event.target.closest('[data-close]') || event.target === dialog) close();
    });
    dialog.addEventListener('cancel', function (event) { event.preventDefault(); close(); });
})();

/* The Download menu in the page head closes when something else is clicked, or after a choice. */
(function () {
    'use strict';
    var menu = document.querySelector('.de-menu');
    if (!menu) return;
    document.addEventListener('click', function (event) {
        if (!menu.contains(event.target) || event.target.closest('.de-menu-list a')) menu.open = false;
    });
    document.addEventListener('keydown', function (event) { if (event.key === 'Escape') menu.open = false; });
})();
