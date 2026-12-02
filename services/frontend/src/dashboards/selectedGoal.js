export function selectedGoal(goals, preferredId) {
  return goals.find((goal) => goal.id === preferredId) ?? goals[0];
}
