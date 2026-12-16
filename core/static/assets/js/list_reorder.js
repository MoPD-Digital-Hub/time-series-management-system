/* Drag-and-drop ordering for a list table. A table with data-reorder-url lets its rows (each with data-id
   and a .lp-grip button) be dragged by the grip, or moved with the arrow keys while the grip has focus.
   Each move is saved at once: the address is told which row moved and which row it now sits before or
   after. If saving fails the page reloads, so the list never shows an order that was not kept. */
(function () {
    'use strict';
    var table = document.querySelector('table[data-reorder-url]');
    if (!table) return;
    var body = table.tBodies[0];
    var live = document.getElementById('lp-live');
    var dragged = null, startIndex = -1, timer = null;

    function cookie(name) {
        var m = document.cookie.match('(?:^|;)\\s*' + name + '=([^;]+)');
        return m ? decodeURIComponent(m[1]) : '';
    }
    function rows() { return Array.prototype.slice.call(body.rows); }
    function say(text) { if (live) live.textContent = text; }
    function note(text, bad) {
        var old = document.querySelector('.mf-toast');
        if (old) old.remove();
        var toast = document.createElement('div');
        toast.className = 'mf-toast' + (bad ? ' is-bad' : '');
        toast.setAttribute('role', 'status');
        toast.textContent = text;
        document.body.appendChild(toast);
        setTimeout(function () { toast.classList.add('is-leaving'); }, 2200);
        setTimeout(function () { toast.remove(); }, 2600);
    }

    function save(row) {
        var prev = row.previousElementSibling, next = row.nextElementSibling;
        var payload = { moved: Number(row.dataset.id) };
        if (next) payload.before = Number(next.dataset.id);
        else if (prev) payload.after = Number(prev.dataset.id);
        else return;
        table.classList.add('is-saving');
        fetch(table.dataset.reorderUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') },
            credentials: 'same-origin',
            body: JSON.stringify(payload)
        }).then(function (r) {
            if (!r.ok) throw new Error(r.status);
            note('Order saved');
            say('Order saved.');
        }).catch(function () {
            note('The new order could not be saved. Reloading the list…', true);
            setTimeout(function () { window.location.reload(); }, 1400);
        }).finally(function () { table.classList.remove('is-saving'); });
    }

    // ---- dragging: a row becomes draggable only while its grip is held ----
    body.addEventListener('pointerdown', function (event) {
        var grip = event.target.closest('.lp-grip');
        if (grip) grip.closest('tr').draggable = true;
    });
    body.addEventListener('pointerup', function (event) {
        var grip = event.target.closest('.lp-grip');
        if (grip && !dragged) grip.closest('tr').draggable = false;
    });
    body.addEventListener('dragstart', function (event) {
        var row = event.target.closest('tr');
        if (!row || !row.draggable) return;
        dragged = row;
        startIndex = rows().indexOf(row);
        event.dataTransfer.effectAllowed = 'move';
        try { event.dataTransfer.setData('text/plain', row.dataset.id); } catch (e) {}
        setTimeout(function () { row.classList.add('is-dragging'); }, 0);   // after the browser takes its picture of the row
    });
    body.addEventListener('dragover', function (event) {
        if (!dragged) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
        var over = event.target.closest('tr');
        if (!over || over === dragged || over.parentNode !== body) return;
        var box = over.getBoundingClientRect();
        var after = event.clientY > box.top + box.height / 2;
        body.insertBefore(dragged, after ? over.nextSibling : over);
    });
    body.addEventListener('drop', function (event) { if (dragged) event.preventDefault(); });
    body.addEventListener('dragend', function () {
        if (!dragged) return;
        var row = dragged;
        dragged = null;
        row.classList.remove('is-dragging');
        row.draggable = false;
        if (rows().indexOf(row) !== startIndex) save(row);
    });

    // ---- keyboard: arrow keys on the grip ----
    body.addEventListener('keydown', function (event) {
        var grip = event.target.closest('.lp-grip');
        if (!grip || (event.key !== 'ArrowUp' && event.key !== 'ArrowDown')) return;
        event.preventDefault();
        var row = grip.closest('tr');
        var other = event.key === 'ArrowUp' ? row.previousElementSibling : row.nextElementSibling;
        if (!other) return;
        body.insertBefore(row, event.key === 'ArrowUp' ? other : other.nextSibling);
        grip.focus();
        say('Moved to position ' + (rows().indexOf(row) + 1) + ' of ' + body.rows.length + '.');
        clearTimeout(timer);
        timer = setTimeout(function () { save(row); }, 600);      // several presses, one save
    });
})();
