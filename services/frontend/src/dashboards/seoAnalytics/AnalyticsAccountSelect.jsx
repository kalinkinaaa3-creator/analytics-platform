import { DashboardMultiSelect } from "../../components/DashboardMultiSelect";

export function AnalyticsSingleSelect({ label, options, value, onChange, emptyLabel }) {
  const current = options.find((item) => item.id === value);
  return <DashboardMultiSelect single label={label} options={options.map((item) => item.name)}
    selected={current ? [current.name] : []} emptyLabel={emptyLabel}
    onApply={([name]) => { const item = options.find((option) => option.name === name); if (item) onChange(item.id); }} />;
}

export function AnalyticsAccountSelect({ value = "all", onChange, seo = false }) {
  const options = [
    { id: "iplast", name: "Айпласт" },
    { id: "market", name: seo ? "Селектмаркет" : "Маркет" },
  ];
  const selected = options.filter((item) => item.id === value).map((item) => item.name);
  return <DashboardMultiSelect label="Кабинет" options={options.map((item) => item.name)} selected={selected} onApply={(names) => onChange(names.length === 1 ? options.find((item) => item.name === names[0]).id : "all")} />;
}
