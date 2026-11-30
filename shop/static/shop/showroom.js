(() => {
    'use strict';
    // The ring turns one step every few seconds. Dragging spins it with momentum and
    // settles on the nearest product; tapping a side product brings it to the front.
    const root = document.querySelector('[data-showroom]');
    const ring = root?.querySelector('[data-showroom-ring]');
    if (!ring || ring.children.length < 3) return;
    const stage = root.querySelector('[data-showroom-stage]');
    const items = [...ring.children];
    const count = items.length;
    const step = 360 / count;
    const info = root.querySelector('[data-showroom-info]');
    const nameText = root.querySelector('[data-showroom-name]');
    const priceText = root.querySelector('[data-showroom-price]');
    const categoryText = root.querySelector('[data-showroom-category]');
    const originalText = root.querySelector('[data-showroom-original]');
    const saveText = root.querySelector('[data-showroom-save]');
    const stockText = root.querySelector('[data-showroom-stock]');
    const dots = [...root.querySelectorAll('.gf-showroom-dots > span')];
    const link = root.querySelector('[data-showroom-link]');
    const pause = root.querySelector('[data-showroom-pause]');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const DWELL = 3400;

    let angle = 0, target = 0, front = 0, frame = 0, last = 0;
    let dragging = false, moved = false, startX = 0, startAngle = 0, lastX = 0, lastTime = 0, velocity = 0;
    let degreesPerPixel = .3;
    let paused = false, hovering = false, focused = false, visible = true;

    const layout = () => {
        const width = items[0].offsetWidth || 160;
        const radius = Math.max(width * .95, width / 2 / Math.tan(Math.PI / count) + width * .18);
        // Set on the stage so the orbit and floor can size themselves to the ring.
        stage.style.setProperty('--radius', `${Math.round(radius)}px`);
        degreesPerPixel = step / width;
    };

    const setFront = index => {
        items[front].classList.remove('is-front');
        front = index;
        const item = items[front];
        item.classList.add('is-front');
        nameText.textContent = item.dataset.name;
        priceText.textContent = item.dataset.price;
        categoryText.textContent = item.dataset.category;
        originalText.textContent = item.dataset.original || '';
        originalText.hidden = !item.dataset.original;
        saveText.textContent = item.dataset.save || '';
        saveText.hidden = !item.dataset.save;
        stockText.textContent = item.dataset.stock;
        dots.forEach((dot, position) => dot.classList.toggle('is-active', position === front));
        link.href = item.dataset.url;
        link.setAttribute('aria-label', `View product: ${item.dataset.name}`);
        info.classList.remove('is-changing');
        void info.offsetWidth;
        info.classList.add('is-changing');
    };

    const render = () => {
        ring.style.transform = `translateZ(calc(var(--radius) * -1)) rotateX(-7deg) rotateY(${angle}deg)`;
        items.forEach((item, index) => {
            // 1 when facing the visitor, -1 at the back. The front half stays solid so cards
            // never look see-through; only the back half fades away for depth.
            const facing = Math.cos((index * step + angle) * Math.PI / 180);
            item.style.opacity = facing >= 0 ? '1' : (1 + facing * .8).toFixed(3);
        });
        const index = ((Math.round(-angle / step) % count) + count) % count;
        if (index !== front) setFront(index);
    };

    const tick = time => {
        frame = 0;
        const elapsed = last ? Math.min(64, time - last) : 16;
        last = time;
        if (!dragging) {
            const gap = target - angle;
            const ease = reduced.matches ? 1 : 1 - Math.exp(-elapsed / 170);
            angle = Math.abs(gap) < .04 ? target : angle + gap * ease;
        }
        render();
        if (dragging || angle !== target) frame = requestAnimationFrame(tick);
        else last = 0;
    };
    const animate = () => { if (!frame) frame = requestAnimationFrame(tick); };

    // Only moves the visitor made are announced; automatic turns stay silent.
    const turn = (steps, byVisitor) => {
        info.setAttribute('aria-live', byVisitor ? 'polite' : 'off');
        target = Math.round(target / step) * step - steps * step;
        animate();
        if (byVisitor) restartTimer();
    };

    let timer = 0;
    const canTurn = () => !paused && !hovering && !focused && visible && !dragging && !document.hidden && !reduced.matches;
    const restartTimer = () => {
        clearInterval(timer);
        timer = setInterval(() => { if (canTurn()) turn(1, false); }, DWELL);
    };

    root.querySelector('[data-showroom-next]').addEventListener('click', () => turn(1, true));
    root.querySelector('[data-showroom-prev]').addEventListener('click', () => turn(-1, true));
    const syncPause = () => {
        pause.hidden = reduced.matches;
        pause.setAttribute('aria-pressed', String(paused));
        pause.setAttribute('aria-label', paused ? 'Play the showroom' : 'Pause the showroom');
        pause.firstElementChild.textContent = paused ? '▶' : '❚❚';
    };
    pause.addEventListener('click', () => { paused = !paused; syncPause(); });
    reduced.addEventListener?.('change', syncPause);
    syncPause();

    root.addEventListener('keydown', event => {
        if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
            if (event.target.closest('input, textarea, select')) return;
            event.preventDefault();
            turn(event.key === 'ArrowRight' ? 1 : -1, true);
        }
    });
    // Keyboard focus holds the ring still; a mouse click on a button does not.
    root.addEventListener('focusin', event => { focused = event.target.matches(':focus-visible'); });
    root.addEventListener('focusout', event => { focused = root.contains(event.relatedTarget); });
    stage.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') hovering = true; });
    stage.addEventListener('pointerleave', () => { hovering = false; });

    stage.addEventListener('pointerdown', event => {
        if (event.button !== 0) return;
        dragging = true;
        moved = false;
        startX = lastX = event.clientX;
        startAngle = angle;
        lastTime = event.timeStamp;
        velocity = 0;
    });
    stage.addEventListener('pointermove', event => {
        if (!dragging) return;
        const distance = event.clientX - startX;
        if (!moved) {
            if (Math.abs(distance) < 6) return;
            // Capture only once it is a drag, so a plain tap still reaches the product link.
            moved = true;
            stage.setPointerCapture(event.pointerId);
            stage.classList.add('is-dragging');
        }
        const elapsed = Math.max(1, event.timeStamp - lastTime);
        velocity = (event.clientX - lastX) / elapsed;
        lastX = event.clientX;
        lastTime = event.timeStamp;
        angle = startAngle + distance * degreesPerPixel;
        animate();
    });
    const release = () => {
        if (!dragging) return;
        dragging = false;
        stage.classList.remove('is-dragging');
        if (!moved) return;
        const fling = velocity * 220 * degreesPerPixel;
        info.setAttribute('aria-live', 'polite');
        target = Math.round((angle + fling) / step) * step;
        animate();
        restartTimer();
    };
    stage.addEventListener('pointerup', release);
    stage.addEventListener('pointercancel', release);
    stage.addEventListener('click', event => {
        if (moved) {
            event.preventDefault();
            moved = false;
            return;
        }
        const item = event.target.closest('li');
        if (!item || item === items[front]) return;
        // A side product turns to the front first; a second tap opens it.
        event.preventDefault();
        let steps = (items.indexOf(item) - front) % count;
        if (steps > count / 2) steps -= count;
        if (steps < -count / 2) steps += count;
        turn(steps, true);
    });

    if ('IntersectionObserver' in window) {
        new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(root);
    }
    let resizeFrame = 0;
    addEventListener('resize', () => {
        cancelAnimationFrame(resizeFrame);
        resizeFrame = requestAnimationFrame(() => { layout(); render(); });
    });

    layout();
    render();
    restartTimer();
})();
