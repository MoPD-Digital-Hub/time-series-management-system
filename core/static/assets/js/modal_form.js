/* Forms that open in a modal. Any link with data-modal-form (or the older data-edit-indicator) opens its
   address in a dialog instead of leaving the page: the form is fetched from that address, posted back to
   it, and on success the page underneath reloads to show the change. Without JavaScript the link opens the
   same form as a page of its own. */
(function () {
    'use strict';
    if (!window.HTMLDialogElement || !window.fetch) return;      // very old browsers keep the full page

    var NOTE = 'tsms-form-saved';
    var dialog = null, dirty = false, busy = false;

    function build() {
        dialog = document.createElement('dialog');
        dialog.className = 'mf-dialog ts-page';
        dialog.setAttribute('aria-labelledby', 'mf-title');
        document.body.appendChild(dialog);
        dialog.addEventListener('click', function (event) {
            if (!event.target.closest('.mf-multi')) closePanels();     // a click elsewhere shuts an open dropdown
            if (event.target.closest('[data-mf-close]')) leave();
            else if (event.target === dialog) leave();                 // a click on the dimmed page
        });
        dialog.addEventListener('cancel', function (event) {                // Esc
            event.preventDefault();
            if (!closePanels()) leave();                                    // first Esc shuts an open dropdown
        });
        dialog.addEventListener('input', function () { dirty = true; });
        dialog.addEventListener('change', function () { dirty = true; });
        dialog.addEventListener('submit', save);
    }
    function leave() {
        if (busy) return;
        if (dirty && !window.confirm('Close without saving your changes?')) return;
        dialog.close();
        dialog.innerHTML = '';
    }
    function message(title, text) {
        dialog.innerHTML = '<div class="mf-loading"><strong>' + title + '</strong>' + text +
            (title === 'Loading…' ? '' : '<p style="margin-top:16px"><button type="button" class="mf-btn" data-mf-close>Close</button></p>') + '</div>';
    }
    function fill(html) {
        dialog.innerHTML = html;
        enhance(dialog);
        var bad = dialog.querySelector('.has-error input, .has-error select, .has-error textarea');
        var first = bad || dialog.querySelector('input:not([type="hidden"]), select, textarea');
        if (bad) bad.scrollIntoView({ block: 'center' });
        else dialog.querySelector('.mf-body').scrollTop = 0;
        if (first) first.focus({ preventScroll: !bad });
    }

    // ---------------------------------------------------------------- multi-select dropdown
    // Turns a .mf-multi block (a search box over a list of checkboxes) into a dropdown: a button that
    // shows what is ticked, and the list in a panel under it. The checkboxes stay the form's real fields.
    var CHEVRON = '<svg class="mf-multi-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
    function closePanels(except) {
        var open = false;
        dialog.querySelectorAll('.mf-multi.is-open').forEach(function (m) {
            if (m === except) return;
            m.classList.remove('is-open');
            m.querySelector('.mf-multi-btn').setAttribute('aria-expanded', 'false');
            open = true;
        });
        return open;
    }
    function enhance(root) {
        root.querySelectorAll('.mf-multi:not(.is-ready)').forEach(function (multi) {
            var panel = multi.querySelector('.mf-multi-panel');
            var search = multi.querySelector('.mf-multi-search input');
            var none = multi.querySelector('.mf-multi-none');
            var boxes = Array.prototype.slice.call(multi.querySelectorAll('input[type="checkbox"]'));
            var button = document.createElement('div');
            button.className = 'mf-multi-btn';
            button.tabIndex = 0;
            button.setAttribute('role', 'combobox');
            button.setAttribute('aria-haspopup', 'listbox');
            button.setAttribute('aria-expanded', 'false');
            button.setAttribute('aria-labelledby', 'mf-cats');
            multi.insertBefore(button, panel);
            multi.classList.add('is-ready');

            function paint() {
                var on = boxes.filter(function (b) { return b.checked; });
                var html = on.length ? on.map(function (b) {
                    return '<span class="mf-chip">' + b.parentNode.querySelector('span').textContent.replace(/[&<>]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]; }) +
                        '<button type="button" data-remove="' + b.value + '" aria-label="Remove">' +
                        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></span>';
                }).join('') : '<span class="mf-multi-placeholder">' + (multi.dataset.placeholder || 'Choose') + '</span>';
                button.innerHTML = '<span class="mf-multi-value">' + html + '</span>' + CHEVRON;
            }
            function toggle(show) {
                closePanels(multi);
                multi.classList.toggle('is-open', show);
                button.setAttribute('aria-expanded', show ? 'true' : 'false');
                if (show) { search.value = ''; filter(); search.focus(); panel.scrollIntoView({ block: 'nearest' }); }
            }
            function filter() {
                var q = search.value.trim().toLowerCase(), any = false;
                boxes.forEach(function (b) {
                    var hit = !q || b.parentNode.textContent.toLowerCase().indexOf(q) !== -1;
                    b.parentNode.hidden = !hit;
                    any = any || hit;
                });
                // A topic heading shows only while one of its categories does.
                multi.querySelectorAll('.mf-multi-group').forEach(function (group) {
                    var next = group.nextElementSibling, shown = false;
                    while (next && next.tagName === 'LABEL') { shown = shown || !next.hidden; next = next.nextElementSibling; }
                    group.hidden = !shown;
                });
                if (none) none.hidden = any || !boxes.length;
            }
            button.addEventListener('click', function (event) {
                var remove = event.target.closest('[data-remove]');
                if (remove) {
                    var box = boxes.filter(function (b) { return b.value === remove.dataset.remove; })[0];
                    box.checked = false;
                    box.dispatchEvent(new Event('change', { bubbles: true }));
                    return;
                }
                toggle(!multi.classList.contains('is-open'));
            });
            button.addEventListener('keydown', function (event) {
                if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') { event.preventDefault(); toggle(true); }
            });
            search.addEventListener('input', filter);
            search.addEventListener('keydown', function (event) { if (event.key === 'Enter') event.preventDefault(); });   // not a submit
            multi.addEventListener('change', paint);
            paint();
        });
    }

    function open(url) {
        if (!dialog) build();
        dirty = false;
        message('Loading…', '');
        dialog.showModal();
        fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' }, credentials: 'same-origin' })
            .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
            .then(fill)
            .catch(function (error) {
                if (error.message === '403') message('You do not have permission for this', 'Ask an administrator if you think you should.');
                else message('The form could not be loaded', 'Check your connection and try again.');
            });
    }

    // Something the server will not show again (a new account's password). It is built with textContent,
    // kept out of storage, and gone once the dialog closes and the page reloads.
    function reveal(secret) {
        dialog.innerHTML = '<div class="mf-secret"><h2></h2><p></p><div class="mf-secret-row"><code></code>' +
            '<button type="button" class="mf-btn" data-copy>Copy</button></div>' +
            '<button type="button" class="mf-btn is-primary" data-done>Done</button></div>';
        dialog.querySelector('h2').textContent = secret.heading;
        dialog.querySelector('p').textContent = secret.text;
        dialog.querySelector('code').textContent = secret.value;
        var copy = dialog.querySelector('[data-copy]');
        copy.addEventListener('click', function () {
            var done = function () { copy.textContent = 'Copied'; };
            if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(secret.value).then(done, function () { copy.textContent = 'Select it and copy'; });
            else copy.textContent = 'Select it and copy';
        });
        var finish = function () { window.location.reload(); };
        dialog.querySelector('[data-done]').addEventListener('click', finish);
        dialog.addEventListener('close', finish);
        dialog.querySelector('[data-done]').focus();
    }

    function save(event) {
        event.preventDefault();
        if (busy) return;
        var form = event.target;
        var button = form.querySelector('[type="submit"]');
        var status = form.querySelector('.mf-status');
        busy = true;
        button.disabled = true;
        status.textContent = 'Saving…';
        fetch(form.action, {
            method: 'POST',
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
            credentials: 'same-origin',
            body: new FormData(form)
        }).then(function (r) {
            if (r.status === 422) return r.text().then(function (html) { busy = false; fill(html); });
            if (!r.ok) throw new Error(r.status);
            return r.json().then(function (data) {
                dirty = false;
                if (data.secret) { busy = false; return reveal(data.secret); }   // a new password: shown once, then the page reloads
                try { sessionStorage.setItem(NOTE, data.title || '1'); } catch (e) {}
                window.location.reload();
            });
        }).catch(function (error) {
            busy = false;
            button.disabled = false;
            status.textContent = error.message === '403'
                ? 'Not saved. You do not have permission for this.'
                : 'Not saved. Check your connection and try again.';
        });
    }

    document.addEventListener('click', function (event) {
        var link = event.target.closest && event.target.closest('a[data-modal-form], a[data-edit-indicator]');
        if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;   // new-tab clicks pass through
        event.preventDefault();
        open(link.href);
    });

    // After a save the page reloads; say so once.
    try {
        var saved = sessionStorage.getItem(NOTE);
        if (saved) {
            sessionStorage.removeItem(NOTE);
            var toast = document.createElement('div');
            toast.className = 'mf-toast';
            toast.setAttribute('role', 'status');
            toast.textContent = saved === '1' ? 'Saved' : 'Saved: ' + saved;
            document.addEventListener('DOMContentLoaded', function () {
                document.body.appendChild(toast);
                setTimeout(function () { toast.classList.add('is-leaving'); }, 3600);
                setTimeout(function () { toast.remove(); }, 4000);
            });
        }
    } catch (e) {}
})();
