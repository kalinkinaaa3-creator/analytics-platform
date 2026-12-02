import { FloatingHelp } from "./FloatingHelp";
import { Fragment, useEffect, useState } from "react";
import { api } from "../api/client";
import { LoadingBlock } from "./ReportLoadingBlock";
import { RegionPie, SeriesChart } from "./seoAnalytics/SeoCharts";
import { DashboardMultiSelect } from "../components/DashboardMultiSelect";
import { SortHeader, sortRows } from "./contextAnalytics/TableSorting";
import { DayTypeToggle } from "./contextAnalytics/DayTypeToggle";
import "./calltouch.css";
import { DateRangePicker } from "../components/DateRangePicker";
import { getContextReport } from "../api/contextAnalyticsApi";
import { getSeoReport } from "../api/seoAnalyticsApi";
import { AnalyticsSingleSelect } from "./seoAnalytics/AnalyticsAccountSelect";

const metrics = [
  ["calls", "Звонки"], ["orders", "Сделки"], ["revenue", "Выручка по сделкам"],
  ["shipped", "Отгрузки"], ["ship_revenue", "Выручка по отгрузкам"],
];
const money = (key) => key === "revenue" || key === "ship_revenue";
const wholeRubles = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const value = (key, n) => number.format(n) + (money(key) ? " ₽" : "");
const chartIntervals = [["day", "День"], ["week", "Неделя"], ["month", "Месяц"]];

function contextDynamics(series, metric, interval) {
  const values = new Map();
  for (const { period, sources } of series) {
    let key = period;
    if (interval === "month") key = period.slice(0, 7);
    if (interval === "week") {
      const monday = new Date(period + "T00:00:00Z");
      monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
      key = monday.toISOString().slice(0, 10);
    }
    const value = Number(sources["Контекстная реклама"]?.[metric] || 0);
    values.set(key, (values.get(key) || 0) + value);
  }
  return Array.from(values, ([period, value]) => ({ period, [metric]: value }));
}

function Table({ title, rows = [], groups, total }) {
  const [sort, setSort] = useState({ key: "calls", direction: "desc" });
  const [expanded, setExpanded] = useState(new Set());
  const [page, setPage] = useState(1);
  const pages = Math.max(1, Math.ceil(rows.length / 20));
  const current = Math.min(page, pages);
  const visible = sortRows(rows, sort).slice((current - 1) * 20, current * 20);
  const open = visible.length > 0 && visible.every((row) => expanded.has(row.name));
  function toggle(names, collapse) {
    setExpanded((old) => {
      const next = new Set(old);
      names.forEach((name) => { if (collapse) next.delete(name); else next.add(name); });
      return next;
    });
  }
  function changeSort(next) { setSort(next); setPage(1); }
  const cells = (row) => metrics.map(([key]) => <td key={key} title={value(key, row[key])}>{value(key, row[key])}</td>);
  return <article className="seo-panel context-table context-tree-table ct-table"><header><h3>{title}</h3></header>
    <div><table><thead><tr><SortHeader label={groups ? "Кампания" : "Адрес страницы"} sortKey="name" sort={sort} setSort={changeSort}
      master={groups && <button type="button" className="context-tree-toggle" aria-label="Раскрыть или свернуть все кампании" aria-expanded={open}
        onClick={() => toggle(visible.map((row) => row.name), open)}>{open ? "[-]" : "[+]"}</button>} />
      {groups && <th>Группа объявлений</th>}{metrics.map(([key, name]) =>
        <SortHeader key={key} className="ct-number" label={name} sortKey={key} sort={sort} setSort={changeSort} defaultDirection="desc" />)}</tr></thead>
      <tbody>{visible.map((row, index) => <Fragment key={row.name}><tr className={groups ? "context-campaign-row" : ""}>
        <td title={row.name}>{groups && <button type="button" className="context-tree-toggle" aria-label={row.name} aria-expanded={expanded.has(row.name)}
          onClick={() => toggle([row.name], expanded.has(row.name))}>{expanded.has(row.name) ? "[-]" : "[+]"}</button>} {!groups && /^https?:\/\//i.test(row.name)
            ? <div className="ct-landing-link"><span className="seo-landing-rank">{(current - 1) * 20 + index + 1}</span>
                <a className="seo-landing-url" href={row.name} title={row.name} target="_blank" rel="noopener noreferrer">{row.name}</a></div> : row.name}</td>
        {groups && <td />}{cells(row)}</tr>
        {groups && expanded.has(row.name) && sortRows(groups[row.name] || [], sort).map((group) => <tr className="context-group-row" key={group.name}>
          <td title={row.name}>{row.name}</td><td title={group.name}>{group.name}</td>{cells(group)}</tr>)}</Fragment>)}
        <tr className="context-grand-total"><td>Итого</td>{groups && <td />}{cells(total)}</tr></tbody></table></div>
        {pages > 1 && <div className="context-pagination"><button type="button" disabled={current === 1} onClick={() => setPage(current-1)}>Назад</button>
          <span>Страница {current} из {pages}</span><button type="button" disabled={current === pages} onClick={() => setPage(current+1)}>Далее</button></div>}</article>;
}

function defaultRange() {
  return { start: "2026-10-01", end: new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date()) };
}

export function CalltouchReport({ seo = false }) {
  const [range, setRange] = useState(defaultRange);
  const [interval, setIntervalMode] = useState("week");
  const [metric, setMetric] = useState("calls");
  const [sources, setSources] = useState([]);
  const [rawSources, setRawSources] = useState([]);
  const [cities, setCities] = useState([]);
  const [rawOptions, setRawOptions] = useState([]);
  const [cityOptions, setCityOptions] = useState([]);
  const [campaigns, setCampaigns] = useState([]);
  const [groups, setGroups] = useState([]);
  const [dayTypes, setDayTypes] = useState(["workdays", "weekends"]);
  const [campaignOptions, setCampaignOptions] = useState([]);
  const [groupOptions, setGroupOptions] = useState([]);
  const [exporting, setExporting] = useState(false);
  const [options, setOptions] = useState([]);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [refreshError, setRefreshError] = useState("");
  const [running, setRunning] = useState(false);
  const [revision, setRevision] = useState(0);
  const [reset, setReset] = useState(0);
  const refreshUrl = `/v1/${seo ? "seo" : "context"}/refresh/`;
  useEffect(() => {
    let active = true;
    let timer;
    async function check() {
      try {
        const { data: job } = await api.get(refreshUrl + "state/?page=calltouch");
        if (!active) return;
        if (job.status === "running") {
          setRunning(true);
          timer = setTimeout(check, 2500);
        } else if (running) {
          setRunning(false);
          if (job.status === "failed") setRefreshError(job.message);
          setRevision((n) => n + 1);
        }
      } catch {
        if (active && running) {
          setRefreshError("Не удалось проверить состояние обновления.");
          timer = setTimeout(check, 5000);
        }
      }
    }
    check();
    return () => { active = false; clearTimeout(timer); };
  }, [refreshUrl, running]);
  const [launching, setLaunching] = useState(false);
  async function refresh() {
    setLaunching(true);
    setRefreshError("");
    try {
      const { data: job } = await api.post(refreshUrl + "?page=calltouch");
      if (job.status === "running") setRunning(true);
      else if (job.status === "failed") setRefreshError(job.message);
      else setRevision((n) => n + 1);
    } catch (err) {
      setRefreshError(err.response?.data?.detail || "Не удалось запустить обновление Calltouch.");
    } finally { setLaunching(false); }
  }
  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    const get = seo ? getSeoReport : getContextReport;
    get("calltouch", { date_from: range.start, date_to: range.end, grain: seo ? "month" : "day", sources, raw_sources: rawSources, cities, campaigns, groups, day_types: seo ? [] : dayTypes })
      .then((result) => { if (active) {
        setData(result); setOptions(result.sources || []);
        setRawOptions(result.raw_sources || []); setCityOptions(result.cities || []);
        setCampaignOptions(result.campaigns || []); setGroupOptions(result.ad_groups || []);
      } })
      .catch((err) => { if (active) setError(String(err.response?.data?.detail || err.response?.data || "Не удалось загрузить данные Calltouch.")); });
    return () => { active = false; };
  }, [range, sources, rawSources, cities, campaigns, groups, dayTypes, seo, revision]);
  async function download() {
    setExporting(true);
    setRefreshError("");
    try {
      const params = new URLSearchParams({ download: "xlsx", date_from: range.start, date_to: range.end, grain: seo ? "month" : "day" });
      for (const [field, values] of Object.entries({ sources, raw_sources: rawSources, cities, campaigns, groups, day_types: seo ? [] : dayTypes })) {
        values.forEach((name) => params.append(field, name));
      }
      const response = await api.get(`/v1/${seo ? "seo" : "context"}/reports/calltouch/`, { params, responseType: "blob" });
      const url = URL.createObjectURL(response.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = `Calltouch_${seo ? "SEO" : "Контекст"}_${range.start}_${range.end}.xlsx`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { setRefreshError("Не удалось выгрузить таблицу Calltouch."); }
    finally { setExporting(false); }
  }
  const dims = data?.dimensions || {};
  const updated = data?.updated ? new Date(data.updated).toLocaleString("ru-RU", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow",
  }) : "–";
  const channelHint = "Используемый канал: " + (seo ? "organic" : "cpc");
  return <><section className="seo-page-heading"><h2>Данные Calltouch <FloatingHelp label={channelHint}>{channelHint}</FloatingHelp></h2></section>
    <section className="seo-filters ct-filters" data-last-updated={data?.updated || ""}><div className="seo-toolbar">
    <button type="button" disabled={!data?.updated || exporting} onClick={download}>{exporting ? "Экспорт…" : "Экспорт"}</button>
    <button type="button" disabled={launching || running} title={data?.updated ? `Данные актуальны на: ${updated} МСК` : "Данные ещё не обновлялись"} onClick={refresh}>
      {launching || running ? "Обновление…" : "Обновить"}</button>
    <button type="button" onClick={() => { setRange(defaultRange()); setIntervalMode("week"); setMetric("calls"); setSources([]); setRawSources([]); setCities([]); setCampaigns([]); setGroups([]); setDayTypes(["workdays", "weekends"]); setReset((n) => n + 1); }}>Очистить</button>
    </div><div className="seo-filter-grid">
    <AnalyticsSingleSelect label="Показатель" options={metrics.map(([id, name]) => ({ id, name }))} value={metric} onChange={setMetric} />
    <DashboardMultiSelect label={seo ? "Поисковая система" : "Источник"} options={options} selected={sources}
      onApply={(values) => { setSources(values); setRawSources([]); setCities([]); setCampaigns([]); setGroups([]); }} />
    {seo && <><DashboardMultiSelect label="Источник" options={rawOptions} selected={rawSources}
      onApply={(values) => { setRawSources(values); setCities([]); }} />
      <DashboardMultiSelect label="Города" options={cityOptions} selected={cities} onApply={setCities} /></>}
    {!seo && <><DashboardMultiSelect label="Название кампании" options={campaignOptions} selected={campaigns}
      onApply={(values) => { setCampaigns(values); setGroups([]); }} />
      <DashboardMultiSelect label="Группа объявлений" options={groupOptions} selected={groups} onApply={setGroups} />
      <DayTypeToggle value={dayTypes} onChange={setDayTypes} /></>}
    <DateRangePicker start={range.start} end={range.end} onChange={setRange} />
    </div></section>{refreshError && <p role="alert">{refreshError}</p>}{error ? <p role="alert">{error}</p> : !data ? <LoadingBlock />
      : !data.updated ? <p>Данные Calltouch ещё не загружены.</p> : <>
        <section className="seo-cards ct-cards">{metrics.map(([key, name]) => <article className="seo-card" key={key}>
          <span>{name}</span><strong>{money(key) ? wholeRubles.format(data.total[key]) + " ₽" : value(key, data.total[key])}</strong></article>)}</section>
        {data.series.length === 0 ? <p>За выбранный период данных нет.</p> : <section key={reset} className={`seo-report-grid calltouch-report-grid ${seo ? "ct-seo" : "ct-context"}`}>
          <RegionPie title={seo ? "Города" : "Устройства"} metric={metric}
            rows={(dims[seo ? "city" : "device"] || []).map((row) => ({ ...row, dimensions: [{ name: row.name }] }))} />
          <SeriesChart title={seo ? "Динамика показателя по поисковым системам" : "Динамика показателя"}
            headerAction={!seo && <div className="ct-chart-interval" role="group" aria-label="Группировка динамики">
              {chartIntervals.map(([id, label]) => <button type="button" key={id} aria-pressed={interval === id}
                onClick={() => setIntervalMode(id)}>{label}</button>)}
            </div>}
            series={seo ? (sources.length ? sources : options).map((name) => ({
              name, points: data.series.map((point) => ({ period: point.period, [metric]: point.sources[name]?.[metric] || 0 })),
            })) : [{ name: metrics.find(([id]) => id === metric)[1], points: contextDynamics(data.series, metric, interval) }]}
            metric={metric} normalizeNames={false} sparseLabels includeFirstLabel daily={!seo && interval !== "month"} defaultHiddenNames={seo ? ["Прочие"] : []} />
          <Table title={seo ? "Страницы входа" : "Кампании и группы объявлений"} rows={seo ? dims.landing : dims.campaign}
            groups={seo ? undefined : data.groups} total={data.total} />
        </section>}</>}</>;
}
