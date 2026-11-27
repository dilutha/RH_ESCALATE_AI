#!/usr/bin/env node
/*
 * RH-ESCALATE AI - report generator (PBIR).
 *
 * Writes the six report pages, the custom theme and report.json registration into
 * powerbi/RH_ESCALATE_AI/RH_ESCALATE_AI.Report. Every visual binds to tables / measures defined
 * by build_model.js. IDs are deterministic so regenerating gives clean git diffs.
 *
 *   node powerbi/tools/build_report.js
 *   powerbi-report-author validate powerbi/RH_ESCALATE_AI/RH_ESCALATE_AI.Report
 */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const REPORT = path.resolve(__dirname, '..', 'RH_ESCALATE_AI', 'RH_ESCALATE_AI.Report');
const DEF = path.join(REPORT, 'definition');
const PAGES = path.join(DEF, 'pages');
// Schema versions match the newest ones recognised by the installed Power BI Desktop
// (2.146, Aug 2025): page 2.0.0, pagesMetadata 1.0.0, report 3.0.0, visualContainer 2.2.0.
// Desktop upgrades them in place on save; do not bump them by hand.
const SCHEMA = {
  page: 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json',
  pages: 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json',
  visual: 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.2.0/schema.json',
  report: 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.0.0/schema.json',
};
const THEME_NAME = 'RHEscalateHealthcare';
const THEME_VERSION = 'c7d41e02';

// ---------------------------------------------------------------- design tokens
const C = {
  navy: '#1F3A5F', navyDark: '#152A45', ink: '#1F2A37', muted: '#5C6B7A', canvas: '#F3F5F8',
  white: '#FFFFFF', border: '#DDE3EA', green: '#2E7D32', amber: '#F2A900', amberText: '#B07D00',
  red: '#C62828', orange: '#E07B00', orangeBg: '#FFF4E5', infoBg: '#E8EEF5', blue: '#4A7BB7', grey: '#8A99AB',
};
const W = 1280, H = 744, M = 16, G = 12; // 744 = 720 + footer strip

// ---------------------------------------------------------------- expression helpers
const hash = (s, n = 20) => crypto.createHash('md5').update(s).digest('hex').slice(0, n);
const L = (v) => ({ expr: { Literal: { Value: v } } });
const str = (s) => L(`'${String(s).replace(/'/g, "''")}'`);
const num = (n) => L(`${n}D`);
const int = (n) => L(`${n}L`);
const bool = (b) => L(b ? 'true' : 'false');
const color = (hex) => ({ solid: { color: str(hex) } });
const colorMeasure = (m) => ({ solid: { color: { expr: measureExpr(m) } } });

const parse = (ref) => {
  const i = ref.indexOf('.');
  return [ref.slice(0, i), ref.slice(i + 1)];
};
function measureExpr(ref) {
  const [e, p] = parse(ref);
  return { Measure: { Expression: { SourceRef: { Entity: e } }, Property: p } };
}
function columnExpr(ref) {
  const [e, p] = parse(ref);
  return { Column: { Expression: { SourceRef: { Entity: e } }, Property: p } };
}
// Field reference: "m:_Measures.Name" or "c:Table.Column"
function field(f) {
  const kind = f.slice(0, 2);
  const ref = f.slice(2);
  return kind === 'm:' ? measureExpr(ref) : columnExpr(ref);
}
const queryRef = (f) => f.slice(2);
const proj = (f, displayName) => {
  const p = { field: field(f), queryRef: queryRef(f), nativeQueryRef: parse(queryRef(f))[1] };
  if (displayName) p.displayName = displayName;
  return p;
};
const role = (fields) => ({ projections: fields.map((f) => (Array.isArray(f) ? proj(f[0], f[1]) : proj(f))) });

let filterSeq = 0;
function catFilter(colRef, literals) {
  const [entity, prop] = parse(colRef);
  filterSeq += 1;
  return {
    name: 'Filter' + hash(`${filterSeq}:${colRef}:${literals.join('|')}`, 24),
    field: columnExpr(colRef),
    type: 'Categorical',
    filter: {
      Version: 2,
      From: [{ Name: 's', Entity: entity, Type: 0 }],
      Where: [{
        Condition: {
          In: {
            Expressions: [{ Column: { Expression: { SourceRef: { Source: 's' } }, Property: prop } }],
            Values: literals.map((v) => [{ Literal: { Value: v } }]),
          },
        },
      }],
    },
    howCreated: 'User',
  };
}
const q = (s) => `'${s}'`;
function topNFilter(colRef, aggColRef, fn, n) {
  const [entity, prop] = parse(colRef);
  const [aEntity, aProp] = parse(aggColRef);
  filterSeq += 1;
  return {
    name: 'Filter' + hash(`${filterSeq}:topn:${colRef}:${aggColRef}:${n}`, 24),
    field: columnExpr(colRef),
    type: 'TopN',
    filter: {
      Version: 2,
      From: [
        { Name: 'subquery', Type: 2, Expression: { Subquery: { Query: {
          Version: 2,
          From: [{ Name: 'f', Entity: entity, Type: 0 }],
          Select: [{ Column: { Expression: { SourceRef: { Source: 'f' } }, Property: prop }, Name: 'field' }],
          OrderBy: [{ Direction: 2, Expression: { Aggregation: { Expression: { Column: { Expression: { SourceRef: { Source: 'f' } }, Property: aProp } }, Function: fn } } }],
          Top: n,
        } } } },
        { Name: 't', Entity: entity, Type: 0 },
      ],
      Where: [{ Condition: { In: {
        Expressions: [{ Column: { Expression: { SourceRef: { Source: 't' } }, Property: prop } }],
        Table: { SourceRef: { Source: 'subquery' } },
      } } }],
    },
    howCreated: 'User',
  };
}

// ---------------------------------------------------------------- container helpers
const pad = (t, r = t, b = t, l = r) => [{ properties: { top: num(t), right: num(r), bottom: num(b), left: num(l) } }];
function chrome({ title, titleColor = C.navy, bg = C.white, border = true, padding = 8, subtitle } = {}) {
  const vco = {
    background: [{ properties: { show: bool(bg !== null), color: color(bg || C.white), transparency: num(0) } }],
    border: [{ properties: { show: bool(border), color: color(C.border), radius: num(6), width: num(1) } }],
    dropShadow: [{ properties: { show: bool(false) } }],
    padding: pad(padding),
    visualHeader: [{ properties: { show: bool(false) } }],
    title: [{
      properties: title
        ? { show: bool(true), text: str(title), fontColor: color(titleColor), fontSize: num(11), bold: bool(true), fontFamily: str('Segoe UI Semibold') }
        : { show: bool(false) },
    }],
  };
  vco.subTitle = [{ properties: subtitle
    ? { show: bool(true), text: str(subtitle), fontColor: color(C.muted), fontSize: num(9), titleWrap: bool(true) }
    : { show: bool(false) } }];
  return vco;
}

class Page {
  constructor(key, displayName) {
    this.key = key;
    this.name = hash('page:' + key);
    this.displayName = displayName;
    this.visuals = [];
    this.z = 0;
    this.interactions = [];
  }
  /** Stop `source` from filtering each target (e.g. a slicer that must not filter comparison charts). */
  noFilter(source, targets) {
    targets.forEach((t) => this.interactions.push({ source: source.name, target: t.name, type: 'NoFilter' }));
  }
  add(key, pos, visual, extra = {}) {
    this.z += 1000;
    const v = {
      $schema: SCHEMA.visual,
      name: hash(this.key + ':' + key),
      position: { x: pos[0], y: pos[1], z: this.z, height: pos[3], width: pos[2], tabOrder: this.z },
      visual,
      ...extra,
    };
    this.visuals.push(v);
    return v;
  }
}

// ---------------------------------------------------------------- visual builders
function shape(page, key, pos, fill, outline = null) {
  return page.add(key, pos, {
    visualType: 'shape',
    objects: {
      shape: [{ properties: { tileShape: str('rectangle'), roundEdge: int(outline ? 6 : 0) } }],
      fill: [{ properties: { fillColor: color(fill), transparency: num(0) }, selector: { id: 'default' } }],
      outline: [{ properties: outline ? { show: bool(true), lineColor: color(outline), weight: num(1) } : { show: bool(false) }, selector: { id: 'default' } }],
    },
    visualContainerObjects: {
      background: [{ properties: { show: bool(false) } }],
      border: [{ properties: { show: bool(false) } }],
      padding: pad(0),
      visualHeader: [{ properties: { show: bool(false) } }],
      title: [{ properties: { show: bool(false) } }],
    },
  }, { howCreated: 'InsertVisualButton' });
}

function textbox(page, key, pos, paragraphs, { bg = null, border = false, padding = 0 } = {}) {
  const paras = paragraphs.map((p) => {
    const runs = (Array.isArray(p.runs) ? p.runs : [p]).map((r) => ({
      value: r.text,
      textStyle: {
        fontFamily: r.font || 'Segoe UI',
        fontSize: `${r.size || 10}pt`,
        color: r.color || C.ink,
        ...(r.bold ? { fontWeight: 'bold' } : {}),
      },
    }));
    return { textRuns: runs, horizontalTextAlignment: p.align || 'left' };
  });
  return page.add(key, pos, {
    visualType: 'textbox',
    objects: { general: [{ properties: { paragraphs: paras } }] },
    visualContainerObjects: {
      background: [{ properties: bg ? { show: bool(true), color: color(bg), transparency: num(0) } : { show: bool(false) } }],
      border: [{ properties: border ? { show: bool(true), color: color(border), radius: num(6), width: num(1) } : { show: bool(false) } }],
      padding: pad(padding),
      visualHeader: [{ properties: { show: bool(false) } }],
      title: [{ properties: { show: bool(false) } }],
    },
  });
}

/** Single-measure card. */
function card(page, key, pos, measure, o = {}) {
  // A string label becomes the field's display name (the card shows it above the value).
  const name = o.name || (typeof o.label === 'string' ? o.label : null);
  const valueProps = {
    fontSize: num(o.valueSize || 20),
    fontFamily: str(o.valueFont || 'Segoe UI Semibold'),
    fontColor: o.valueColorMeasure ? colorMeasure(o.valueColorMeasure) : color(o.valueColor || C.navy),
    horizontalAlignment: str(o.align || 'left'),
  };
  if (o.wrap) valueProps.textWrap = bool(true);
  const objects = {
    value: [{ properties: valueProps, selector: { id: 'default' } }],
    label: [{
      properties: o.label === false
        ? { show: bool(false) }
        : { show: bool(true), fontSize: num(o.labelSize || 9), fontColor: color(C.muted), position: str('aboveValue'), textWrap: bool(true) },
      selector: { id: 'default' },
    }],
    padding: [{ properties: { paddingIndividual: bool(false), paddingUniform: num(o.inner ?? 4) }, selector: { id: 'default' } }],
    layout: [{ properties: { paddingUniform: num(0) }, selector: { id: 'default' } }],
    // The card's inner tile defaults to a white rounded rectangle with an outline. On the navy
    // header that tile hid the white period text (the "blank rectangle"); turn it off everywhere.
    outline: [{ properties: { show: bool(false) }, selector: { id: 'default' } }],
    fillCustom: [{ properties: { show: bool(true), fillColor: color(o.bg || C.white), transparency: num(100) }, selector: { id: 'default' } }],
  };
  if (o.accent) {
    objects.accentBar = [{ properties: { show: bool(true), position: str('Left'), color: color(o.accent), width: num(4) }, selector: { id: 'default' } }];
  }
  return page.add(key, pos, {
    visualType: 'cardVisual',
    query: { queryState: { Data: role([name ? [measure, name] : measure]) } },
    objects,
    visualContainerObjects: chrome({ title: o.title, titleColor: o.titleColor, bg: o.bg === undefined ? C.white : o.bg, border: o.border !== false, padding: o.padding ?? 8 }),
  });
}

/** Cartesian chart. series: [{f, color, dashed, y2}] */
function chart(page, key, type, pos, title, { category, legend, series, y2, sort, filters, labels = false, legendPos = 'Top', subtitle, titleColor, valueAxisPct = false }) {
  const qs = { Category: role([category]) };
  const ySeries = series.filter((s) => !s.y2);
  const y2Series = series.filter((s) => s.y2);
  if (ySeries.length) qs.Y = role(ySeries.map((s) => (s.name ? [s.f, s.name] : s.f)));
  if (y2Series.length) qs.Y2 = role(y2Series.map((s) => (s.name ? [s.f, s.name] : s.f)));
  if (legend) qs.Series = role([legend]);
  const objects = {
    legend: [{ properties: { show: bool(series.length > 1 || !!legend), position: str(legendPos), fontSize: num(9) } }],
    categoryAxis: [{ properties: { showAxisTitle: bool(false), fontSize: num(9) } }],
    valueAxis: [{ properties: { showAxisTitle: bool(false), fontSize: num(9) } }],
  };
  if (labels) objects.labels = [{ properties: { show: bool(true), fontSize: num(9) } }];
  if (type === 'barChart') Object.assign(objects.categoryAxis[0].properties, { preferredCategoryWidth: num(14), innerPadding: int(15), fontSize: num(8.5) });
  const multi = series.length > 1;
  const dp = [];
  series.forEach((s) => {
    if (!s.color) return;
    if (multi) dp.push({ properties: { fill: color(s.color) }, selector: { metadata: queryRef(s.f) } });
    else dp.push({ properties: { defaultColor: color(s.color) } });
  });
  if (dp.length) objects.dataPoint = dp;
  const dashed = series.filter((s) => s.dashed);
  if (type === 'lineChart' || type === 'lineClusteredColumnComboChart') {
    const ls = [];
    series.forEach((s) => {
      if (type === 'lineClusteredColumnComboChart' && !s.y2) return;
      ls.push({
        properties: { strokeWidth: num(s.dashed ? 1.5 : 2), lineStyle: str(s.dashed ? 'dashed' : 'solid') },
        selector: { metadata: queryRef(s.f) },
      });
    });
    if (ls.length) objects.lineStyles = ls;
  }
  const visual = {
    visualType: type,
    query: { queryState: qs },
    objects,
    visualContainerObjects: chrome({ title, subtitle, titleColor }),
  };
  if (sort) visual.query.sortDefinition = { sort: [{ field: field(sort[0]), direction: sort[1] }], isDefaultSort: false };
  return page.add(key, pos, visual, filters ? { filterConfig: { filters } } : {});
}

function table(page, key, pos, title, cols, { sort, filters, colorMeasureFor, titleColor, fontSize = 9, widths } = {}) {
  const hdr = { fontColor: color(C.white), backColor: color(C.navy), bold: bool(true), fontSize: num(fontSize), wordWrap: bool(true) };
  if (widths) { hdr.autoSizeColumnWidth = bool(false); hdr.columnAdjustment = str('fixedWidth'); }
  const objects = {
    columnHeaders: [{ properties: hdr }],
    total: [{ properties: { totals: bool(false) } }],
    values: [{ properties: { fontSize: num(fontSize), fontColor: color(C.ink), backColorPrimary: color(C.white), backColorSecondary: color('#F7F9FB'), wordWrap: bool(true) } }],
    grid: [{ properties: { gridHorizontal: bool(true), gridHorizontalColor: color(C.border), rowPadding: num(3) } }],
  };
  if (widths) {
    // Fixed widths (sum kept below the visual width) so tables never scroll sideways.
    objects.columnWidth = cols.map((c, i) => ({ properties: { value: num(widths[i]) }, selector: { metadata: queryRef(Array.isArray(c) ? c[0] : c) } }));
  }
  if (colorMeasureFor) {
    objects.values.push({
      properties: { fontColor: colorMeasure(colorMeasureFor[1]) },
      selector: { data: [{ dataViewWildcard: { matchingOption: 1 } }], metadata: queryRef(colorMeasureFor[0]) },
    });
  }
  const visual = {
    visualType: 'tableEx',
    query: { queryState: { Values: role(cols) } },
    objects,
    visualContainerObjects: chrome({ title, titleColor }),
  };
  if (sort) visual.query.sortDefinition = { sort: [{ field: field(sort[0]), direction: sort[1] }], isDefaultSort: false };
  return page.add(key, pos, visual, filters ? { filterConfig: { filters } } : {});
}

function matrix(page, key, pos, title, { rows, columns, values, filters, titleColor }) {
  const qs = { Rows: role(rows), Values: role(values) };
  if (columns) qs.Columns = role(columns);
  const visual = {
    visualType: 'pivotTable',
    query: { queryState: qs },
    objects: {
      columnHeaders: [{ properties: { fontColor: color(C.white), backColor: color(C.navy), bold: bool(true), fontSize: num(9) } }],
      rowHeaders: [{ properties: { fontColor: color(C.navy), bold: bool(true), fontSize: num(9) } }],
      values: [{ properties: { fontSize: num(10), fontColor: color(C.ink) } }],
      subTotals: [{ properties: { rowSubtotals: bool(false), columnSubtotals: bool(false) } }],
    },
    visualContainerObjects: chrome({ title, titleColor }),
  };
  return page.add(key, pos, visual, filters ? { filterConfig: { filters } } : {});
}

function slicer(page, key, pos, col, header, mode = 'Dropdown', { single = false, preselect } = {}) {
  const objects = {
    data: [{ properties: { mode: str(mode) } }],
    header: [{ properties: { show: bool(true), text: str(header), fontColor: color(C.navy), textSize: num(9.5) } }],
  };
  if (single) objects.selection = [{ properties: { singleSelect: bool(true), strictSingleSelect: bool(true) } }];
  if (preselect) {
    const [entity, prop] = parse(col.slice(2));
    objects.general = [{ properties: { filter: { filter: {
      Version: 2,
      From: [{ Name: 's', Entity: entity, Type: 0 }],
      Where: [{ Condition: { In: {
        Expressions: [{ Column: { Expression: { SourceRef: { Source: 's' } }, Property: prop } }],
        Values: [[{ Literal: { Value: `'${preselect}'` } }]],
      } } }],
    } } } }];
  }
  return page.add(key, pos, {
    visualType: 'slicer',
    query: { queryState: { Values: role([col]) } },
    objects,
    visualContainerObjects: {
      background: [{ properties: { show: bool(true), color: color(C.white), transparency: num(0) } }],
      border: [{ properties: { show: bool(true), color: color(C.border), radius: num(6), width: num(1) } }],
      padding: pad(6),
      visualHeader: [{ properties: { show: bool(false) } }],
      title: [{ properties: { show: bool(false) } }],
    },
  });
}

function scatter(page, key, pos, title, { x, y, details, subtitle }) {
  return page.add(key, pos, {
    visualType: 'scatterChart',
    query: { queryState: { Category: role([details]), X: role([x]), Y: role([y]) } },
    objects: {
      dataPoint: [{ properties: { defaultColor: color(C.navy) } }],
      categoryAxis: [{ properties: { showAxisTitle: bool(true), fontSize: num(9) } }],
      valueAxis: [{ properties: { showAxisTitle: bool(true), fontSize: num(9) } }],
    },
    visualContainerObjects: chrome({ title, subtitle }),
  });
}

// ---------------------------------------------------------------- shared page furniture
// Plain-language page names: the dashboard is read by managers and non-technical staff.
const HDR_H = 56, NAV_Y = 62, NAV_H = 34, TOP = 106, FOOT_Y = H - 23;

function furniture(page, subtitle) {
  shape(page, 'hdr-band', [0, 0, W, HDR_H], C.navy);
  textbox(page, 'hdr-title', [M, 6, 700, 44], [
    { runs: [
      { text: 'RH-ESCALATE AI', size: 15, bold: true, color: C.white, font: 'Segoe UI Semibold' },
      { text: `  ·  ${page.displayName}`, size: 15, color: '#C9D6E6', font: 'Segoe UI' },
    ] },
    { text: subtitle, size: 9, color: '#C9D6E6' },
  ]);
  // Reporting-period indicator (was rendering as a blank white tile: the card's inner fill hid the white text).
  card(page, 'hdr-period', [732, 12, 532, 32], 'm:_Measures.Reporting Period Label', {
    label: false, valueSize: 10, valueFont: 'Segoe UI Semibold', valueColor: C.white, align: 'right', bg: null, border: false, padding: 0, inner: 0,
  });
  // Page navigator: one tab per page. In Power BI Desktop editing view, Ctrl+click a tab to jump
  // (a plain click only selects the visual); in Reading view and the Power BI service a click navigates.
  page.add('nav', [M, NAV_Y, W - 2 * M, NAV_H], {
    visualType: 'pageNavigator',
    objects: {
      fill: [
        { properties: { show: bool(true), fillColor: color(C.white), transparency: num(0) }, selector: { id: 'default' } },
        { properties: { show: bool(true), fillColor: color(C.navy), transparency: num(0) }, selector: { id: 'selected' } },
        { properties: { show: bool(true), fillColor: color(C.infoBg), transparency: num(0) }, selector: { id: 'hover' } },
      ],
      text: [
        { properties: { fontSize: num(11), fontColor: color(C.navy), fontFamily: str('Segoe UI Semibold') }, selector: { id: 'default' } },
        { properties: { fontSize: num(11), fontColor: color(C.white), fontFamily: str('Segoe UI Semibold') }, selector: { id: 'selected' } },
      ],
      outline: [{ properties: { show: bool(true), lineColor: color(C.border), weight: num(1) }, selector: { id: 'default' } }],
    },
    visualContainerObjects: {
      background: [{ properties: { show: bool(false) } }],
      border: [{ properties: { show: bool(false) } }],
      padding: pad(0),
      visualHeader: [{ properties: { show: bool(false) } }],
      title: [{ properties: { show: bool(false) } }],
    },
  });
  // Consistent footer on every page.
  card(page, 'footer', [M, FOOT_Y, W - 2 * M, 22], 'm:_Measures.Footer Label', {
    label: false, valueSize: 8.5, valueFont: 'Segoe UI', valueColor: C.muted, align: 'center', bg: null, border: false, padding: 0, inner: 0,
  });
}

/** Evenly spaced row of large KPI cards with plain-language labels. */
function kpiRow(page, keyPrefix, y, h, items, x0 = M, width = W - 2 * M) {
  const n = items.length;
  const w = Math.floor((width - G * (n - 1)) / n);
  items.forEach((it, i) => {
    card(page, `${keyPrefix}-${i}`, [x0 + i * (w + G), y, w, h], it.m, {
      name: it.name, accent: it.accent || C.navy, valueSize: it.size || 24, labelSize: 10,
      valueColor: it.valueColor || C.ink, wrap: it.wrap, padding: 6, inner: 6,
    });
  });
}

const LEVEL_SERIES = (l1, l2, l3) => [
  { f: l1, color: C.green, name: 'Green · Routine' },
  { f: l2, color: C.amber, name: 'Amber · Elevated' },
  { f: l3, color: C.red, name: 'Red · High' },
];

/** Latest-record panel: traffic-light headline, proposed action, and the historical record date. */
function statusPanel(p, key, x, y, w, h, { explain = false } = {}) {
  // Card heights budget fonts in points (px = pt x 1.33, line = 1.5 x size) plus container/inner padding.
  shape(p, `${key}-bg`, [x, y, w, h], C.white, C.border);
  const txt = { label: false, valueFont: 'Segoe UI', valueColor: C.ink, wrap: true, border: false, bg: null, padding: 4, inner: 2 };
  card(p, `${key}-head`, [x + 6, y + 4, w - 12, 80], 'm:_Measures.Latest Advisory Headline', {
    ...txt, title: 'Alert level on the latest historical record', titleColor: C.navy, valueSize: 20, valueFont: 'Segoe UI Semibold', valueColorMeasure: '_Measures.Latest Advisory Colour',
  });
  let yy = y + 86;
  if (explain) {
    card(p, `${key}-why`, [x + 6, yy, w - 12, 52], 'm:_Measures.Latest Why Text', { ...txt, valueSize: 9.5 });
    yy += 54;
  }
  const recH = h - (yy - y) - 48;
  card(p, `${key}-todo`, [x + 6, yy, w - 12, recH], 'm:_Measures.Latest Action Text', {
    ...txt, valueSize: explain ? 10.5 : 12, valueFont: 'Segoe UI Semibold', valueColor: C.navy,
  });
  card(p, `${key}-date`, [x + 6, y + h - 46, w - 12, 44], 'm:_Measures.Latest Record Label', { ...txt, valueSize: 8.5, valueColor: C.muted });
}

const dot = (c) => ({ text: '●  ', size: 11, color: c });
function guideBox(p, key, pos, title, lines, { padding = 10 } = {}) {
  textbox(p, key, pos, [
    { text: title, size: 11, bold: true, color: C.navy, font: 'Segoe UI Semibold' },
    ...lines,
  ], { bg: C.white, border: C.border, padding });
}
const TRAFFIC_LIGHT = [
  { runs: [dot(C.green), { text: 'GREEN · Routine', size: 10, bold: true, color: C.green }, { text: ' – bed occupancy 92% or less. Continue routine monitoring.', size: 10 }] },
  { runs: [dot(C.amber), { text: 'AMBER · Elevated', size: 10, bold: true, color: C.amberText }, { text: ' – above 92% and up to 95%. Review demand and patient flow.', size: 10 }] },
  { runs: [dot(C.red), { text: 'RED · High', size: 10, bold: true, color: C.red }, { text: ' – above 95%. Request a management escalation review.', size: 10 }] },
];

// ================================================================== PAGE 1
function pageExecutive() {
  const p = new Page('executive', 'Overview');
  furniture(p, 'How full were the hospital beds, and what alert level did that mean? · Royal Hope Hospital');
  kpiRow(p, 'kpi', TOP, 100, [
    { m: 'm:_Measures.Average Bed Occupancy', name: 'Average bed occupancy', accent: C.navy },
    { m: 'm:_Measures.High Escalation Days', name: 'High escalation days (RED)', accent: C.red, valueColor: C.red },
    { m: 'm:_Measures.Elevated or High Days', name: 'Elevated or high escalation days', accent: C.amber },
    { m: 'm:_Measures.Average Daily Attendances', name: 'Average A&E attendances per day', accent: C.blue },
  ]);
  statusPanel(p, 'status', M, 218, 400, 290);
  chart(p, 'occ-trend', 'lineChart', [428, 218, 836, 290], 'Daily bed occupancy against the alert boundaries', {
    subtitle: 'Above the amber dashed line (92%) = Elevated  ·  above the red dashed line (95%) = High',
    category: 'c:Date.Date',
    series: [
      { f: 'm:_Measures.Average Bed Occupancy', color: C.navy, name: 'Bed occupancy' },
      { f: 'm:_Measures.Level 2 Threshold', color: C.amber, dashed: true, name: 'Elevated boundary (92%)' },
      { f: 'm:_Measures.Level 3 Threshold', color: C.red, dashed: true, name: 'High boundary (95%)' },
    ],
  });
  chart(p, 'dist', 'hundredPercentStackedBarChart', [M, 520, 400, 188], 'How often was each alert level reached?', {
    subtitle: 'Share of the 180 historical reporting days',
    category: 'c:Rule Triggers.Hospital',
    series: LEVEL_SERIES('m:_Measures.Routine Escalation Days', 'm:_Measures.Elevated Escalation Days', 'm:_Measures.High Escalation Days'),
    labels: true, legendPos: 'Bottom',
  });
  table(p, 'recent', [428, 520, 412, 188], 'Last 14 historical days at a glance', [
    ['c:Date.Date', 'Date'],
    ['m:_Measures.Daily Occupancy', 'Occupancy'],
    ['m:_Measures.Daily Attendances', 'A&E patients'],
    ['m:_Measures.Daily Waiting Over 4h', 'Waiting > 4h'],
    ['m:_Measures.Daily Advisory Status', 'Alert'],
  ], {
    sort: ['c:Date.Date', 'Descending'],
    filters: [catFilter('Date.Is Last 14 Days', ['true'])],
    colorMeasureFor: ['m:_Measures.Daily Advisory Status', '_Measures.Advisory Colour'],
    fontSize: 9.5,
    widths: [80, 84, 76, 76, 66],
  });
  guideBox(p, 'guide', [852, 520, 412, 188], 'How to read the alert colours', [
    ...TRAFFIC_LIGHT,
    { text: 'Based on past daily records, not live data. Proposed guidance – not official hospital policy.', size: 8.5, color: C.muted },
  ]);
  return p;
}

// ================================================================== PAGE 2
function pageOperational() {
  const p = new Page('operational', 'Patients & Beds');
  furniture(p, 'How busy was A&E, how many beds were in use, and how long did patients wait?');
  slicer(p, 'date', [M, TOP, 400, 76], 'c:Date.Date', 'Choose dates', 'Between');
  slicer(p, 'month', [428, TOP, 240, 76], 'c:Date.Month', 'Choose a month');
  textbox(p, 'tip', [680, TOP, 584, 76], [
    { text: 'Tip: pick dates or a month on the left – every chart on this page updates to match.', size: 10, color: C.muted },
    { text: 'All figures are daily averages over the selected days unless stated otherwise.', size: 9, color: C.muted },
  ], { bg: C.infoBg, border: false, padding: 10 });
  kpiRow(p, 'kpi', 194, 96, [
    { m: 'm:_Measures.Average Daily Attendances', name: 'A&E attendances per day', accent: C.navy },
    { m: 'm:_Measures.Average Ambulance Arrivals', name: 'Ambulance arrivals per day', accent: C.blue },
    { m: 'm:_Measures.Average Admissions', name: 'Admissions per day', accent: C.navy },
    { m: 'm:_Measures.Average Waiting Over 4 Hours', name: 'Waiting over 4 hours per day', accent: C.orange },
    { m: 'm:_Measures.Average Bed Headroom', name: 'Unoccupied beds per day', accent: C.green },
  ]);
  chart(p, 'demand', 'lineChart', [M, 302, 616, 200], 'A&E attendances and admissions per day', {
    category: 'c:Date.Date',
    series: [
      { f: 'm:_Measures.Average Daily Attendances', color: C.navy, name: 'A&E attendances' },
      { f: 'm:_Measures.Average Admissions', color: C.orange, name: 'Admissions' },
    ],
  });
  chart(p, 'beds', 'lineChart', [644, 302, 620, 200], 'Beds occupied compared with beds available', {
    subtitle: 'The closer the two lines, the fuller the hospital',
    category: 'c:Date.Date',
    series: [
      { f: 'm:_Measures.Average Beds Open', color: C.grey, dashed: true, name: 'Beds available' },
      { f: 'm:_Measures.Average Beds Occupied', color: C.navy, name: 'Beds occupied' },
    ],
  });
  chart(p, 'waits', 'clusteredColumnChart', [M, 514, 616, 194], 'Patients waiting over 4 and over 12 hours (weekly average per day)', {
    subtitle: 'Over-12-hour waits are a subset of over-4-hour waits',
    category: 'c:Date.Week Start',
    series: [
      { f: 'm:_Measures.Average Waiting Over 4 Hours', color: C.amber, name: 'Over 4 hours' },
      { f: 'm:_Measures.Average Waiting Over 12 Hours', color: C.red, name: 'Over 12 hours' },
    ],
  });
  chart(p, 'dow', 'clusteredColumnChart', [644, 514, 620, 194], 'Which days of the week are busiest?', {
    subtitle: 'Average A&E attendances per day (Saturday and Sunday = weekend)',
    category: 'c:Date.Day Name',
    series: [{ f: 'm:_Measures.Average Daily Attendances', color: C.navy, name: 'A&E attendances' }],
    labels: true,
  });
  return p;
}

// ================================================================== PAGE 3
function pageTrigger() {
  const p = new Page('trigger', 'Alerts & Actions');
  furniture(p, 'The escalation alert for each day, the reason, and the proposed action (primary decision support)');
  kpiRow(p, 'kpi', TOP, 100, [
    { m: 'm:_Measures.Routine Escalation Days', name: 'Green days (routine)', accent: C.green, valueColor: C.green },
    { m: 'm:_Measures.Elevated Escalation Days', name: 'Amber days (elevated)', accent: C.amber, valueColor: C.amberText },
    { m: 'm:_Measures.High Escalation Days', name: 'Red days (high)', accent: C.red, valueColor: C.red },
    { m: 'm:_Measures.Data Quality Review Days', name: 'Records flagged by data-quality validation', accent: C.grey },
  ]);
  statusPanel(p, 'status', M, 218, 440, 262, { explain: true });
  table(p, 'rules', [468, 218, 796, 200], 'What each alert means and the proposed action (most severe first)', [
    ['c:Rule Definitions.Advisory Status', 'Alert'],
    ['c:Rule Definitions.Condition', 'When (bed occupancy)'],
    ['c:Rule Definitions.Recommendation', 'Proposed action (guidance, not official policy)'],
  ], { sort: ['c:Rule Definitions.Rule ID', 'Descending'], fontSize: 8.5, widths: [128, 200, 452] });
  textbox(p, 'thr-note', [468, 424, 560, 56], [
    { runs: [
      { text: 'Thresholds: ', size: 8, bold: true, color: C.navy },
      { text: 'The 92% and 95% boundaries are derived from historical occupancy patterns. The direction at 92% is a documented assumption. The exact threshold policy is not independently validated.', size: 8 },
    ] },
    { runs: [
      { text: 'Boundary uncertainty zone: ', size: 8, bold: true, color: C.navy },
      { text: 'the narrow occupancy gap at each boundary where past records do not show exactly where one level ends.', size: 8 },
    ] },
  ], { bg: C.infoBg, border: false, padding: 5 });
  card(p, 'zone-days', [1036, 424, 228, 56], 'm:_Measures.Boundary Uncertainty Summary', {
    label: false, valueSize: 9, valueFont: 'Segoe UI Semibold', valueColor: C.ink, wrap: true, bg: C.orangeBg, border: false, padding: 4, inner: 2,
  });
  chart(p, 'weekly-mix', 'columnChart', [M, 492, 616, 216], 'Alert days week by week', {
    category: 'c:Date.Week Start',
    series: LEVEL_SERIES('m:_Measures.Routine Escalation Days', 'm:_Measures.Elevated Escalation Days', 'm:_Measures.High Escalation Days'),
  });
  // One row per day: every column comes from Rule Triggers (no cross-table column join).
  table(p, 'log', [644, 492, 620, 216], 'Daily alert log (newest first)', [
    ['c:Rule Triggers.Date', 'Date'],
    ['c:Rule Triggers.Occupancy Rate', 'Occupancy'],
    ['c:Rule Triggers.Advisory Status', 'Alert'],
    ['c:Rule Triggers.Patients Waiting Over 4h', 'Waiting > 4h'],
    ['c:Rule Triggers.Data Quality Status', 'Data validation'],
  ], {
    sort: ['c:Rule Triggers.Date', 'Descending'],
    fontSize: 9.5,
    colorMeasureFor: ['c:Rule Triggers.Advisory Status', '_Measures.Advisory Colour'],
    widths: [110, 100, 110, 100, 140],
  });
  return p;
}

// ================================================================== PAGE 4
function pageML() {
  const p = new Page('ml', 'AI Forecast (Trial)');
  furniture(p, 'An experimental AI model that tried to predict the next day\'s alert level');
  textbox(p, 'banner', [M, TOP, W - 2 * M, 48], [
    { runs: [
      { text: 'EXPERIMENTAL – NOT APPROVED FOR OPERATIONAL DECISIONS', size: 13, bold: true, color: C.orange, font: 'Segoe UI Semibold' },
      { text: '   Alerts come only from the bed-occupancy rules. This AI trial is shown for transparency and academic evaluation.', size: 9.5, color: C.ink },
    ] },
  ], { bg: C.orangeBg, border: C.orange, padding: 10 });
  kpiRow(p, 'kpi', 166, 100, [
    { m: 'm:_Measures.Selected Model Name', name: 'Model evaluated', accent: C.orange, size: 16 },
    { m: 'm:_Measures.Experimental Model Accuracy', name: 'Test accuracy', accent: C.orange },
    { m: 'm:_Measures.Experimental Model Balanced Accuracy', name: 'Balanced accuracy', accent: C.orange },
    { m: 'm:_Measures.Experimental Model Macro-F1', name: 'Macro-F1', accent: C.orange },
    { m: 'm:_Measures.Permutation Test p-value', name: 'Permutation test p-value', accent: C.orange },
    { m: 'm:_Measures.Predictive Skill Demonstrated', name: 'Reliable predictive skill demonstrated?', accent: C.red, valueColor: C.red },
  ]);
  matrix(p, 'confusion', [M, 278, 400, 234], 'Predicted vs actual alert level (test days)', {
    rows: [['c:ML Confusion Matrix.Actual Level', 'Actual level']],
    columns: [['c:ML Confusion Matrix.Predicted Level', 'AI predicted']],
    values: [['m:_Measures.Confusion Count', 'Days']],
    filters: [catFilter('ML Confusion Matrix.Is Selected Model', ['true']), catFilter('ML Confusion Matrix.Dataset', [q('test')])],
    titleColor: C.orange,
  });
  chart(p, 'shap', 'barChart', [428, 278, 420, 234], 'SHAP: which inputs moved the predictions most? (top 5)', {
    subtitle: 'Mean |SHAP| on test days · describes model behaviour, not evidence of causality',
    category: 'c:ML SHAP Explanations.Feature',
    series: [{ f: 'm:_Measures.Mean Absolute SHAP', color: C.orange }],
    sort: ['m:_Measures.Mean Absolute SHAP', 'Descending'],
    filters: [topNFilter('ML SHAP Explanations.Feature', 'ML SHAP Explanations.Absolute SHAP Value', 1, 5)],
    titleColor: C.orange,
  });
  table(p, 'compare', [860, 278, 404, 234], 'All models evaluated (test days)', [
    ['c:ML Model Comparison.Model', 'Model'],
    ['c:ML Model Comparison.Accuracy', 'Accuracy'],
    ['c:ML Model Comparison.Balanced Accuracy', 'Bal. acc.'],
    ['m:_Measures.Model Status Label', 'Status'],
  ], { filters: [catFilter('ML Model Comparison.Dataset', [q('test')])], sort: ['c:ML Model Comparison.Accuracy', 'Descending'], titleColor: C.orange, fontSize: 8, widths: [112, 60, 52, 146] });
  chart(p, 'perm', 'barChart', [M, 524, 400, 184], 'Permutation importance (top 5)', {
    subtitle: 'Macro-F1 drop when an input is shuffled · not causal',
    category: 'c:ML Feature Importance.Feature',
    series: [{ f: 'm:_Measures.Mean Permutation Importance', color: C.orange }],
    sort: ['m:_Measures.Mean Permutation Importance', 'Descending'],
    filters: [catFilter('ML Feature Importance.Method', [q('permutation_f1_macro')]), catFilter('ML Feature Importance.Rank', ['1L', '2L', '3L', '4L', '5L'])],
    titleColor: C.orange,
  });
  card(p, 'eval-note', [428, 524, 836, 60], 'm:_Measures.ML Evaluation Note', {
    label: false, valueSize: 9, valueFont: 'Segoe UI Semibold', valueColor: C.ink, wrap: true, bg: C.orangeBg, border: false, padding: 4, inner: 2,
  });
  guideBox(p, 'meaning', [428, 590, 836, 118], 'What this means', [
    { text: '•  The alert levels are imbalanced, so the fair comparison is not "one in three": always predicting the most common level is the reference shown above. The model was only slightly above it.', size: 8.5 },
    { text: '•  The permutation test (p = 0.234) did not provide sufficient evidence that the model performs better than the shuffled reference.', size: 8.5 },
    { text: '•  With only 27 test days the estimate is uncertain; this does not prove that the data contains no predictive signal.', size: 8.5 },
    { text: '•  "Best evaluated candidate" means best among the models tested – not approved for operational use. Decisions follow the Alerts & Actions page.', size: 8.5, bold: true, color: C.navy },
  ], { padding: 8 });
  return p;
}

// ================================================================== PAGE 5
function pageScenario() {
  const p = new Page('scenario', 'What-if Scenarios');
  furniture(p, 'What would happen to the alerts if beds were fuller or fewer beds were available?');
  textbox(p, 'banner', [M, TOP, 616, 44], [
    { runs: [
      { text: 'HYPOTHETICAL STRESS TESTS', size: 11, bold: true, color: C.navy, font: 'Segoe UI Semibold' },
      { text: '   The past 180 days replayed with imagined changes – not predictions.', size: 9.5, color: C.ink },
    ] },
  ], { bg: C.infoBg, border: C.navy, padding: 8 });
  card(p, 'scn-label', [644, TOP, 620, 44], 'm:_Measures.Selected Scenario Label', {
    label: false, valueSize: 10.5, valueFont: 'Segoe UI Semibold', valueColor: C.navy, wrap: true, bg: C.white, border: true, padding: 4, inner: 2,
  });
  const scn = slicer(p, 'scn', [M, 162, 300, 100], 'c:Rule Scenario Results.Scenario', 'Choose one scenario (cards on the right)', 'Dropdown', { single: true, preselect: 'Historical baseline' });
  kpiRow(p, 'kpi', 162, 100, [
    { m: 'm:_Measures.Scenario % High Days', name: 'Share of days at RED (high) alert', accent: C.red, valueColor: C.red },
    { m: 'm:_Measures.Change in % High Days vs Baseline', name: 'Change in RED share vs historical baseline', accent: C.red },
    { m: 'm:_Measures.Scenario Days Exceeding Capacity', name: 'Days occupied beds exceed available beds', accent: C.orange },
  ], 328, W - M - 328);
  const mix = chart(p, 'mix', 'hundredPercentStackedColumnChart', [M, 274, 836, 246], 'Alert-level distribution within each scenario', {
    subtitle: 'Each bar = the same 180 historical days under one scenario · more red = more days at high alert',
    category: 'c:Rule Scenario Results.Scenario',
    series: LEVEL_SERIES('m:_Measures.Scenario Level 1 Days', 'm:_Measures.Scenario Level 2 Days', 'm:_Measures.Scenario Level 3 Days'),
    labels: true,
  });
  guideBox(p, 'explain', [864, 274, 400, 246], 'What the scenarios mean', [
    { text: 'Historical baseline – the 180 days as they actually happened.', size: 9.5, bold: true },
    { text: 'Occupancy +2 / +5 / +10 pp – occupied beds raised by 2, 5 or 10 percentage points of bed capacity every day.', size: 9.5 },
    { text: 'Capacity −2% / −5% / −10% beds – fewer beds available (e.g. ward closures).', size: 9.5 },
    { text: 'Combined – both changes at the same time.', size: 9.5 },
    { text: 'Hypothetical stress tests of the rule engine – not forecasts and not causal estimates.', size: 9, color: C.muted },
  ]);
  const cap = chart(p, 'capacity', 'clusteredColumnChart', [M, 532, 836, 176], 'Days occupied beds would exceed available beds, by scenario (out of 180 days)', {
    category: 'c:Rule Scenario Results.Scenario',
    series: [{ f: 'm:_Measures.Scenario Days Exceeding Capacity', color: C.orange, name: 'Days above bed capacity' }],
    labels: true,
  });
  const tbl = table(p, 'scn-table', [864, 532, 400, 176], 'Compared with the historical baseline', [
    ['c:Rule Scenario Results.Scenario', 'Scenario'],
    ['m:_Measures.Scenario % High Days', 'RED share'],
    ['m:_Measures.Change in % High Days vs Baseline', 'Change'],
  ], { fontSize: 9.5, widths: [190, 82, 88] });
  // The scenario slicer drives the KPI cards only; the comparison visuals always show every scenario.
  p.noFilter(scn, [mix, cap, tbl]);
  return p;
}

// ================================================================== PAGE 6
function pageEvaluation() {
  const p = new Page('evaluation', 'Reliability & Limits');
  furniture(p, 'How often alerts fire, how stable they are, and what the data cannot tell us');
  kpiRow(p, 'kpi', TOP, 100, [
    { m: 'm:_Measures.High Alerts Per Week', name: 'RED alert days per week', accent: C.red },
    { m: 'm:_Measures.High Alert Episodes', name: 'Separate RED alert episodes', accent: C.red },
    { m: 'm:_Measures.Longest High Episode', name: 'Longest RED alert episode', accent: C.navy },
    { m: 'm:_Measures.% Days Level Changed', name: 'Day-to-day escalation changes', accent: C.orange },
  ]);
  card(p, 'basis', [M, 214, 616, 44], 'm:_Measures.High Alerts Per Week Basis', {
    title: null, label: false, valueSize: 9, valueFont: 'Segoe UI', valueColor: C.ink, wrap: true, bg: C.infoBg, border: false, padding: 6,
  });
  textbox(p, 'defs', [644, 214, 620, 44], [
    { text: 'Episode = a run of consecutive RED days.  Day-to-day change = share of the 179 consecutive day pairs whose alert level differs.', size: 8.5 },
  ], { bg: C.infoBg, border: false, padding: 5 });
  chart(p, 'weekly', 'columnChart', [M, 266, 616, 210], 'RED alert days each week', {
    category: 'c:Date.Week Start',
    series: [{ f: 'm:_Measures.High Escalation Days', color: C.red, name: 'Red days' }],
  });
  chart(p, 'month', 'clusteredColumnChart', [644, 266, 620, 210], 'Share of RED alert days by month', {
    category: 'c:Rule Evaluation.Variant',
    series: [{ f: 'm:_Measures.High Alert % by Month', color: C.red, name: 'Red days (%)' }],
    labels: true,
  });
  chart(p, 'thr', 'hundredPercentStackedColumnChart', [M, 486, 616, 222], 'Sensitivity: what if the 92% / 95% boundaries were moved?', {
    subtitle: 'Both boundaries shifted by −2 to +2 points · sensitivity assumptions, not approved or optimised thresholds',
    category: 'c:Rule Evaluation.Variant',
    series: LEVEL_SERIES('m:_Measures.Threshold Shift Level 1 %', 'm:_Measures.Threshold Shift Level 2 %', 'm:_Measures.Threshold Shift Level 3 %'),
  });
  guideBox(p, 'limits', [644, 486, 620, 222], 'Limitations to keep in mind', [
    { text: '•  Only 180 daily observations from one hospital, covering about six months.', size: 9 },
    { text: '•  The rule matches the recorded levels 100% of the time, but those levels were set from the same occupancy figures – a consistency check, not independent validation.', size: 9 },
    { text: '•  The next-day AI forecast did not demonstrate sufficient predictive skill and is never used for alerts.', size: 9 },
    { text: '•  No intervention or outcome data is available, so the system cannot show that acting on alerts improves outcomes.', size: 9 },
    { text: '•  Moving the boundaries by 1–2 points changes the number of RED days noticeably.', size: 9 },
    { text: '•  The system provides proposed guidance – it is not official hospital policy.', size: 9, bold: true, color: C.navy },
  ], { padding: 8 });
  return p;
}

// ---------------------------------------------------------------- theme
const theme = {
  name: `${THEME_NAME}-${THEME_VERSION}.json`,
  dataColors: [C.navy, C.green, C.amber, C.red, C.blue, C.orange, C.grey, '#7B5EA7', '#2A9D8F', '#9C6644'],
  good: C.green, neutral: C.amber, bad: C.red,
  maximum: C.navy, center: '#9FB3C8', minimum: '#E8EEF5', null: '#C8CED6',
  foreground: C.ink, foregroundNeutralSecondary: C.muted, background: C.white, backgroundLight: C.canvas,
  tableAccent: C.navy,
  textClasses: {
    callout: { fontSize: 20, fontFace: 'Segoe UI Semibold', color: C.navy },
    title: { fontSize: 11, fontFace: 'Segoe UI Semibold', color: C.navy },
    header: { fontSize: 11, fontFace: 'Segoe UI Semibold', color: C.navy },
    label: { fontSize: 9, fontFace: 'Segoe UI', color: C.ink },
  },
  visualStyles: {
    '*': {
      '*': {
        title: [{ show: true, fontFamily: 'Segoe UI Semibold', fontSize: 11, fontColor: { solid: { color: C.navy } } }],
        background: [{ show: true, color: { solid: { color: C.white } }, transparency: 0 }],
        border: [{ show: true, color: { solid: { color: C.border } }, radius: 6 }],
        dropShadow: [{ show: false }],
        padding: [{ top: 8, bottom: 8, left: 8, right: 8 }],
      },
    },
    page: {
      '*': {
        background: [{ color: { solid: { color: C.canvas } }, transparency: 0 }],
        outspace: [{ color: { solid: { color: C.canvas } }, transparency: 0 }],
      },
    },
  },
};

// ---------------------------------------------------------------- write
function writeJson(p, obj) {
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(obj, null, 2) + '\n', 'utf8');
}

const pages = [pageExecutive(), pageOperational(), pageTrigger(), pageML(), pageScenario(), pageEvaluation()];
fs.rmSync(PAGES, { recursive: true, force: true });
pages.forEach((pg) => {
  writeJson(path.join(PAGES, pg.name, 'page.json'), {
    $schema: SCHEMA.page,
    name: pg.name,
    displayName: pg.displayName,
    displayOption: 'FitToPage',
    height: H,
    width: W,
    objects: { background: [{ properties: { color: color(C.canvas), transparency: num(0) } }], outspace: [{ properties: { color: color(C.canvas), transparency: num(0) } }] },
    ...(pg.interactions.length ? { visualInteractions: pg.interactions } : {}),
  });
  pg.visuals.forEach((v) => writeJson(path.join(PAGES, pg.name, 'visuals', v.name, 'visual.json'), v));
});
writeJson(path.join(PAGES, 'pages.json'), { $schema: SCHEMA.pages, pageOrder: pages.map((pg) => pg.name), activePageName: pages[0].name });

// theme registration
const regDir = path.join(REPORT, 'StaticResources', 'RegisteredResources');
fs.rmSync(regDir, { recursive: true, force: true });
writeJson(path.join(regDir, theme.name), theme);
const reportPath = path.join(DEF, 'report.json');
const report = JSON.parse(fs.readFileSync(reportPath, 'utf8'));
report.$schema = SCHEMA.report;
report.themeCollection.customTheme = {
  name: theme.name,
  reportVersionAtImport: report.themeCollection.baseTheme.reportVersionAtImport,
  type: 'RegisteredResources',
};
report.resourcePackages = report.resourcePackages.filter((r) => r.type !== 'RegisteredResources');
report.resourcePackages.push({ name: 'RegisteredResources', type: 'RegisteredResources', items: [{ name: theme.name, path: theme.name, type: 'CustomTheme' }] });
writeJson(reportPath, report);

const total = pages.reduce((n, pg) => n + pg.visuals.length, 0);
console.log(`Report written: ${pages.length} pages, ${total} visuals -> ${REPORT}`);
