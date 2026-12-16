/* Quality Control: ticking rows brings up a pill to approve or send back the lot, and anything that cannot
   be undone with one click (sending back, approving a whole queue) asks first. Without this script every
   button still submits the form; only the question is lost. */
(function () {
    'use strict';
    var form = document.getElementById('qc-form');
    if (!form) return;
    var boxes = Array.prototype.slice.call(form.querySelectorAll('input[name="ids"]'));
    var all = document.getElementById('qc-pick-all');
    var pill = document.getElementById('qc-pick');
    var text = document.getElementById('qc-pick-text');
    var dialog = document.getElementById('qc-confirm');
    var noun = form.dataset.noun || 'row';
    var agreed = false;

    function picked() { return boxes.filter(function (b) { return b.checked; }); }
    function paint() {
        var n = picked().length;
        pill.hidden = !n;
        text.textContent = n + ' selected';
        all.checked = n === boxes.length && n > 0;
        all.indeterminate = n > 0 && n < boxes.length;
    }
    all.addEventListener('change', function () {
        boxes.forEach(function (b) { b.checked = all.checked; });
        paint();
    });
    form.addEventListener('change', function (event) { if (event.target.name === 'ids') paint(); });
    document.getElementById('qc-pick-none').addEventListener('click', function () {
        boxes.forEach(function (b) { b.checked = false; });
        paint();
    });

    function ask(question, then, label) {
        if (!dialog || !dialog.showModal) { if (window.confirm(question)) then(); return; }
        dialog.querySelector('p').textContent = question;
        dialog.querySelector('[data-yes]').textContent = label || 'Yes, go ahead';     // the button names what it does
        dialog.querySelector('[data-yes]').onclick = function () { dialog.close(); then(); };
        dialog.querySelector('[data-no]').onclick = function () { dialog.close(); };
        dialog.showModal();
        dialog.querySelector('[data-no]').focus();
    }

    form.addEventListener('submit', function (event) {
        if (agreed) return;
        var button = event.submitter;
        if (!button) return;
        var question = button.dataset.confirm;
        if (button.id === 'qc-pick-reject') {
            var n = picked().length;
            question = 'Send back ' + n + ' ' + noun + (n === 1 ? '' : 's') + '? ' + (n === 1 ? 'It is' : 'They are') + ' cleared and must be entered again.';
        }
        if (!question) return;
        event.preventDefault();
        ask(question, function () {
            agreed = true;
            if (form.requestSubmit) form.requestSubmit(button); else button.click();
        }, /^Send back/.test(question) ? 'Send back' : /^Approve/.test(question) ? 'Approve' : '');
    });

    paint();
})();
