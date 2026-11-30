(() => {
    'use strict';
    // The category bar stays on one row: whatever does not fit moves, from the end,
    // into a "More" menu. Re-measured on resize, so wide screens show every link.
    const bar = document.querySelector('.gf-categories > .gf-shell');
    if (!bar) return;
    const items = [...bar.children];
    const more = document.createElement('details');
    more.className = 'gf-category-more';
    more.hidden = true;
    more.innerHTML = '<summary>More <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg></summary><div class="gf-category-more-panel"></div>';
    const panel = more.lastElementChild;
    bar.appendChild(more);

    const overflowing = () => bar.scrollWidth > bar.clientWidth + 1;
    const fit = () => {
        more.open = false;
        items.forEach(item => bar.insertBefore(item, more));
        more.hidden = true;
        if (!bar.offsetParent || !overflowing()) return;
        more.hidden = false;
        for (let index = items.length - 1; index >= 0 && overflowing(); index -= 1) {
            panel.prepend(items[index]);
        }
    };

    let frame = 0;
    const schedule = () => {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(fit);
    };
    addEventListener('resize', schedule);
    document.fonts?.ready.then(schedule);
    fit();

    document.addEventListener('click', event => {
        if (more.open && !more.contains(event.target)) more.open = false;
    });
    more.addEventListener('keydown', event => {
        if (event.key === 'Escape' && more.open) {
            more.open = false;
            more.querySelector('summary').focus();
        }
    });
})();
