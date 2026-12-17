"use strict";

// Project a rippling ribbon onto the canvas. Draw the mesh in batches and
// move a few highlights along the same curves without animating DOM nodes.
function startWave(canvas) {
  const pen = canvas?.getContext("2d");
  if (!pen) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let visible = true, frame = 0, last = 0, phase = 0;
  let width, height, ink, glow;
  let cursor = 0, offset = 0;
  const tau = 2 * Math.PI;
  const bands = 48;
  const columns = 192;
  const coords = new Float32Array((bands + 1) * (columns + 1));

  function resize() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    if (!width || !height) return;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    ink = pen.createLinearGradient(0, 0, width, 0);
    ink.addColorStop(0, "#1ac78000");
    ink.addColorStop(.15, "#18ffaf");
    ink.addColorStop(.39, "#56ff61");
    ink.addColorStop(.54, "#b0ff66");
    ink.addColorStop(.72, "#20ff9c");
    ink.addColorStop(.87, "#20fbd9");
    ink.addColorStop(1, "#15dfdf00");
    glow = pen.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, height * .68);
    glow.addColorStop(0, "#44fe7417");
    glow.addColorStop(1, "#47fc9100");
    draw();
  }

  function draw() {
    if (!width || !height) return;
    pen.clearRect(0, 0, width, height);
    pen.globalAlpha = 1;
    pen.fillStyle = glow;
    pen.fillRect(0, 0, width, height);
    const dx = width / columns;
    const step = columns + 1;
    const t = phase;
    for (let k = 0; k <= columns; k++) {
      const x = k / columns - .5;
      const envelope = Math.exp(-10 * x * x);
      const angle = x * tau * 1.87 + t * .51 + offset * .6;
      const ridge = .52 + envelope * (.21 * Math.sin(angle) + .07 * Math.sin(x * 22 - t * .8));
      const span = (.08 + .115 * envelope) * Math.cos(x * 11 + t * .38);
      const curl = Math.sin(7 * x - .77 * t) * .15;
      for (let band = 0; band <= bands; band++) {
        const z = band / bands - .5;
        const twist = z * span * 1.8 + (1 - 4 * z * z) * curl;
        coords[band * step + k] = height * (ridge + twist +
          .044 * Math.sin(17 * x + z * 4.8 - t * .95));
      }
    }

    pen.globalCompositeOperation = "lighter";
    pen.strokeStyle = pen.fillStyle = ink;
    for (let band = 0; band <= bands; band++) {
      const base = band * step;
      pen.beginPath();
      for (let i = 0; i <= columns; i++) pen.lineTo(i * dx, coords[base + i]);
      const strength = .5 + .5 * Math.cos(band * .25 + t * 1.2);
      pen.lineWidth = band % 12 === 0 ? 1.15 : .68;
      pen.globalAlpha = band % 12 === 0 ? .62 : .09 + .23 * strength;
      pen.stroke();
      if (band % 6 === 0) {
        pen.lineWidth = 9;
        pen.globalAlpha = .025;
        pen.stroke();
      }
    }
    // Subtle stippling makes the depth of the folds visible.
    pen.globalAlpha = .38;
    for (let band = 0; band <= bands; band += 2) {
      const base = band * step;
      for (let i = 0; i < columns; i += 2) {
        pen.fillRect(i * dx, coords[base + i], 1.1, 1.1);
      }
    }
    for (let i = 0; i < 55; i++) {
      const u = (i * .618034 + t * (.037 + (i % 7) * .006)) % 1;
      const k = u * columns;
      const index = Math.floor(k);
      const start = (i * 13 % bands) * step + index;
      const y = coords[start] + (coords[start + 1] - coords[start]) * (k - index);
      const r = i % 6 ? 1 : 1.85;
      pen.globalAlpha = .65;
      pen.beginPath();
      pen.arc(u * width, y, r, 0, tau);
      pen.fill();
      pen.globalAlpha = .07;
      pen.beginPath();
      pen.arc(u * width, y, r * 3.5, 0, tau);
      pen.fill();
    }
    pen.globalCompositeOperation = "source-over";
    pen.globalAlpha = 1;
  }

  function tick(now) {
    if (now - last >= 32) {
      phase += last ? Math.min(now - last, 64) / 1000 : 0;
      last = now;
      offset += (cursor - offset) * .08;
      draw();
    }
    frame = requestAnimationFrame(tick);
  }

  function sync() {
    cancelAnimationFrame(frame);
    last = 0;
    if (reduced.matches) {
      phase = offset = 0;
      draw();
    } else if (visible && !document.hidden) frame = requestAnimationFrame(tick);
  }

  function steer(event) {
    if (!reduced.matches) cursor = event.clientX / window.innerWidth * 2 - 1;
  }

  const size = new ResizeObserver(resize);
  const intersection = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  });
  size.observe(canvas);
  intersection.observe(canvas);
  reduced.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  document.addEventListener("pointermove", steer, {passive: true});
  resize();
  sync();
  return () => {
    cancelAnimationFrame(frame);
    visible = false;
    size.disconnect();
    intersection.disconnect();
    document.removeEventListener("pointermove", steer);
    reduced.removeEventListener("change", sync);
    document.removeEventListener("visibilitychange", sync);
  };
}
