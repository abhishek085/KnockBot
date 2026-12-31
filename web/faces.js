// The bots' faces. The eyes show what a bot is doing.
const NS = "http://www.w3.org/2000/svg";
const BODY = {
  arch: "M12 34a20 20 0 0 1 40 0V58a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4Z",
  square: "M6 32a8 8 0 0 1 8-8H50a8 8 0 0 1 8 8V54a8 8 0 0 1-8 8H14a8 8 0 0 1-8-8Z",
  gable: "M12 24L30 5.500a2.800 2.800 0 0 1 4 0L52 24L57 58a3.500 3.500 0 0 1-3.500 4H10.500a3.500 3.500 0 0 1-3.500-4Z",
  twin: "M10 24H54V40a22 22 0 0 1-44 0Z",
};
const HAT = [
  ["path", { d: "M19.5 8.500C25 2 27-6 30-13.500Q36-18 43-12Q37.500-12.500 38.500-8C39.500-2 41.500 4 44.500 8.500Z", class: "hat" }],
  ["ellipse", { cx: 32, cy: 8.5, rx: 20, ry: 3.6, class: "hat" }],
  ["path", { d: "M22.6 4.200Q32 7 42.200 4.200L43.600 7.400Q32 10.600 20.500 7.400Z", fill: "#ffc42e" }],
  ["path", { d: "M33.5-9L34.900-5.900L38.200-5.500L35.800-3.200L36.400 .1L33.500-1.500L30.600 .1L31.200-3.200L28.800-5.500L32.100-5.900Z", fill: "#ffc42e" }],
];

function svg(tag, attrs, ...kids) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...kids);
  return n;
}

// mood: idle, work, knock or sleep. peek: only the part above a ledge.
export function face(bot, size, mood = "idle", peek = false) {
  const [dx, y] = { work: [3, 21], queue: [3, 21], knock: [0, 17] }[mood] || [1, 19];
  const eyes = [21.5, 42.5].map((x) => svg("circle", { cx: x, cy: 20, r: 11.5, fill: bot.color }));
  if (mood === "sleep") eyes.push(...[21.5, 42.5].map((x) => svg("path", { d: `M${x - 6} 19q6 6 12 0`, class: "lid" })));
  else {
    eyes.push(...[21.5, 42.5].map((x) => svg("circle", { cx: x, cy: 19, r: 9, fill: "#fff" })));
    eyes.push(svg("g", { class: "pupils" }, ...[21.5, 42.5].flatMap((x) => [
      svg("circle", { cx: x + dx, cy: y, r: 5, fill: "#0d0a26" }), svg("circle", { cx: x + dx + 1.9, cy: y - 2, r: 1.7, fill: "#fff" })])));
  }
  const waves = mood === "knock" && !peek ? ["M56 42q3.400 5 0 10", "M8 42q-3.400 5 0 10"].map((d) => svg("path", { d, class: "wave" })) : [];
  return svg("svg", { viewBox: peek ? "0 0 64 38" : "0 0 64 64", width: size, height: peek ? size * 38 / 64 : size, class: "face", "aria-hidden": "true" },
    svg("g", { transform: "translate(6.4 13.6) scale(.8)" }, svg("path", { d: BODY[bot.shape] || BODY.arch, fill: bot.color }), ...eyes, ...waves, ...HAT.map(([t, a]) => svg(t, a))));
}

// The eyes follow the pointer, a little.
export function watchPointer(holder) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  addEventListener("pointermove", (e) => {
    const pupils = holder.querySelector(".pupils");
    if (!pupils || !holder.offsetParent) return;
    const r = holder.getBoundingClientRect(), x = e.clientX - (r.left + r.width / 2), y = e.clientY - (r.top + r.height * 0.45);
    const far = Math.min(1, Math.hypot(x, y) / 260), turn = Math.atan2(y, x);
    pupils.setAttribute("transform", `translate(${(Math.cos(turn) * 3.4 * far - 1).toFixed(2)} ${(Math.sin(turn) * 3.4 * far).toFixed(2)})`);
  }, { passive: true });
}
