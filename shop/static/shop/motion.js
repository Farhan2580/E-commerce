(() => {
    'use strict';
    // YouTube loads only when the visitor asks for it: the link opens YouTube without JS.
    document.addEventListener('click', event => {
        const link = event.target.closest('[data-youtube]');
        const id = link?.dataset.youtube || '';
        if (!/^[\w-]{11}$/.test(id)) return;
        event.preventDefault();
        const frame = document.createElement('iframe');
        frame.src = `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&rel=0&playsinline=1`;
        frame.title = link.dataset.youtubeTitle || 'Product video';
        frame.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture';
        frame.allowFullscreen = true;
        frame.referrerPolicy = 'strict-origin-when-cross-origin';
        frame.className = 'gf-youtube-frame';
        link.replaceWith(frame);
        frame.focus();
    });

    if (!('IntersectionObserver' in window)) return;

    // Pause the colour current wherever it is off screen. A heading is paused
    // through its section so the section's accent bar stays in step with it.
    const watched = new WeakSet();
    const observer = new IntersectionObserver(entries => {
        entries.forEach(entry => entry.target.classList.toggle('gf-motion-idle', !entry.isIntersecting));
    }, {rootMargin: '120px 0px'});
    const watch = node => {
        if (!node || watched.has(node)) return;
        watched.add(node);
        observer.observe(node);
    };

    // Silent looping videos download only once shown, and pause when scrolled away
    // or on a hidden banner slide. Reduced motion and data saver keep the still image.
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const saveData = Boolean(navigator.connection && navigator.connection.saveData);
    const videos = new WeakSet();
    const videoObserver = new IntersectionObserver(entries => {
        entries.forEach(({target: video, isIntersecting}) => {
            if (!isIntersecting || reduced.matches || saveData) {
                video.pause();
                return;
            }
            const source = video.querySelector('source[data-src]');
            if (source) {
                source.src = source.dataset.src;
                source.removeAttribute('data-src');
                video.load();
            }
            video.play().catch(() => {});
        });
    }, {threshold: .25});
    reduced.addEventListener?.('change', () => {
        if (reduced.matches) document.querySelectorAll('video[data-autoplay-video]').forEach(video => video.pause());
    });

    const scan = () => {
        document.querySelectorAll('.gf-section-heading').forEach(heading => watch(heading.closest('.gf-section, .gf-page') || heading));
        document.querySelectorAll('.gf-home-sections > .gf-section, .gf-collection-hero, .gf-showroom, .gf-footer .gf-brand').forEach(watch);
        document.querySelectorAll('video[data-autoplay-video]').forEach(video => {
            if (videos.has(video)) return;
            videos.add(video);
            videoObserver.observe(video);
        });
    };
    scan();
    let pending = 0;
    const main = document.querySelector('main');
    if (main) new MutationObserver(() => {
        if (!pending) pending = requestAnimationFrame(() => { pending = 0; scan(); });
    }).observe(main, {childList: true, subtree: true});
})();
