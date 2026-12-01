import { Fragment, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { DateRangePicker } from "../components/DateRangePicker";
import { getContextReport } from "../api/contextAnalyticsApi";
import { getSeoReport } from "../api/seoAnalyticsApi";
import { AnalyticsSingleSelect } from "./seoAnalytics/AnalyticsAccountSelect";

const metrics = [
  ["calls", "Звонки"], ["orders", "Сделки"], ["revenue", "Выручка по сделкам"],
  ["shipped", "Отгрузки"], ["ship_revenue", "Выручка по отгрузкам"],
];
const money = (key) => key === "revenue" || key === "ship_revenue";
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const value = (key, n) => number.format(n) + (money(key) ? " ₽" : "");
const palette = ["#536f50", "#cb922d", "#89939c", "#668a98", "#9a625d"];
const periodOptions = [{ id: "year", name: "Год" }, { id: "month", name: "Месяц" }, { id: "day", name: "День" }];

function Table({ title, rows = [], groups }) {
  const [expanded, setExpanded] = useState(new Set());
  function toggle(name) {
    setExpanded((old) => {
      const next = new Set(old);
      if (next.has(name)) next.delete(name); else next.add(name);
      return next;
    });
  }
  const cells = (row) => metrics.map(([key]) => <td key={key}>{value(key, row[key])}</td>);
  return <article className="seo-panel seo-panel--wide seo-panel--table"><header><h3>{title}</h3></header>
    <div className="seo-table-wrap"><table className="seo-table"><thead><tr><th>{title}</th>
      {metrics.map(([key, name]) => <th key={key}>{name}</th>)}</tr></thead>
      <tbody>{rows.map((row) => <Fragment key={row.name}><tr><td>{groups?.[row.name]?.length
        ? <button type="button" aria-expanded={expanded.has(row.name)} onClick={() => toggle(row.name)}>
          {expanded.has(row.name) ? "▾" : "▸"} {row.name}</button> : row.name}</td>{cells(row)}</tr>
        {expanded.has(row.name) && groups?.[row.name]?.map((group) => <tr key={group.name}>
          <td>↳ {group.name}</td>{cells(group)}</tr>)}</Fragment>)}</tbody></table></div></article>;
}

function Distribution({ title, rows = [] }) {
  const [metric, setMetric] = useState("calls");
  const ranked = [...rows].sort((a, b) => b[metric] - a[metric]);
  return <><article className="seo-panel"><header><h3>{title}</h3></header>
    <AnalyticsSingleSelect label="Показатель" options={metrics.map(([id, name]) => ({ id, name }))} value={metric} onChange={setMetric} />
    <div className="seo-chart seo-chart--large"><ResponsiveContainer width="100%" height="100%">
      <BarChart data={ranked.slice(0, 10)} layout="vertical" margin={{ right: 90 }}>
        <CartesianGrid strokeDasharray="3 4" /><XAxis type="number" hide />
        <YAxis type="category" dataKey="name" width={125} tickFormatter={(name) => name.length > 18 ? name.slice(0, 17) + "…" : name} />
        <Tooltip formatter={(n) => value(metric, n)} /><Bar dataKey={metric} name={metrics.find(([id]) => id === metric)[1]} fill={palette[0]}>
          <LabelList position="right" formatter={(n) => value(metric, n)} /></Bar>
      </BarChart></ResponsiveContainer></div></article><Table title={title} rows={ranked} /></>;
}

function Trend({ series, seo }) {
  const [enabled, setEnabled] = useState(["calls"]);
  const sources = seo ? ["Яндекс", "Google", "Прочие"] : ["Контекстная реклама"];
  const chart = series.map(({ period, sources: points }) => {
    const row = { period };
    sources.forEach((source, i) => metrics.forEach(([key]) => { row[key + i] = Number(points[source]?.[key] || 0); }));
    return row;
  });
  return <article className="seo-panel seo-panel--wide"><header><h3>Динамика {seo ? "по поисковым системам" : "по контекстной рекламе"}</h3></header>
    <div className="seo-filter-grid">{metrics.map(([key, name]) => <label key={key}><input type="checkbox" checked={enabled.includes(key)}
      onChange={() => setEnabled((old) => old.includes(key) ? old.filter((m) => m !== key) : [...old, key])} /> {name}</label>)}</div>
    <div className="seo-chart seo-chart--large"><ResponsiveContainer width="100%" height="100%">
      <LineChart data={chart} margin={{ top: 24, right: 42, left: 16 }}>
        <CartesianGrid strokeDasharray="3 4" vertical={false} /><XAxis dataKey="period" />
        <YAxis yAxisId="count" hide={!enabled.some((key) => !money(key))} />
        <YAxis yAxisId="money" orientation="right" hide={!enabled.some(money)} width={84} />
        <Tooltip formatter={(n, name, item) => value(item.dataKey.slice(0, -1), n)} /><Legend />
        {metrics.map(([key, name], m) => enabled.includes(key) && sources.map((source, i) =>
          <Line key={key+i} dataKey={key+i} yAxisId={money(key) ? "money" : "count"}
            name={seo ? source + " · " + name : name} stroke={palette[(m+i) % palette.length]}
            strokeDasharray={seo ? [undefined, "6 2", "2 2"][i] : undefined} strokeWidth={2} dot={chart.length < 45}>
            {enabled.length === 1 && chart.length <= 12 && <LabelList position="top" formatter={(n) => number.format(n)} />}
          </Line>))}
      </LineChart></ResponsiveContainer></div></article>;
}

export function CalltouchReport({ seo = false }) {
  const [range, setRange] = useState(() => ({ start: "2026-10-01",
    end: new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date()) }));
  const [grain, setGrain] = useState("month");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    const get = seo ? getSeoReport : getContextReport;
    get("calltouch", { date_from: range.start, date_to: range.end, grain })
      .then((result) => { if (active) setData(result); })
      .catch((err) => { if (active) setError(String(err.response?.data?.detail || err.response?.data || "Не удалось загрузить данные Calltouch.")); });
    return () => { active = false; };
  }, [range, grain, seo]);
  const dims = data?.dimensions || {};
  return <><section className="seo-filters"><div className="seo-filter-grid">
    <AnalyticsSingleSelect label="Детализация" options={seo ? periodOptions.slice(0, 2) : periodOptions} value={grain} onChange={setGrain} />
    <DateRangePicker start={range.start} end={range.end} onChange={setRange} />
    </div></section>{error ? <p role="alert">{error}</p> : !data ? <p>Загрузка…</p>
      : !data.updated ? <p>Данные Calltouch ещё не загружены.</p> : <>
        <section className="seo-cards">{metrics.map(([key, name]) => <article className="seo-card" key={key}>
          <span>{name}</span><strong>{value(key, data.total[key])}</strong></article>)}</section>
        {data.series.length === 0 ? <p>За выбранный период данных нет.</p> : <section className="seo-report-grid calltouch-report-grid">
          <Trend series={data.series} seo={seo} />
          {seo ? <><Table title="Поисковые системы" rows={dims.source} />
            <Distribution title="Города" rows={dims.city} /><Distribution title="Страницы входа" rows={dims.landing} /></>
            : <><Table title="Кампании и группы объявлений" rows={dims.campaign} groups={data.groups} />
              <Distribution title="Устройства" rows={dims.device} /></>}
        </section>}</>}</>;
}
