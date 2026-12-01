export function LoadingBlock() {
  return <div className="global-spinner-overlay show" role="status"><div className="spinner-container">
    <div className="infinite-spinner" /><div className="spinner-text">Загрузка данных...</div>
  </div></div>;
}
