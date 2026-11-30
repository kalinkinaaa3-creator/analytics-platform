export function AnalyticsAccountSelect({ value = "all", onChange, seo = false }) {
  return <label className="analytics-select"><span>Кабинет</span>
    <select aria-label="Кабинет" value={value} onChange={(event) => onChange(event.target.value)}>
      <option value="all">Суммарно</option>
      <option value="iplast">Айпласт</option>
      <option value="market">{seo ? "СЕЛЕКТМАРКЕТ" : "Маркет"}</option>
    </select>
  </label>;
}

export function AnalyticsScopeNote({ account = "all", seo = false }) {
  return <p className="analytics-scope-note">
    {account === "all" ? <>Данные «Маркета» — с 01.09.2026; до этой даты учитывается только «Айпласт».
      {seo && <> Посетители суммируются по счётчикам: один человек может учитываться на обоих сайтах. «Все цели (Old)» — только «Айпласт».</>}</>
      : account === "market" ? "История «Маркета» начинается с 01.09.2026." : null}
  </p>;
}
