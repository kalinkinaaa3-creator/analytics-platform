export function GoalName({ name }) {
  const suffix = / · (Айпласт|Селектмаркет)$/.exec(name);
  if (!suffix) return name;
  return <>{name.slice(0, suffix.index)}<small className="analytics-goal-account">{suffix[0]}</small></>;
}
