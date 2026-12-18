// Shared helpers for the X clips. Each clip page defines CLIP = { duration, render(t) }: render draws the frame at time t
// (seconds) with no transitions or timers, so the recorder can step through frames deterministically.
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const ease = (x) => { x = clamp(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const lerp = (a, b, x) => a + (b - a) * x;
const $ = (s, el = document) => el.querySelector(s);

// Piecewise schedule: steps of equal length; returns {i, local, k} where k eases from the previous state to state i
// during the first `morph` seconds of each step.
function schedule(t, n, step, morph = .6) {
  const i = Math.min(n - 1, Math.floor(t / step)), local = t - i * step;
  return { i, local, k: i === 0 ? 1 : ease(local / morph) };
}

function stepper(el, labels) {
  el.innerHTML = `<span class="play"><i></i></span>` + labels.map((l) => `<span class="pill">${l}</span>`).join("");
  const pills = [...el.querySelectorAll(".pill")];
  return (i) => pills.forEach((p, j) => { p.classList.toggle("on", j === i); p.classList.toggle("done", j < i); });
}

// A pointer that glides between element centres and pulses a ring on arrival (a "click").
function cursor(stage) {
  const c = document.createElement("div");
  c.className = "cursor";
  c.innerHTML = `<span class="ring"></span><svg width="26" height="26" viewBox="0 0 26 26"><path d="M3 2 L3 21 L8 16.5 L11.5 24 L15 22.5 L11.6 15.2 L18 15.2 Z" fill="#15181b" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
  stage.appendChild(c);
  const ring = c.querySelector(".ring");
  const centre = (el) => { const r = el.getBoundingClientRect(), s = stage.getBoundingClientRect(); return [r.left - s.left + r.width * .55, r.top - s.top + r.height * .6]; };
  // move(fromEl, toEl, k, clickAge): k in [0,1] travel progress; clickAge seconds since arrival (<0 = not yet)
  return (fromEl, toEl, k, clickAge = -1) => {
    const a = centre(fromEl), b = centre(toEl), e = ease(k);
    const x = lerp(a[0], b[0], e), y = lerp(a[1], b[1], e) - Math.sin(Math.PI * e) * 30;
    c.style.transform = `translate(${x}px, ${y}px)`;
    const p = clickAge >= 0 && clickAge < .45 ? clickAge / .45 : -1;
    ring.style.opacity = p < 0 ? 0 : (1 - p).toFixed(2);
    ring.style.transform = `scale(${p < 0 ? .4 : .4 + p * 1.1})`;
  };
}

const fmt = (v, d = 0) => v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
