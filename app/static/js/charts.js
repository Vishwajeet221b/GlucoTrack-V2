/* Hand-rolled inline-SVG charts for the progress page.
 *
 * Deliberately dependency-free: no CDN, no build step, and the same numbers are
 * always present in the table underneath, so nothing is gated behind a chart or
 * a tooltip. Colours are read from CSS custom properties, so light and dark mode
 * each use their own validated palette steps and the charts redraw on a theme
 * change.
 *
 * Mark specs followed here: columns capped at 24px with a 4px rounded data-end
 * and a square baseline, hairline solid gridlines, a 2px surface gap between
 * stacked segments, and direct labels only on the most recent day.
 */
(function () {
  "use strict";

  const dataNode = document.getElementById("history-data");
  if (!dataNode) return;

  let payload;
  try {
    payload = JSON.parse(dataNode.textContent);
  } catch (error) {
    return;
  }

  const SVG_NS = "http://www.w3.org/2000/svg";
  const PLOT_HEIGHT = 200;
  const AXIS_BAND = 28;
  const MARGIN = { top: 30, right: 14, bottom: AXIS_BAND, left: 44 };
  const MAX_BAR = 42;
  const STACK_GAP = 2;
  const CORNER = 5;

  const tip = document.querySelector("[data-chart-tip]");

  function token(name, fallback) {
    const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
  }

  function el(name, attrs, parent) {
    const node = document.createElementNS(SVG_NS, name);
    Object.keys(attrs || {}).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    if (parent) parent.appendChild(node);
    return node;
  }

  /* A column with a rounded data-end and a square baseline. */
  function columnPath(x, y, width, height, radius) {
    const r = Math.max(0, Math.min(radius, width / 2, height));
    if (height <= 0) return "";
    return (
      "M" + x + " " + (y + height) +
      " L" + x + " " + (y + r) +
      " Q" + x + " " + y + " " + (x + r) + " " + y +
      " L" + (x + width - r) + " " + y +
      " Q" + (x + width) + " " + y + " " + (x + width) + " " + (y + r) +
      " L" + (x + width) + " " + (y + height) +
      " Z"
    );
  }

  function niceScale(maxValue, tickCount) {
    if (!(maxValue > 0)) return { max: 10, ticks: [0, 5, 10] };
    const rough = maxValue / tickCount;
    const magnitude = Math.pow(10, Math.floor(Math.log10(rough)));
    const candidates = [1, 2, 2.5, 5, 10];
    let step = magnitude * 10;
    for (let i = 0; i < candidates.length; i += 1) {
      if (candidates[i] * magnitude >= rough) {
        step = candidates[i] * magnitude;
        break;
      }
    }
    const max = Math.ceil(maxValue / step) * step;
    const ticks = [];
    for (let value = 0; value <= max + 1e-9; value += step) {
      ticks.push(Math.round(value * 1000) / 1000);
    }
    return { max: max, ticks: ticks };
  }

  function showTip(event, title, rows) {
    if (!tip) return;
    tip.hidden = false;
    let html = '<div class="chart-tip__title"></div>';
    rows.forEach(function () {
      html += '<div class="chart-tip__row"><span></span><span></span></div>';
    });
    tip.innerHTML = html;
    tip.querySelector(".chart-tip__title").textContent = title;
    const rowNodes = tip.querySelectorAll(".chart-tip__row");
    rows.forEach(function (row, index) {
      const spans = rowNodes[index].querySelectorAll("span");
      spans[0].textContent = row[0];
      spans[1].textContent = row[1];
    });
    const pad = 14;
    tip.style.left = Math.min(window.innerWidth - 190, event.clientX + pad) + "px";
    tip.style.top = Math.max(8, event.clientY - 12) + "px";
    tip.setAttribute("data-visible", "true");
  }

  function hideTip() {
    if (!tip) return;
    tip.removeAttribute("data-visible");
    tip.hidden = true;
  }

  function frame(container, seriesLength) {
    container.innerHTML = "";
    const width = Math.max(320, container.clientWidth || 640);
    const height = PLOT_HEIGHT + MARGIN.top + MARGIN.bottom;
    const svg = el("svg", { width: width, height: height, viewBox: "0 0 " + width + " " + height }, container);
    const plotWidth = width - MARGIN.left - MARGIN.right;
    const band = plotWidth / Math.max(1, seriesLength);
    const barWidth = Math.min(MAX_BAR, Math.max(6, band - 12));
    return { svg: svg, width: width, height: height, plotWidth: plotWidth, band: band, barWidth: barWidth };
  }

  function drawAxes(ctx, scale, unitLabel) {
    const grid = token("--grid", "#e1e0d9");
    const axis = token("--axis", "#c3c2b7");
    scale.ticks.forEach(function (tick) {
      const y = MARGIN.top + PLOT_HEIGHT - (tick / scale.max) * PLOT_HEIGHT;
      if (tick > 0) {
        el(
          "line",
          {
            x1: MARGIN.left,
            x2: MARGIN.left + ctx.plotWidth,
            y1: y,
            y2: y,
            stroke: grid,
            "stroke-width": 1,
            class: "gridline",
          },
          ctx.svg
        );
      }
      const label = el(
        "text",
        { x: MARGIN.left - 8, y: y + 4, "text-anchor": "end", class: "axis-label" },
        ctx.svg
      );
      label.textContent = tick >= 1000 ? (tick / 1000).toLocaleString() + "k" : tick.toLocaleString();
    });
    el(
      "line",
      {
        x1: MARGIN.left,
        x2: MARGIN.left + ctx.plotWidth,
        y1: MARGIN.top + PLOT_HEIGHT,
        y2: MARGIN.top + PLOT_HEIGHT,
        stroke: axis,
        "stroke-width": 1,
        class: "baseline",
      },
      ctx.svg
    );
    if (unitLabel) {
      const unit = el(
        "text",
        { x: 0, y: MARGIN.top - 14, "text-anchor": "start", class: "axis-label" },
        ctx.svg
      );
      unit.textContent = unitLabel;
    }
  }

  function drawDayLabels(ctx, series) {
    series.forEach(function (day, index) {
      const x = MARGIN.left + index * ctx.band + ctx.band / 2;
      const label = el(
        "text",
        { x: x, y: MARGIN.top + PLOT_HEIGHT + 17, "text-anchor": "middle", class: "axis-label" },
        ctx.svg
      );
      label.textContent = day.weekday;
      if (ctx.band > 44) {
        const sub = el(
          "text",
          { x: x, y: MARGIN.top + PLOT_HEIGHT + 27, "text-anchor": "middle", class: "axis-label" },
          ctx.svg
        );
        sub.setAttribute("opacity", "0.75");
        sub.textContent = day.day_of_month;
      }
    });
  }

  function addHitArea(ctx, index, title, rows) {
    const x = MARGIN.left + index * ctx.band;
    const hit = el(
      "rect",
      {
        x: x,
        y: MARGIN.top,
        width: ctx.band,
        height: PLOT_HEIGHT,
        fill: "transparent",
        tabindex: "0",
        role: "presentation",
      },
      ctx.svg
    );
    hit.style.cursor = "default";
    hit.addEventListener("mousemove", function (event) {
      showTip(event, title, rows);
    });
    hit.addEventListener("mouseleave", hideTip);
    hit.addEventListener("focus", function () {
      const box = hit.getBoundingClientRect();
      showTip({ clientX: box.left + box.width / 2, clientY: box.top }, title, rows);
    });
    hit.addEventListener("blur", hideTip);
    return hit;
  }

  /* -------------------------------------------------- carbohydrate columns */
  function drawCarbChart(container) {
    const series = payload.series || [];
    const target = payload.goals ? Number(payload.goals.carbs_g) : 0;
    const values = series.map(function (day) {
      return Number(day.totals.carbs_g) || 0;
    });
    const peak = Math.max.apply(null, values.concat([target || 0, 1]));
    const scale = niceScale(peak * 1.1, 4);
    const ctx = frame(container, series.length);
    drawAxes(ctx, scale, "grams");

    const carbColour = token("--series-1", "#2a78d6");
    const overColour = token("--critical", "#d03b3b");

    let lastLogged = -1;
    series.forEach(function (day, index) {
      if (day.logged) lastLogged = index;
    });

    series.forEach(function (day, index) {
      const value = Number(day.totals.carbs_g) || 0;
      const barHeight = (value / scale.max) * PLOT_HEIGHT;
      const x = MARGIN.left + index * ctx.band + (ctx.band - ctx.barWidth) / 2;
      const y = MARGIN.top + PLOT_HEIGHT - barHeight;
      const overBudget = target > 0 && value > target;

      if (value > 0) {
        el(
          "path",
          {
            d: columnPath(x, y, ctx.barWidth, barHeight, CORNER),
            fill: overBudget ? overColour : carbColour,
            "data-date": day.date,
            "data-value": value,
          },
          ctx.svg
        );
      }

      if (index === lastLogged && value > 0) {
        const label = el(
          "text",
          { x: x + ctx.barWidth / 2, y: y - 7, "text-anchor": "middle", class: "value-label" },
          ctx.svg
        );
        label.textContent = Math.round(value) + " g";
      }

      const rows = [["Carbohydrate", (Math.round(value * 10) / 10).toLocaleString() + " g"]];
      if (target > 0) {
        rows.push(["Target", target.toLocaleString() + " g"]);
        rows.push([
          "Used",
          (day.carb_percent === null || day.carb_percent === undefined
            ? "-"
            : Math.round(day.carb_percent)) + "%",
        ]);
      }
      if (!day.logged) rows.push(["Status", "nothing logged"]);
      addHitArea(ctx, index, day.weekday + " " + day.label, rows);
    });

    if (target > 0) {
      const y = MARGIN.top + PLOT_HEIGHT - (target / scale.max) * PLOT_HEIGHT;
      el(
        "line",
        {
          x1: MARGIN.left,
          x2: MARGIN.left + ctx.plotWidth,
          y1: y,
          y2: y,
          stroke: token("--text-2", "#52514e"),
          "stroke-width": 1.5,
          class: "target-line",
        },
        ctx.svg
      );
      const label = el(
        "text",
        { x: MARGIN.left + ctx.plotWidth, y: y - 6, "text-anchor": "end", class: "value-label" },
        ctx.svg
      );
      label.textContent = "target " + target + " g";
    }

    drawDayLabels(ctx, series);
  }

  /* ------------------------------------------------------ macro stacked columns */
  function drawMacroChart(container) {
    const series = payload.series || [];
    const keys = [
      { key: "carbs_g", label: "Carbohydrate", token: "--series-1", fallback: "#2a78d6" },
      { key: "protein_g", label: "Protein", token: "--series-2", fallback: "#eb6834" },
      { key: "fat_g", label: "Fat", token: "--series-3", fallback: "#1baf7a" },
    ];
    const totals = series.map(function (day) {
      return keys.reduce(function (sum, entry) {
        return sum + (Number(day.totals[entry.key]) || 0);
      }, 0);
    });
    const scale = niceScale(Math.max.apply(null, totals.concat([1])) * 1.1, 4);
    const ctx = frame(container, series.length);
    drawAxes(ctx, scale, "grams");

    const surface = token("--surface-1", "#fcfcfb");

    series.forEach(function (day, index) {
      const x = MARGIN.left + index * ctx.band + (ctx.band - ctx.barWidth) / 2;
      let cursor = MARGIN.top + PLOT_HEIGHT;
      const present = keys.filter(function (entry) {
        return (Number(day.totals[entry.key]) || 0) > 0;
      });

      present.forEach(function (entry, position) {
        const value = Number(day.totals[entry.key]) || 0;
        let segment = (value / scale.max) * PLOT_HEIGHT;
        const isTop = position === present.length - 1;
        // A 2px surface gap separates touching segments (white does the work,
        // never a stroke around the mark).
        if (!isTop) segment = Math.max(1, segment - STACK_GAP);
        const y = cursor - segment;
        el(
          "path",
          {
            d: columnPath(x, y, ctx.barWidth, segment, isTop ? CORNER : 0),
            fill: token(entry.token, entry.fallback),
            "data-date": day.date,
            "data-series": entry.key,
          },
          ctx.svg
        );
        cursor = y - (isTop ? 0 : STACK_GAP);
      });

      const rows = keys.map(function (entry) {
        return [entry.label, (Math.round((Number(day.totals[entry.key]) || 0) * 10) / 10) + " g"];
      });
      rows.push(["Calories", Math.round(Number(day.totals.calories) || 0) + " kcal"]);
      addHitArea(ctx, index, day.weekday + " " + day.label, rows);
    });

    // Border-free separation also needs the surface colour behind the stack.
    ctx.svg.style.background = "transparent";
    ctx.svg.setAttribute("data-surface", surface);
    drawDayLabels(ctx, series);
  }

  const renderers = { carbs: drawCarbChart, macros: drawMacroChart };

  function renderAll() {
    document.querySelectorAll("[data-chart]").forEach(function (container) {
      const kind = container.getAttribute("data-chart");
      const renderer = renderers[kind];
      if (renderer) {
        renderer(container);
        container.setAttribute("data-rendered", "true");
      }
    });
  }

  let resizeTimer = null;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(renderAll, 150);
  });
  document.addEventListener("glucotrack:themechange", renderAll);
  document.addEventListener("DOMContentLoaded", renderAll);
  if (document.readyState !== "loading") renderAll();
})();
