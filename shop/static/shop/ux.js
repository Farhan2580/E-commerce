(() => {
    'use strict';
    // "/" jumps to the search box, unless the visitor is already typing somewhere.
    const search = document.querySelector('#nav-search');
    document.addEventListener('keydown', event => {
        if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || !search) return;
        if (event.target.closest('input, textarea, select, [contenteditable="true"]')) return;
        if (!search.offsetParent) return;
        event.preventDefault();
        search.focus();
        search.select();
    });

    // Filter and sort links leave out empty fields (no "?q=&min_price=&...").
    document.querySelectorAll('#collection-filters, #collection-sort').forEach(node => {
        (node.form || node).addEventListener('formdata', event => {
            [...event.formData.entries()].forEach(([name, value]) => { if (value === '') event.formData.delete(name); });
        });
    });

    // Sorting applies as soon as an option is picked.
    const sortSelect = document.querySelector('#collection-sort');
    if (sortSelect) {
        sortSelect.form.querySelector('[data-sort-submit]')?.setAttribute('hidden', '');
        sortSelect.addEventListener('change', () => sortSelect.form.requestSubmit());
    }

    // On wide screens the filter panel sits beside the results, so each change
    // applies at once. On phones the panel is a drawer: visitors pick several
    // filters, then press Apply.
    const filters = document.querySelector('#collection-filters');
    const wide = matchMedia('(min-width: 761px)');
    if (filters) {
        const apply = filters.querySelector('[data-apply-filters]');
        const sync = () => apply?.toggleAttribute('hidden', wide.matches);
        sync();
        wide.addEventListener?.('change', sync);
        filters.addEventListener('change', event => {
            const field = event.target;
            if (!wide.matches || !field.name) return;
            if (field.type === 'number' && !field.checkValidity()) return;
            filters.classList.add('is-updating');
            filters.requestSubmit();
        });
    }

    // The header slims down once the visitor scrolls into the page; the gap
    // between the two thresholds stops it flickering at the boundary.
    const header = document.querySelector('.gf-header');
    if (header) {
        let compact = false, frame = 0;
        const update = () => {
            frame = 0;
            const next = compact ? scrollY > 40 : scrollY > 160;
            if (next !== compact) {
                compact = next;
                header.classList.toggle('is-compact', compact);
            }
        };
        addEventListener('scroll', () => { if (!frame) frame = requestAnimationFrame(update); }, {passive: true});
        update();
    }
})();
