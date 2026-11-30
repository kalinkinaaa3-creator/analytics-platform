import { DashboardMultiSelect } from "../../components/DashboardMultiSelect";

export function AnalyticsSingleSelect({ label, options, value, onChange, emptyLabel }) {
  const current = options.find((item) => item.id === value);
  return <DashboardMultiSelect single label={label} options={options.map((item) => item.name)}
    selected={current ? [current.name] : []} emptyLabel={emptyLabel}
    onApply={([name]) => { const item = options.find((option) => option.name === name); if (item) onChange(item.id); }} />;
}

export function AnalyticsAccountSelect({ value = "all", onChange, seo = false }) {
  const options = [
    { id: "all", name: "Суммарно" },
    { id: "iplast", name: "Айпласт" },
    { id: "market", name: seo ? "СЕЛЕКТМАРКЕТ" : "Маркет" },
  ];
  return <AnalyticsSingleSelect label="Кабинет" options={options} value={value} onChange={onChange} />;
}
