/* Local charts: no CDN, no third-party tracking, tables remain usable without JS. */
(() => {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const colors = ['#f28a3c','#5087d8','#319781','#8d73bc','#cb6572','#589cbb','#b49945','#788598'];
  const number = new Intl.NumberFormat('en-BD', { maximumFractionDigits: 2 });
  const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
  const node = (tag, attrs = {}, text = '') => {
    const el = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([key,value]) => el.setAttribute(key, value));
    if (text) el.textContent = text;
    return el;
  };
  const html = (tag, className, text) => {
    const el = document.createElement(tag); el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  };
  const format = (value, unit) => (unit === 'BDT' ? '৳' : '') + number.format(value);
  function bindTip(target, container, text) {
    const tip = container.querySelector('.ga-chart-tooltip');
    const show = () => {
      tip.textContent = text; tip.hidden = false;
      const rect = target.getBoundingClientRect(), outer = container.getBoundingClientRect();
      tip.style.left = Math.max(0, Math.min(rect.left - outer.left, outer.width - tip.offsetWidth)) + 'px';
      tip.style.top = Math.max(0, rect.top - outer.top - tip.offsetHeight - 8) + 'px';
    };
    target.addEventListener('pointerenter', show); target.addEventListener('focus', show);
    target.addEventListener('pointerleave', () => { tip.hidden = true; });
    target.addEventListener('blur', () => { tip.hidden = true; });
    target.addEventListener('keydown', event => { if (event.key === 'Escape') tip.hidden = true; });
  }
  function line(container, data) {
    const width = 760, height = 275, left = 65, right = 18, top = 18, bottom = 42;
    const plotW = width - left - right, plotH = height - top - bottom;
    const max = Math.max(1, ...data.values) * 1.12;
    const svg = node('svg', { viewBox:`0 0 ${width} ${height}`, role:'img', 'aria-label':data.title });
    const x = i => left + (data.values.length <= 1 ? plotW / 2 : i * plotW / (data.values.length - 1));
    const y = value => top + plotH - value / max * plotH;
    for (let i = 0; i <= 4; i++) {
      const value = max * i / 4, yy = y(value);
      svg.append(node('line', { x1:left, x2:width-right, y1:yy, y2:yy, class:'ga-gridline' }));
      svg.append(node('text', { x:left-10, y:yy+4, 'text-anchor':'end' }, compact.format(value)));
    }
    const points = data.values.map((value, i) => `${x(i)},${y(value)}`);
    if (points.length) {
      svg.append(node('path', { d:`M ${x(0)},${y(0)} L ${points.join(' L ')} L ${x(points.length-1)},${y(0)} Z`, fill:'#ff934714' }));
      svg.append(node('path', { d:`M ${points.join(' L ')}`, fill:'none', stroke:'#ed8a48', 'stroke-width':2.5, 'stroke-linejoin':'round' }));
    }
    const labelIndices = new Set([0,Math.round((points.length-1)/4),Math.round((points.length-1)/2),Math.round((points.length-1)*3/4),points.length-1]);
    data.values.forEach((value, i) => {
      const label = `${data.labels[i]}: ${format(value, data.unit)}`;
      const dot = node('circle', { cx:x(i), cy:y(value), r:data.values.length > 100 ? 2 : 3.5, fill:'#ed8a48', tabindex:0, class:'ga-chart-point', 'aria-label':label });
      dot.append(node('title', {}, label)); svg.append(dot); bindTip(dot,container,label);
      if (labelIndices.has(i)) svg.append(node('text', { x:x(i), y:height-13, 'text-anchor':i===0?'start':i===points.length-1?'end':'middle' }, data.labels[i]));
    });
    container.append(svg);
  }
  function bars(container, data) {
    const list = html('div','ga-bars');
    const negative = Math.min(0,...data.values), positive = Math.max(0,...data.values);
    const range = positive - negative || 1, zero = -negative / range * 100;
    data.values.forEach((value, i) => {
      const row = html('div','ga-bar-row');
      const label = html('span','ga-bar-label',data.labels[i]); label.title = data.labels[i];
      const track = html('div','ga-bar-track'); track.setAttribute('aria-hidden','true');
      const fill = html('div','ga-bar-fill' + (value < 0 ? ' ga-bar-negative' : ''));
      fill.style.left = (value < 0 ? zero + value / range * 100 : zero) + '%';
      fill.style.width = Math.abs(value) / range * 100 + '%';
      track.append(fill);
      row.tabIndex = 0; row.setAttribute('aria-label',`${data.labels[i]}: ${format(value,data.unit)}`);
      row.append(label,track,html('strong','',format(value,data.unit)));
      list.append(row); bindTip(row,container,`${data.labels[i]}: ${format(value,data.unit)}`);
    });
    container.append(list);
  }
  function donut(container, data) {
    const total = data.values.reduce((sum,value) => sum+value,0);
    const layout = html('div','ga-donut-layout'), legend = html('ul','ga-chart-legend');
    const svg = node('svg',{viewBox:'0 0 220 220',role:'img','aria-label':data.title});
    const radius = 79, circumference = 2 * Math.PI * radius;
    svg.append(node('circle',{cx:110,cy:110,r:radius,fill:'none',stroke:'var(--ga-grid)','stroke-width':25}));
    let offset = 0;
    data.values.forEach((value,i) => {
      const color = colors[i % colors.length], percent = value / total * 100;
      const label = `${data.labels[i]}: ${number.format(value)} (${percent.toFixed(1)}%)`;
      if (value > 0) {
        const arc = node('circle',{cx:110,cy:110,r:radius,fill:'none',stroke:color,'stroke-width':25,
          'stroke-dasharray':`${value/total*circumference} ${circumference}`, 'stroke-dashoffset':-offset,
          transform:'rotate(-90 110 110)',tabindex:0,'aria-label':label});
        arc.append(node('title',{},label)); svg.append(arc); bindTip(arc,container,label);
        offset += value/total*circumference;
      }
      const item = html('li',''), dot = html('i',''); dot.style.background = color; dot.setAttribute('aria-hidden','true');
      item.append(dot,html('span','',data.labels[i]),html('strong','',number.format(value))); legend.append(item);
    });
    svg.append(node('text',{x:110,y:110,'text-anchor':'middle',class:'ga-donut-total'},compact.format(total)));
    svg.append(node('text',{x:110,y:130,'text-anchor':'middle',class:'ga-donut-caption'},'TOTAL'));
    layout.append(svg,legend); container.append(layout);
  }
  document.querySelectorAll('[data-analytics-chart]').forEach(container => {
    try {
      const data = JSON.parse(document.getElementById(container.dataset.analyticsChart).textContent);
      container.replaceChildren();
      const tip = html('div','ga-chart-tooltip'); tip.hidden=true; tip.setAttribute('role','tooltip'); container.append(tip);
      if (!data.values.length || data.values.every(value => value === 0)) {
        // Keep a zero sales baseline and zero-stage funnel readable.
        if (data.type === 'line') line(container,data);
        else if (data.type === 'bar' && data.values.length) bars(container,data);
        container.append(html('p',data.type === 'donut' || !data.values.length ? 'ga-chart-empty' : 'ga-method','No activity for this selection. Try a different period.'));
      } else if (data.type === 'line') line(container,data);
      else if (data.type === 'bar') bars(container,data);
      else donut(container,data);
    } catch (_) { container.append(html('p','ga-chart-fallback','Chart unavailable. Use the figures below.')); }
  });
  const period = document.querySelector('#id_period');
  const updateDates = () => document.querySelectorAll('[data-analytics-custom-date]').forEach(field => { field.hidden = period && period.value !== 'custom'; });
  period?.addEventListener('change', updateDates);
  updateDates();
  ['#id_start','#id_end'].forEach(selector => document.querySelector(selector)?.addEventListener('change', () => { if (period) period.value='custom'; }));
  const links = [...document.querySelectorAll('.ga-section-nav a')];
  const sections = [...document.querySelectorAll('.ga-section')];
  let queued = false;
  const updateSection = () => {
    queued = false;
    const current = sections.filter(section => section.getBoundingClientRect().top <= innerHeight * .4).pop() || sections[0];
    links.forEach(link => {
      if (current && link.hash === '#' + current.id) link.setAttribute('aria-current','location');
      else link.removeAttribute('aria-current');
    });
  };
  addEventListener('scroll', () => { if (!queued) { queued=true; requestAnimationFrame(updateSection); } }, {passive:true});
  updateSection();
})();
