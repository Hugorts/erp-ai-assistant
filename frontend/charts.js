// Charts consume typed numbers only. The table is always a non-visual alternative.
import {button, el, money, svg} from "./shared.js";

const pointText = p => [money(p.value), p.unit].filter(Boolean).join(" ");
const description = p => p.label + ": " + pointText(p);
const months = "янв фев мар апр май июн июл авг сен окт ноя дек".split(" ");
function label(text) {
  const match = /^(\d{4})-(\d\d)(?:-(\d\d))?$/.exec(text);
  if (!match) return text;
  return match[3] ? Number(match[3]) + " " + months[match[2]-1] : months[match[2]-1] + " " + match[1];
}

// Equal distances here mean equal time buckets, not equal row numbers.
function position(p, i) {
  const month = /^(\d{4})-(\d\d)$/.exec(p.label);
  const quarter = /^(\d{4})-Q([1-4])$/.exec(p.label);
  if (month) return 12 * Number(month[1]) + Number(month[2]);
  if (quarter) return 4 * Number(quarter[1]) + Number(quarter[2]);
  if (/^\d{4}-\d\d-\d\d$/.test(p.label)) return Date.parse(p.label);
  return i;
}

function domain(points) {
  const values = points.map(p => p.value);
  const low = Math.min(0, ...values);
  const high = Math.max(0, ...values);
  return [low, high || (low ? 0 : 1)];
}

function bars(points, open) {
  const [min, max] = domain(points);
  const at = v => (v - min) / (max - min) * 100;
  const list = el("div", "bars");
  points.forEach((point, i) => {
    const line = button(null, null, () => open(i), "bar");
    const graphic = svg("svg", {viewBox:"0 0 100 12", preserveAspectRatio:"none", "aria-hidden":true});
    graphic.append(svg("rect", {
      x: at(Math.min(0, point.value)), y: 0, width: Math.abs(at(point.value) - at(0)),
      height: 12, rx: .65, class: point.value < 0 ? "negative" : "fill",
    }));
    if (min < 0) graphic.append(svg("line", {x1: at(0), x2: at(0), y1: 0, y2: 12, class: "zero"}));
    line.append(el("span", "", point.label), graphic, el("b", "", pointText(point)));
    line.setAttribute("aria-label", "Подробнее: " + description(point));
    list.append(line);
  });
  return list;
}

function niceStep(span) {
  const size = 10 ** Math.floor(Math.log10(span / 4));
  return size * [1, 2, 2.5, 5, 10].find(v => v * size >= span / 4);
}

const ticks = new Intl.NumberFormat("ru", {notation:"compact", maximumFractionDigits: 2});

class Timeline extends HTMLElement {
  connectedCallback() {
    this.observer = new ResizeObserver(() => this.draw());
    this.observer.observe(this);
  }
  disconnectedCallback() {
    this.observer.disconnect();
    this.width = 0;
  }
  draw() {
    const width = this.clientWidth;
    if (!width || this.width === width) return;
    this.width = width;
    const points = this.points;
    const [min, max] = domain(points);
    const step = niceStep(max - min);
    const lower = Math.floor(min / step);
    const upper = Math.ceil(max / step);
    const positions = points.map(position);
    const span = positions.at(-1) - positions[0];
    const left = Math.max(40, ticks.format(lower * step).length * 7 + 10, ticks.format(upper * step).length * 7 + 10);
    const right = width - (width > 370 ? 42 : 14);
    const top = 24, bottom = 173;
    const x = i => left + (right-left) * (positions[i]-positions[0]) / span;
    const y = v => bottom - (v / step - lower) / (upper - lower) * (bottom - top);
    const canvas = svg("svg", {viewBox: "0 0 " + width + " 205", role:"group",
      "aria-label":"Динамика (" + points[0].unit + "). Стрелки вправо и влево — выбрать точку, Enter — подробности."});
    canvas.append(svg("text", {x: left-9, y: 10, "text-anchor":"end"}, points[0].unit));
    for (let tick = lower; tick <= upper; tick++) {
      const row = y(tick * step);
      canvas.append(svg("line", {x1: left, x2: right, y1: row, y2: row, class: tick ? "grid" : "zero"}),
        svg("text", {x: left-9, y: row+4, "text-anchor":"end"}, ticks.format(tick * step)));
    }
    const coords = points.map((p, i) => [x(i), y(p.value)]);
    const line = coords.map(pair => pair.join(",")).join(" ");
    canvas.append(svg("polygon",{points:[left+","+y(0),line,right+","+y(0)].join(" "),class:"area"}),
      svg("polyline",{points:line,class:"stroke"}));
    const marker = svg("line", {y1:top,y2:bottom,class:"guide"});
    canvas.append(marker);
    const buttons = [];
    const detail = button(null, null, () => this.open(this.current), "readout");
    const choose = i => {
      this.current = i;
      marker.setAttribute("x1", x(i));
      marker.setAttribute("x2", x(i));
      detail.textContent = description(points[i]) + "  ›";
      buttons.forEach((node, at) => {
        node.classList.toggle("picked", at === i);
        node.setAttribute("tabindex", at === i ? 0 : -1);
      });
    };
    let last = -Infinity;
    points.forEach((p,i) => {
      const [cx, cy] = coords[i];
      if (i === points.length - 1 || (cx - last > 82 && (cx + 86 < right || !i))) {
        const anchor = width < 371 && (i === 0 || i === points.length-1) ? (i ? "end" : "start") : "middle";
        canvas.append(svg("text", {x: cx, y: 197, "text-anchor": anchor}, label(p.label)));
        last = cx;
      }
      const node = svg("g", {class: "point", role:"button", "aria-label":"Подробнее: " + description(p)});
      node.append(svg("circle",{cx, cy, r: points.length > 35 ? 2 : 4}));
      node.append(svg("rect",{x:cx-10, y:cy-12, width:20, height:24, fill:"transparent"}));
      node.onfocus = () => choose(i);
      node.onclick = e => {
        if (e.detail && !canvas.contains(document.activeElement)) {
          const pixel = e.clientX - canvas.getBoundingClientRect().left;
          const near = coords.reduce((best, pair, at) =>
            Math.abs(pair[0]-pixel) < Math.abs(coords[best][0]-pixel) ? at : best, i);
          this.open(near);
        } else this.open(i);
      };
      node.onkeydown = e => {
        const move = {ArrowLeft:-1, ArrowRight:1, Home:-points.length, End:points.length}[e.key];
        if (move) {
          e.preventDefault();
          buttons[Math.max(0, Math.min(points.length - 1, i + move))].focus();
        } else if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          this.open(i);
        }
      };
      canvas.append(node);
      buttons.push(node);
    });
    canvas.onpointermove = event => {
      if (event.pointerType !== "mouse" || canvas.contains(document.activeElement)) return;
      const offset = event.clientX - canvas.getBoundingClientRect().left;
      let nearest = 0;
      for (let i=1; i<points.length; i++) {
        if (Math.abs(x(i)-offset) < Math.abs(x(nearest)-offset)) nearest = i;
      }
      choose(nearest);
    };
    choose(this.current ?? points.length-1);
    this.replaceChildren(canvas, detail);
  }
}
customElements.define("erp-timeline", Timeline);

// A daily aggregate can refer to several detail rows; a combined total refers
// to one of the two measures. Never assume one-to-one binding merely by length.
function pointGroups(data, points) {
  const values = data.analysis.values;
  const matching = test => values.flatMap((row, i) => test(row) ? [i] : []);
  if (data.route === "combined") {
    return points.map(p => {
      const col = data.columns.indexOf(p.label + ", ₽");
      return col < 0 ? [] : matching(row => row[col] != null);
    });
  }
  const date = data.columns.findIndex(c => c === "Дата отгрузки" || c === "Дата заказа");
  if (date >= 0) return points.map(point => matching(row => row[date] === point.label));
  if (values.length !== points.length || !points.every((p,i) => values[i].includes(p.value))) return null;
  return points.map((_,i) => [i]);
}

export function visual(data, open) {
  const analysis = data.analysis;
  const chart = analysis.chart;
  const points = chart?.points;
  if (!points || analysis.truncated || points.length < 2 || points.length > 48) return null;
  if (!points.every(p => Number.isFinite(p.value) && p.unit === points[0].unit)) return null;
  const groups = pointGroups(data, points);
  if (!groups || groups.some(rows => !rows.length)) return null;
  const drill = i => open(groups[i], points[i]);
  if (chart.kind === "bar") return bars(points, drill);
  const positions = points.map(position);
  if (chart.kind !== "line" || !positions.every((p, i) => !i || p > positions[i-1])) return null;
  const target = el("erp-timeline");
  target.points = points;
  target.open = drill;
  return target;
}
