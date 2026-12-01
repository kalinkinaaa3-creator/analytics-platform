export function DayTypeToggle({ value = [], onChange }) {
  const toggle = (key) => { const selected = new Set(value); if (selected.has(key)) { if (selected.size > 1) selected.delete(key); } else selected.add(key); onChange(["workdays", "weekends"].filter((item) => selected.has(item))); };
  return <fieldset className="context-day-types"><legend>Режим</legend><button type="button" className={value.includes("workdays") ? "is-active" : ""} aria-pressed={value.includes("workdays")} onClick={() => toggle("workdays")}>Рабочие</button><button type="button" className={value.includes("weekends") ? "is-active" : ""} aria-pressed={value.includes("weekends")} onClick={() => toggle("weekends")}>Выходные</button></fieldset>;
}
