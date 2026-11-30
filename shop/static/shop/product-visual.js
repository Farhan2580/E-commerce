(() => {
    'use strict';
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const storyImage = document.querySelector('[data-story-image]');

    // ---------- Highlights stage ----------
    const root = document.querySelector('[data-highlights]');
    if (root) {
        const stage = root.querySelector('[data-hl-stage]');
        const center = root.querySelector('.gf-hl-center');
        const product = root.querySelector('[data-hl-product]');
        const image = root.querySelector('[data-hl-image]');
        const lines = root.querySelector('[data-hl-lines]');
        const chips = [...root.querySelectorAll('.gf-hl-chip')];
        const counters = [...root.querySelectorAll('[data-count]')];
        const productName = root.dataset.productName || image.alt;

        const format = (value, node) => {
            const decimals = Number(node.dataset.decimals) || 0;
            return (decimals ? value.toFixed(decimals) : Math.round(value).toLocaleString('en-US')) + node.dataset.unit;
        };
        const countUp = node => {
            const end = parseFloat(node.dataset.count), started = performance.now(), final = node.dataset.final;
            const tick = now => {
                const progress = Math.min(1, (now - started) / 1300);
                node.textContent = progress < 1 ? format(end * (1 - Math.pow(1 - progress, 3)), node) : final;
                if (progress < 1) requestAnimationFrame(tick);
            };
            requestAnimationFrame(tick);
        };

        // Each chip joins the product with a curve from its inner edge.
        const drawLines = () => {
            if (!lines || getComputedStyle(lines).display === 'none' || !chips.length) return;
            const box = stage.getBoundingClientRect(), mid = center.getBoundingClientRect();
            const width = product.offsetWidth, height = product.offsetHeight;
            const top = mid.top - box.top + (mid.height - height) / 2;
            lines.setAttribute('viewBox', `0 0 ${box.width} ${box.height}`);
            const sides = {left: chips.filter(chip => chip.dataset.side === 'left'), right: chips.filter(chip => chip.dataset.side === 'right')};
            lines.innerHTML = chips.map((chip, index) => {
                const rect = chip.getBoundingClientRect(), side = chip.dataset.side, group = sides[side];
                const share = (group.indexOf(chip) + 1) / (group.length + 1);
                const x1 = (side === 'left' ? rect.right : rect.left) - box.left;
                const y1 = rect.top + rect.height / 2 - box.top;
                const x2 = mid.left - box.left + mid.width / 2 + (side === 'left' ? -1 : 1) * width * .22;
                const y2 = top + height * (.18 + .64 * share);
                const bend = (x1 + x2) / 2;
                const path = `M${x1.toFixed(1)} ${y1.toFixed(1)} C ${bend.toFixed(1)} ${y1.toFixed(1)}, ${bend.toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
                return `<path class="gf-hl-line" pathLength="1" style="--n:${index}" d="${path}"/><path class="gf-hl-runner" pathLength="1" style="--n:${index}" d="${path}"/>`;
            }).join('');
        };

        counters.forEach(node => { node.dataset.final = node.textContent; });
        if (!reduced) {
            root.classList.add('gf-hl-animate');
            chips.forEach((chip, index) => chip.style.setProperty('--n', index));
            counters.forEach(node => { node.textContent = format(0, node); });
            const sparks = root.querySelector('[data-hl-sparks]');
            for (let index = 0; index < 12; index += 1) {
                const spark = document.createElement('i');
                const size = 3 + Math.random() * 5;
                spark.style.cssText = `left:${25 + Math.random() * 50}%;top:${55 + Math.random() * 30}%;width:${size}px;height:${size}px;animation-duration:${5 + Math.random() * 5}s;animation-delay:${-Math.random() * 8}s`;
                sparks.appendChild(spark);
            }
        }

        // Tilt toward the mouse, or sway gently; only while the stage is on screen.
        let visible = false, frame = 0, time = 0, pointer = null;
        const sway = () => {
            frame = 0;
            if (!visible || reduced) return;
            time += .016;
            const [x, y] = pointer || [Math.sin(time * .8) * .24, Math.cos(time * .6) * .1];
            product.style.transform = `perspective(1000px) rotateY(${(x * 34).toFixed(2)}deg) rotateX(${(-y * 18).toFixed(2)}deg)`;
            frame = requestAnimationFrame(sway);
        };
        stage.addEventListener('pointermove', event => {
            if (event.pointerType !== 'mouse') return;
            const rect = stage.getBoundingClientRect();
            pointer = [(event.clientX - rect.left) / rect.width - .5, (event.clientY - rect.top) / rect.height - .5];
        });
        stage.addEventListener('pointerleave', () => { pointer = null; });
        new IntersectionObserver(([entry]) => {
            visible = entry.isIntersecting;
            if (visible && !root.classList.contains('is-visible')) {
                root.classList.add('is-visible');
                drawLines();
                if (!reduced) counters.forEach(countUp);
            }
            if (visible && !frame) frame = requestAnimationFrame(sway);
        }, {threshold: .25}).observe(root);
        let resizeFrame = 0;
        addEventListener('resize', () => {
            cancelAnimationFrame(resizeFrame);
            resizeFrame = requestAnimationFrame(drawLines);
        });

        // Colour swatches turn the product to another finish and keep the
        // purchase form's option in step, in both directions.
        const swatches = [...root.querySelectorAll('[data-swatch]')];
        const label = root.querySelector('[data-swatch-label]');
        const select = document.querySelector('#variant-select');
        const apply = (button, fromForm) => {
            if (button.getAttribute('aria-pressed') === 'true' && !fromForm) return;
            swatches.forEach(other => other.setAttribute('aria-pressed', String(other === button)));
            label.textContent = button.dataset.label;
            root.style.setProperty('--c1', button.dataset.glow1);
            root.style.setProperty('--c2', button.dataset.glow2);
            const swap = () => {
                if (button.dataset.image) {
                    image.src = button.dataset.image;
                    if (storyImage) storyImage.src = button.dataset.image;
                }
                image.alt = `${productName} in ${button.dataset.name}`;
            };
            if (reduced) swap();
            else {
                image.classList.add('is-turning');
                setTimeout(() => { swap(); image.classList.remove('is-turning'); }, 380);
            }
            if (!fromForm && select && select.value !== button.dataset.variant) {
                select.value = button.dataset.variant;
                select.dispatchEvent(new Event('change', {bubbles: true}));
            }
        };
        swatches.forEach(button => button.addEventListener('click', () => apply(button, false)));
        select?.addEventListener('change', () => {
            const option = select.selectedOptions[0];
            if (!option || !option.value) return;
            const text = option.textContent.toLowerCase();
            const match = swatches.find(button => button.dataset.variant === option.value)
                || swatches.find(button => text.includes(button.dataset.name.toLowerCase()));
            if (match && match.getAttribute('aria-pressed') !== 'true') apply(match, true);
        });
    }

    // ---------- Specification story ----------
    const story = document.querySelector('[data-story]');
    if (story) {
        const groups = [...story.querySelectorAll('[data-story-group]')];
        const product = story.querySelector('[data-story-product]');
        const aura = story.querySelector('[data-story-aura]');
        const dot = story.querySelector('[data-story-dot]');
        const name = story.querySelector('[data-story-name]');
        const moves = {
            display: 'scale(1.1)', camera: 'scale(1.9)', performance: 'rotate(-7deg) scale(1.03)',
            battery: 'rotate(8deg) scale(1.04)', build: 'perspective(900px) rotateY(26deg) scale(.95)',
            connectivity: 'rotate(-3deg) scale(1.02)', sound: 'scale(1.06)', more: 'none'
        };
        if (!reduced) story.classList.add('gf-story-animate');
        const activate = group => {
            groups.forEach(other => other.classList.toggle('is-active', other === group));
            group.classList.add('is-seen');
            if (!product) return;
            const slug = group.dataset.storyGroup, colour = getComputedStyle(group).getPropertyValue('--gc').trim();
            // Camera zooms toward the top-left, where phone cameras usually sit.
            product.style.transformOrigin = slug === 'camera' ? '32% 22%' : '50% 50%';
            product.style.transform = moves[slug] || 'none';
            aura.style.background = colour;
            dot.style.background = colour;
            name.textContent = group.dataset.title;
        };
        if (groups.length) activate(groups[0]);
        if ('IntersectionObserver' in window) {
            const observer = new IntersectionObserver(entries => {
                entries.forEach(entry => { if (entry.isIntersecting) activate(entry.target); });
            }, {rootMargin: '-35% 0px -55% 0px'});
            groups.forEach(group => observer.observe(group));
        } else {
            groups.forEach(group => group.classList.add('is-seen'));
        }
    }
})();
