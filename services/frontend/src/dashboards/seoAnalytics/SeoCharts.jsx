import { cloneElement, useLayoutEffect, useRef, useState } from "react";
import { CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, Tooltip, XAxis, YAxis } from "recharts";
import { CollisionSafeChartLabel } from "../../components/CollisionSafeChartLabel";

const COLORS = ["#536f50", "#73869a", "#b98a3e", "#765f8e", "#aa584b", "#3f8a88", "#9aa197"];

const REGION_COLORS = ["#496846", "#c18b32", "#657f99", "#7e638f", "#a7574e", "#388783", "#8b955f", "#b06f38", "#596b79", "#89939c"];

const COLOR_MAP = { Google: "#536f50", "Прочие": "#89939c", "Яндекс": "#d69b32", "Остальные": "#89939c", "Брендовые": "#657f99", "Небрендовые": "#c18b32", "Брендовые запросы": "#657f99", "Небрендовые запросы": "#c18b32", "Не определено": "#89939c", "Мужской": "#536f50", "Женский": "#d8bd86" };

function number(value, digits = 0) { return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(Number(value || 0)); }

function percent(value, digits = 1) { return `${number(value, digits)}%`; }

function engineName(value) { const normalized = String(value || "Не определено").toLowerCase(); return normalized.includes("google") ? "Google" : normalized.includes("яндекс") || normalized.includes("yandex") ? "Яндекс" : "Остальные"; }

function periodLabel(value) { const match = String(value || "").match(/(\d{4})-(\d{2})/); if (!match) return value; return new Date(Number(match[1]), Number(match[2]) - 1, 1).toLocaleString("ru-RU", { month: "short", year: "numeric" }).replace(/\s*г\.$/u, ""); }

function monthAxisTicks(rows = []) { const periods = rows.map((row) => row.period).filter(Boolean); const count = Math.min(periods.length, 10); if (count < 2) return periods; return [...new Set(Array.from({ length: count }, (_, index) => periods[Math.round(index * (periods.length - 1) / (count - 1))]))]; }

function toggleSeries(setHidden, value) { setHidden((old) => { const next = new Set(old); if (next.has(value)) next.delete(value); else next.add(value); return next; }); }

function InteractiveLegend({ hidden, setHidden, payload, preserveOrder = false }) { return <Legend payload={payload} itemSorter={preserveOrder ? () => 0 : undefined} wrapperStyle={{ cursor: "pointer" }} formatter={(value) => <span className={hidden.has(value) ? "seo-legend-hidden" : ""}>{value}</span>} onClick={({ value }) => toggleSeries(setHidden, value)} />; }

function ChartTooltip({ active, payload = [], label, percentage = false, total = 0, digits = 0, formatLabel }) { if (!active || !payload.length) return null; const shownLabel = label ? (formatLabel ? formatLabel(label) : label) : payload[0]?.payload?.name; return <div className="seo-tooltip"><strong>{shownLabel}</strong>{payload.filter((item) => item.value !== undefined).map((item) => <div key={`${item.name}-${item.dataKey}`}><i style={{ background: item.color || item.fill }} /><span>{item.name || "Значение"}</span><b>{percentage ? percent(total ? Number(item.value) * 100 / total : item.value) : number(item.value, digits)}</b></div>)}</div>; }

function SmartLineLabel({ x, y, value, index = 0, total = 0, percentage = false, digits = 0, values = null, includeFirst = false }) { if (value === null || value === undefined || !Number.isFinite(Number(value))) return null; if (values) { const finite = values.map((item, itemIndex) => ({ value: Number(item), index: itemIndex })).filter((item) => Number.isFinite(item.value)); if (!finite.length) return null; const selected = new Set([finite.at(-1).index, finite.reduce((best, item) => item.value < best.value ? item : best).index, finite.reduce((best, item) => item.value > best.value ? item : best).index]); if (includeFirst) selected.add(finite[0].index); if (!selected.has(index)) return null; } else { const step = total <= 12 ? 1 : total <= 24 ? 2 : total <= 40 ? 3 : 4; if (index !== 0 && index !== total - 1 && index % step !== 0) return null; } return <CollisionSafeChartLabel x={x} y={Number(y) - 11} className="seo-line-value">{percentage ? percent(value, 1) : number(value, digits)}</CollisionSafeChartLabel>; }

function SafeChartContainer({ children }) { const rootRef = useRef(null); const [size, setSize] = useState(null); useLayoutEffect(() => { const root = rootRef.current; if (!root) return undefined; const update = (width, height) => { const nextWidth = Math.floor(width); const nextHeight = Math.floor(height); if (nextWidth <= 0 || nextHeight <= 0) return; setSize((old) => old?.width === nextWidth && old?.height === nextHeight ? old : { width: nextWidth, height: nextHeight }); }; const measure = () => { const bounds = root.getBoundingClientRect(); update(bounds.width, bounds.height); }; measure(); if (typeof ResizeObserver === "undefined") { window.addEventListener("resize", measure); return () => window.removeEventListener("resize", measure); } const observer = new ResizeObserver(([entry]) => { if (entry) update(entry.contentRect.width, entry.contentRect.height); }); observer.observe(root); return () => observer.disconnect(); }, []); return <div ref={rootRef} className="seo-safe-chart-container">{size ? cloneElement(children, { width: size.width, height: size.height }) : null}</div>; }

function flattenSeries(series = [], metric = "visits", normalizeNames = true) {
  const rows = new Map();
  series.forEach((item) => (item.points || []).forEach((point) => { const row = rows.get(point.period) || { period: point.period }; const name = normalizeNames ? engineName(item.name) : item.name; row[name] = Number(row[name] || 0) + Number(point[metric] || 0); rows.set(point.period, row); }));
  return [...rows.values()];
}

function SeriesChart({ title, headerAction, series, metric = "visits", normalizeNames = true, sparseLabels = false, includeFirstLabel = false, defaultHiddenNames = [], daily = false }) {
  const data = flattenSeries(series, metric, normalizeNames); const names = [...new Set(series.map((item) => item.name))]; const [hidden, setHidden] = useState(() => new Set([...(names.includes("Остальные") ? ["Остальные"] : []), ...defaultHiddenNames]));
  const digits = ["page_depth", "revenue", "ship_revenue"].includes(metric) ? 2 : 0;
  const formatPeriod = daily ? (v) => String(v).split("-").reverse().join(".") : periodLabel;
  const percentage = metric.endsWith("_share");
  return <article className="seo-panel"><header><h3>{title}</h3>{headerAction}</header><div className="seo-chart"><SafeChartContainer><LineChart data={data} margin={{ top: 34, right: 30, bottom: 8, left: 4 }}><CartesianGrid strokeDasharray="3 4" vertical={false} /><XAxis dataKey="period" ticks={monthAxisTicks(data)} tickFormatter={formatPeriod} tick={{ fontSize: 11 }} interval="preserveStartEnd" minTickGap={10} /><YAxis tick={{ fontSize: 11 }} width={48} tickFormatter={(value) => percentage ? `${number(value)}%` : number(value)} /><Tooltip content={<ChartTooltip percentage={percentage} digits={digits} formatLabel={formatPeriod} />} /><InteractiveLegend hidden={hidden} setHidden={setHidden} />{names.map((name, index) => <Line key={name} type="monotone" dataKey={name} name={name} hide={hidden.has(name)} stroke={COLOR_MAP[name] || COLORS[index % COLORS.length]} strokeWidth={3.2} dot={{ r: 3.5 }} activeDot={{ r: 5.5 }} label={<SmartLineLabel total={data.length} seriesIndex={index} percentage={percentage} digits={digits} values={sparseLabels ? data.map((row) => row[name]) : null} includeFirst={includeFirstLabel} />} />)}</LineChart></SafeChartContainer></div></article>;
}

function RegionPie({ rows = [], title, metric, selectedRegions = [] }) {
  const allRegions = rows.map((row) => ({ name: row.dimensions?.[0]?.name || "Не определено", value: Number(row[metric] || 0) })).filter((row) => row.value > 0).sort((a, b) => b.value - a.value);
  const data = selectedRegions.length || allRegions.length <= 10 ? allRegions : [...allRegions.slice(0, 9), { name: "Остальные", value: allRegions.slice(9).reduce((sum, row) => sum + row.value, 0) }];
  const total = data.reduce((sum, row) => sum + row.value, 0);
  return <article className="seo-panel seo-panel--regions"><header><h3>{title}</h3></header><div className="seo-region-layout"><div className="seo-chart seo-region-pie"><SafeChartContainer><PieChart>{data.length ? <Pie data={data} dataKey="value" nameKey="name" outerRadius="76%" label={false}>{data.map((row, index) => <Cell key={row.name} fill={REGION_COLORS[index % REGION_COLORS.length]} />)}</Pie> : <text x="50%" y="50%" textAnchor="middle" className="seo-pie-empty">Нет данных</text>}<Tooltip content={<ChartTooltip percentage total={total} />} /></PieChart></SafeChartContainer></div><div className="seo-region-ranking">{data.map((row, index) => { const share = total ? row.value * 100 / total : 0; return <div className="seo-region-row seo-region-row--ranked" key={row.name}><i className="seo-region-rank">{index + 1}</i><span title={row.name}>{row.name}</span><div className="seo-region-track"><i style={{ width: `${share}%`, background: REGION_COLORS[index % REGION_COLORS.length] }} /></div><b>{number(row.value)}</b><strong>{percent(share)}</strong></div>; })}</div></div></article>;
}

export { COLORS, COLOR_MAP, number, percent, engineName, periodLabel, monthAxisTicks, toggleSeries, InteractiveLegend, ChartTooltip, SmartLineLabel, SafeChartContainer, SeriesChart, RegionPie };
