import { useEffect, useState } from "react";
import AnalysisCard from "./AnalysisCard";
import { api } from "./api";

const PAGE_SIZE = 25;

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export default function HistoryPage() {
  const [items, setItems] = useState([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [selectedAnalysis, setSelectedAnalysis] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const loadPage = async (offset, append) => {
    setError("");
    if (append) setLoadingMore(true);
    else setLoading(true);

    try {
      const response = await api.get("/api/history", {
        params: { limit: PAGE_SIZE, offset },
      });
      setItems((current) => append
        ? [...current, ...response.data.items]
        : response.data.items);
      setHasMore(response.data.hasMore);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to load your analysis history.");
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    let active = true;
    api.get("/api/history", { params: { limit: PAGE_SIZE, offset: 0 } })
      .then((response) => {
        if (!active) return;
        setItems(response.data.items);
        setHasMore(response.data.hasMore);
      })
      .catch((requestError) => {
        if (active) {
          setError(requestError.response?.data?.detail || "Unable to load your analysis history.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const openAnalysis = async (analysisId) => {
    setError("");
    setLoadingDetail(true);
    try {
      const response = await api.get(`/api/history/${encodeURIComponent(analysisId)}`);
      setSelectedAnalysis(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to load this saved analysis.");
    } finally {
      setLoadingDetail(false);
    }
  };

  if (selectedAnalysis) {
    return (
      <section className="history-section">
        <button
          type="button"
          className="secondary-button history-back"
          onClick={() => setSelectedAnalysis(null)}
        >
          Back to My Activity
        </button>
        <h2 className="results-heading">Saved Analysis</h2>
        <AnalysisCard item={selectedAnalysis} />
      </section>
    );
  }

  return (
    <section className="history-section">
      <h2 className="results-heading">My Activity</h2>
      <p className="history-description">Your previously analyzed Science and Finance posts.</p>
      {error && <p className="error-message" role="alert">{error}</p>}
      {loadingDetail && <p className="loading-message">Loading saved analysis...</p>}
      {loading && <p className="loading-message">Loading your history...</p>}
      {!loading && items.length === 0 && !error && (
        <div className="empty-history">
          <p>No saved analyses yet.</p>
          <p>Analyze a Science or Finance post and it will appear here.</p>
        </div>
      )}

      <div className="history-list">
        {items.map((item) => (
          <button
            type="button"
            className="history-item"
            key={item.id}
            onClick={() => openAnalysis(item.id)}
            disabled={loadingDetail}
          >
            <span className="history-item-top">
              <span className="result-meta">
                <span className="domain-badge">{item.domain}</span>
                <span className="verdict-badge">Verdict: {item.verdict}</span>
              </span>
              <span className="history-date">{formatDate(item.analyzedAt)}</span>
            </span>
            <span className="history-preview">{item.postText}</span>
            {item.author && <span className="history-author">{item.author}</span>}
            {item.manipulationTechniques?.length > 0 && (
              <span className="history-techniques">
                Techniques: {item.manipulationTechniques.join(", ")}
              </span>
            )}
          </button>
        ))}
      </div>

      {hasMore && (
        <button
          type="button"
          className="secondary-button history-load-more"
          onClick={() => loadPage(items.length, true)}
          disabled={loadingMore}
        >
          {loadingMore ? "Loading..." : "Load more"}
        </button>
      )}
    </section>
  );
}
