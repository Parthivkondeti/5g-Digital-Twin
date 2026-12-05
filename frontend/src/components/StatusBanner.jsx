export default function StatusBanner({ loading, error, loadingText = "Loading…" }) {
  if (loading) return <div className="banner loading">{loadingText}</div>;
  if (error) return <div className="banner error">{error}</div>;
  return null;
}
