/* The Data Entry page. Nothing is saved until "Save changes" is pressed.
   - A box that has been edited is marked, and a bar at the bottom counts what is waiting, with Save and
     Discard. Ctrl+S (or Cmd+S) saves too. Leaving the page with unsaved figures asks first.
   - Enter and the up and down arrows move along a column, like a spreadsheet.
   - Pasting several lines into a box fills that column downwards (and columns to the right, for tabs).
   - One period at a time, the change on the period before is shown beside each box as it is typed, and a
     value far from that period, or a percentage over 100, is flagged for a second look. It can still be
     saved: the person entering it knows better than the page. */
(function () {
    'use strict';
    var root = document.getElementById('data-entry');
    if (!root) return;
    var table = root.querySelector('.de-table');
    if (!table) return;
    var periodView = table.classList.contains('is-period');
    var bar = document.getElementById('de-savebar');
    var barText = document.getElementById('de-savebar-text');
    var saveBtn = document.getElementById('de-save');
    var discardBtn = document.getElementById('de-discard');
    var topStatus = document.getElementById('de-saved');
    var number = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
    var saving = false;

    function inputs() { return Array.prototype.slice.call(table.querySelectorAll('.de-input:not(:disabled)')); }
    function dirty() { return inputs().filter(function (i) { return i.value.trim() !== i.dataset.saved; }); }
    function parse(text) {
        var raw = String(text).replace(/\s/g, '');
        if (raw === '') return { empty: true };
        // A comma only as a thousands separator (1,234.5). "9,3" could be 9.3 or 93, so it is not accepted.
        if (raw.indexOf(',') !== -1) {
            if (!/^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(raw)) return { bad: true, comma: true };
            raw = raw.replace(/,/g, '');
        }
        if (!/^-?(\d+\.?\d*|\.\d+)$/.test(raw)) return { bad: true };
        return { value: parseFloat(raw), text: raw };
    }
    function rowState(row, state, text, check) {
        if (!periodView) return;
        row.dataset.state = state;
        var cell = row.querySelector('.de-state');
        cell.innerHTML = '<span class="de-status"></span>' + (check ? '<span class="de-check"></span>' : '');
        cell.querySelector('.de-status').textContent = text;
        if (check) cell.querySelector('.de-check').textContent = check;
    }
    // A reason to look twice at a value, or nothing. A large jump also shows in the Change column.
    function doubt(input, value) {
        if (!periodView) return '';
        if (/percent|%/i.test(input.dataset.unit || '') && (value > 100 || value < 0)) return 'Check: a percentage outside 0 to 100.';
        var before = parseFloat(input.dataset.previous);
        if (isFinite(before) && before !== 0 && Math.abs((value - before) / before) >= 0.5) return 'Check: far from the period before.';
        return '';
    }
    // How far the value sits from the period before it, shown beside the box as it is typed.
    function change(input) {
        var cell = input.closest('tr').querySelector('.de-change');
        if (!cell) return;
        var value = parse(input.value).value, before = parseFloat(input.dataset.previous);
        if (value === undefined || !isFinite(before) || before === 0) {
            cell.className = 'num de-change hide-narrow';
            cell.innerHTML = '<span class="de-blank">–</span>';
            return;
        }
        var percent = (value - before) / Math.abs(before) * 100;
        var shown = Math.abs(percent) >= 100 ? Math.round(percent) : Math.round(percent * 10) / 10;
        cell.className = 'num de-change hide-narrow' + (Math.abs(percent) >= 50 ? ' is-big' : '');
        cell.textContent = (shown > 0 ? '+' : shown < 0 ? '−' : '') + number.format(Math.abs(shown)) + '%';
    }
    // The saved picture: how many are entered, overall and in each category.
    function progress() {
        if (!periodView) return;
        var box = document.getElementById('de-progress');
        if (box) {
            var total = Number(box.dataset.total), entered = Number(box.dataset.entered);
            table.querySelectorAll('tbody tr[data-indicator]').forEach(function (row) {
                var now = row.dataset.stored === 'missing' ? 'missing' : 'entered';
                if (row.dataset.initial !== now) entered += now === 'entered' ? 1 : -1;
            });
            document.getElementById('de-entered').textContent = entered;
            var fill = document.getElementById('de-progress-bar');
            fill.style.width = (total ? Math.round(entered * 100 / total) : 0) + '%';
            fill.parentNode.classList.toggle('is-done', entered >= total);
        }
        table.querySelectorAll('tbody').forEach(function (group) {
            var count = group.querySelector('.de-group-count');
            if (!count) return;
            var rows = group.querySelectorAll('tr[data-indicator]');
            var done = group.querySelectorAll('tr[data-indicator]:not([data-stored="missing"])').length;
            count.textContent = done + ' of ' + rows.length + ' entered';
            count.classList.toggle('is-done', done === rows.length);
        });
    }
    // What the row looked like when last saved.
    function restState(row) {
        if (row.dataset.stored === 'verified') rowState(row, 'verified', 'Verified');
        else if (row.dataset.stored === 'waiting') rowState(row, 'waiting', 'Awaiting review');
        else rowState(row, 'missing', 'Not entered');
    }

    // ---- an edit: mark it, never send it ----
    function touched(input) {
        var row = input.closest('tr');
        var isDirty = input.value.trim() !== input.dataset.saved;
        input.classList.remove('is-saved', 'is-error');
        input.removeAttribute('title');
        input.classList.toggle('is-dirty', isDirty);
        if (periodView) change(input);
        if (!isDirty) { restState(row); summary(); return; }
        var parsed = parse(input.value);
        if (parsed.bad) {
            input.classList.add('is-error');
            rowState(row, 'error', parsed.comma ? 'Unclear number. Use a dot for decimals, like 9.3' : 'Not a number. Use digits only, like 1250.5');
        } else {
            rowState(row, 'unsaved', parsed.empty ? 'Will be cleared · not saved yet' : 'Not saved yet', parsed.empty ? '' : doubt(input, parsed.value));
        }
        summary();
    }
    function summary(message, tone) {
        var waiting = dirty();
        var bad = waiting.filter(function (i) { return parse(i.value).bad; }).length;
        bar.hidden = !waiting.length && !message;
        bar.className = 'de-savebar' + (tone ? ' is-' + tone : '');
        if (waiting.length) {
            barText.textContent = bad
                ? bad + ' to fix' + (waiting.length > bad ? ', ' + (waiting.length - bad) + ' unsaved' : '')
                : waiting.length + ' unsaved';
        } else if (message) barText.textContent = message;
        saveBtn.hidden = discardBtn.hidden = !waiting.length;
        saveBtn.disabled = saving;
        saveBtn.textContent = saving ? 'Saving…' : 'Save';
        saveBtn.title = 'Save ' + waiting.length + ' change' + (waiting.length === 1 ? '' : 's') + ' (Ctrl+S)';
        if (topStatus) {
            topStatus.className = 'de-saved' + (waiting.length ? ' is-pending' : message && tone === 'ok' ? ' is-ok' : '');
            topStatus.textContent = waiting.length ? waiting.length + ' unsaved' : message && tone === 'ok' ? 'All changes saved' : '';
        }
    }

    function save() {
        if (saving) return;
        var waiting = dirty();
        if (!waiting.length) return;
        var firstBad = waiting.filter(function (i) { return parse(i.value).bad; })[0];
        if (firstBad) {
            firstBad.focus();
            firstBad.scrollIntoView({ block: 'center' });
            summary();
            return;
        }
        var batch = waiting.map(function (input) {
            var parsed = parse(input.value), row = input.closest('tr');
            if (!parsed.empty) input.value = parsed.text;
            var item = {
                indicator_id: Number(row.dataset.indicator),
                year_ec: Number(input.dataset.year),
                type: root.dataset.type,
                field: 'performance',
                value: parsed.empty ? null : parsed.value
            };
            if (input.dataset.periodId) item[root.dataset.type === 'quarter' ? 'quarter_id' : 'month_id'] = Number(input.dataset.periodId);
            return { input: input, row: row, item: item, empty: !!parsed.empty };
        });
        saving = true;
        summary();
        fetch(root.dataset.saveUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf },
            credentials: 'same-origin',
            body: JSON.stringify({ data: batch.map(function (entry) { return entry.item; }) })
        }).then(function (r) {
            return r.json().then(function (data) { return data; });
        }).then(function (data) {
            var results = data.results || [], failed = 0;
            batch.forEach(function (entry, i) {
                var result = results[i], input = entry.input, row = entry.row;
                if (!result || !result.ok) {
                    failed++;
                    input.classList.add('is-error');
                    input.title = (result && result.message) || data.message || 'Not saved.';
                    rowState(row, 'error', input.title);
                    return;
                }
                input.dataset.saved = input.value.trim();
                input.classList.remove('is-dirty', 'is-error');
                input.classList.add('is-saved');
                setTimeout(function () { input.classList.remove('is-saved'); }, 1600);
                if (periodView) {
                    row.dataset.stored = entry.empty ? 'missing' : result.verified ? 'verified' : 'waiting';
                    var note = entry.empty ? '' : doubt(input, entry.item.value);
                    if (entry.empty) rowState(row, 'missing', 'Not entered');
                    else if (result.verified) rowState(row, 'verified', 'Saved · Verified', note);
                    else rowState(row, 'waiting', 'Saved · Awaiting review', note);
                } else {
                    input.classList.toggle('is-waiting', result.verified === false && !entry.empty);
                    input.title = result.verified === false && !entry.empty ? 'Awaiting review' : '';
                }
            });
            saving = false;
            progress();
            var done = batch.length - failed;
            if (failed) summary(done + ' saved, ' + failed + ' not saved', 'bad');
            else summary(done + ' saved', 'ok');
            if (!failed) setTimeout(function () { if (!dirty().length) { bar.hidden = true; } }, 2200);
        }).catch(function () {
            saving = false;
            summary('Not saved. Check your connection.', 'bad');
            bar.hidden = false;
            saveBtn.hidden = discardBtn.hidden = false;
        });
    }
    function discard() {
        dirty().forEach(function (input) { input.value = input.dataset.saved; touched(input); });
        summary();
    }

    // ---- start: remember what is stored ----
    table.querySelectorAll('tbody tr[data-indicator]').forEach(function (row) {
        row.dataset.initial = row.dataset.state === 'missing' ? 'missing' : 'entered';
        row.dataset.stored = row.dataset.state || '';
    });
    table.querySelectorAll('.de-input').forEach(function (input) { input.dataset.saved = input.value.trim(); if (periodView) change(input); });
    progress();

    table.addEventListener('input', function (event) {
        if (event.target.classList && event.target.classList.contains('de-input')) touched(event.target);
    });
    saveBtn.addEventListener('click', save);
    discardBtn.addEventListener('click', discard);
    document.addEventListener('keydown', function (event) {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && dirty().length) { event.preventDefault(); save(); }
    });

    // ---- moving like a spreadsheet ----
    function column(input) {
        var cell = input.closest('td'), index = Array.prototype.indexOf.call(cell.parentNode.children, cell);
        return inputs().filter(function (other) {
            var c = other.closest('td');
            return Array.prototype.indexOf.call(c.parentNode.children, c) === index;
        });
    }
    table.addEventListener('keydown', function (event) {
        var input = event.target;
        if (!input.classList || !input.classList.contains('de-input')) return;
        var down = event.key === 'ArrowDown' || (event.key === 'Enter' && !event.shiftKey);
        var up = event.key === 'ArrowUp' || (event.key === 'Enter' && event.shiftKey);
        if (!down && !up) return;
        event.preventDefault();
        var col = column(input), next = col[col.indexOf(input) + (down ? 1 : -1)];
        if (next) { next.focus(); next.select(); }
        else if (dirty().length) saveBtn.focus();           // past the last box: the Save button is next
    });
    table.addEventListener('focusin', function (event) {
        if (event.target.classList && event.target.classList.contains('de-input')) event.target.select();
    });

    // ---- pasting a column from a spreadsheet ----
    table.addEventListener('paste', function (event) {
        var input = event.target;
        if (!input.classList || !input.classList.contains('de-input')) return;
        var text = (event.clipboardData || window.clipboardData).getData('text');
        var lines = text.replace(/\r/g, '').replace(/\n+$/, '').split('\n');
        if (lines.length < 2 && text.indexOf('\t') === -1) return;      // a single value pastes as usual
        event.preventDefault();
        var rowInputs = function (row) { return Array.prototype.slice.call(row.querySelectorAll('.de-input:not(:disabled)')); };
        var rows = Array.prototype.slice.call(table.querySelectorAll('tbody tr[data-indicator]'));
        var startRow = rows.indexOf(input.closest('tr')), startCol = rowInputs(input.closest('tr')).indexOf(input);
        lines.forEach(function (line, r) {
            var row = rows[startRow + r];
            if (!row) return;
            line.split('\t').forEach(function (cell, c) {
                var target = rowInputs(row)[startCol + c];
                if (!target) return;
                target.value = cell.trim();
                touched(target);
            });
        });
    });

    window.addEventListener('beforeunload', function (event) {
        if (dirty().length || saving) { event.preventDefault(); event.returnValue = ''; }
    });
})();
