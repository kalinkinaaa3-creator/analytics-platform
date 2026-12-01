export function sortRows(rows, sort, getter = (row, key) => row[key]) {
  if (!sort.key) return rows;
  return rows.map((row, index) => ({ row, index })).sort((left, right) => {
    const rawA = getter(left.row, sort.key); const rawB = getter(right.row, sort.key);
    const a = Number(rawA); const b = Number(rawB);
    const aValid = rawA !== null && rawA !== undefined && Number.isFinite(a); const bValid = rawB !== null && rawB !== undefined && Number.isFinite(b);
    let result;
    if (aValid && bValid) result = a - b;
    else if (aValid !== bValid) result = aValid ? -1 : 1;
    else result = String(rawA ?? "").localeCompare(String(rawB ?? ""), "ru", { numeric: true, sensitivity: "base" });
    return result === 0 ? left.index - right.index : result * (sort.direction === "asc" ? 1 : -1);
  }).map(({ row }) => row);
}

export function SortHeader({ label, sortKey, sort, setSort, className = "", marker = null, defaultDirection = "asc", master = null }) {
  const active = sort.key === sortKey;
  const toggle = () => setSort((old) => old.key === sortKey ? { key: sortKey, direction: old.direction === "desc" ? "asc" : "desc" } : { key: sortKey, direction: defaultDirection });
  return <th className={className}><div className="context-head-actions">{master}<button type="button" className={`context-sort ${active ? "is-active" : ""}`} onClick={toggle}>{marker}{label}<i className="context-sort-arrow">{active ? (sort.direction === "asc" ? "↑" : "↓") : "↕"}</i></button></div></th>;
}
