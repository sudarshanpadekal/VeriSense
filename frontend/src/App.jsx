import { useEffect, useState } from "react";
import AnalysisCard from "./AnalysisCard";
import AuthPage from "./AuthPage";
import HistoryPage from "./HistoryPage";
import ProfilePage from "./ProfilePage";
import { api } from "./api";
import "./App.css";

const SAMPLE_POSTS = [
  "BREAKING: A new herbal detox tea removes 100% of microplastics and heavy metals from your bloodstream in 7 days! Doctors don't want you to know this.",
  "Guaranteed 45% monthly returns with zero risk using our new AI crypto arbitrage bot. Limited spots left—DM to double your capital in 30 days!",
  "Phase 3 clinical trial results published in NEJM show mRNA-based personalized cancer vaccines reduced recurrence risk by 44% when combined with immunotherapy.",
  "The ruling party's upcoming election manifesto is the only way to save our nation's economy from total collapse!",
  "True spiritual enlightenment can only be achieved by following our temple's sacred fasting rituals every Monday."
];

export default function App() {
  const [user, setUser] = useState(null);
  const [editingProfile, setEditingProfile] = useState(false);
  const [loadingSession, setLoadingSession] = useState(true);
  const [sessionError, setSessionError] = useState("");

  useEffect(() => {
    api.get("/api/auth/me")
      .then((response) => setUser(response.data))
      .catch((requestError) => {
        if (requestError.response?.status !== 401) {
          setSessionError(requestError.response?.data?.detail || "Unable to connect to VeriSense.");
        }
      })
      .finally(() => setLoadingSession(false));
  }, []);

  if (loadingSession) {
    return <main className="auth-shell"><p className="loading-message">Loading VeriSense...</p></main>;
  }

  if (!user) {
    return (
      <AuthPage
        initialError={sessionError}
        onAuthenticated={(authenticatedUser) => {
          setSessionError("");
          setUser(authenticatedUser);
        }}
      />
    );
  }

  if (!user.profileComplete || editingProfile) {
    return (
      <ProfilePage
        user={user}
        onSaved={(updatedUser) => {
          setUser(updatedUser);
          setEditingProfile(false);
        }}
        onCancel={user.profileComplete ? () => setEditingProfile(false) : undefined}
      />
    );
  }

  return (
    <Dashboard
      user={user}
      sessionError={sessionError}
      onEditProfile={() => setEditingProfile(true)}
      onLogout={async () => {
        try {
          await api.post("/api/auth/logout");
          setUser(null);
          setSessionError("");
        } catch (requestError) {
          setSessionError(requestError.response?.data?.detail || "Unable to log out. Please try again.");
        }
      }}
    />
  );
}

function Dashboard({ user, sessionError, onEditProfile, onLogout }) {
  const [mode, setMode] = useState("manual");
  const [handle, setHandle] = useState("science.org");
  const [manualText, setManualText] = useState(SAMPLE_POSTS.join("\n\n"));
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [historyWarning, setHistoryWarning] = useState("");
  const [section, setSection] = useState("dashboard");

  const handleAnalyze = async () => {
    setLoading(true);
    setError("");
    setHistoryWarning("");
    setResult(null);
    try {
      let response;
      const requestConfig = { headers: { "Idempotency-Key": crypto.randomUUID() } };
      if (mode === "bluesky") {
        response = await api.post(
          "/api/scan/bluesky",
          { handle, limit: 10 },
          requestConfig,
        );
      } else {
        const posts = manualText.split("\n\n").filter((post) => post.trim());
        response = await api.post("/api/scan/manual", { posts }, requestConfig);
      }
      setResult(response.data);
      if (response.headers["x-analysis-history-saved"] === "false") {
        setHistoryWarning("Analysis completed, but could not be saved to My Activity.");
      }
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Failed to connect to VeriSense backend.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Misinfo detection pipeline</p>
          <h1>VeriSense</h1>
        </div>
        <div className="account-menu">
          <span className="version-pill">Prototype v0.1</span>
          <span className="account-name">{user.fullName}</span>
          <button type="button" className="header-button" onClick={onEditProfile}>Profile</button>
          <button type="button" className="header-button" onClick={onLogout}>Log out</button>
        </div>
      </header>

      {sessionError && <p className="error-message" role="alert">{sessionError}</p>}
      <nav className="activity-nav" aria-label="Main sections">
        <button
          type="button"
          className={section === "dashboard" ? "mode-button active" : "mode-button"}
          onClick={() => setSection("dashboard")}
        >
          Dashboard
        </button>
        <button
          type="button"
          className={section === "activity" ? "mode-button active" : "mode-button"}
          onClick={() => setSection("activity")}
        >
          My Activity
        </button>
      </nav>

      {section === "activity" ? (
        <HistoryPage />
      ) : (
        <>
          <p className="subtitle">
            AI-Assisted Misinformation Analysis &amp; Media Literacy Pipeline (Strictly Science &amp; Finance)
          </p>

          <div className="mode-toggle" aria-label="Analysis mode selector">
            <button
              type="button"
              className={mode === "manual" ? "mode-button active" : "mode-button"}
              onClick={() => setMode("manual")}
            >
              Sample / Pasted Feed
            </button>
            <button
              type="button"
              className={mode === "bluesky" ? "mode-button active" : "mode-button"}
              onClick={() => setMode("bluesky")}
            >
              Scan Bluesky Account
            </button>
          </div>

          <div className="panel">
            {mode === "bluesky" ? (
              <div className="field-block">
                <label htmlFor="handle-input">Bluesky handle</label>
                <input
                  id="handle-input"
                  className="field-control"
                  type="text"
                  value={handle}
                  onChange={(event) => setHandle(event.target.value)}
                  placeholder="e.g. nasa.bsky.social or science.org"
                />
              </div>
            ) : (
              <div className="field-block">
                <label htmlFor="manual-input">Posts to analyze</label>
                <textarea
                  id="manual-input"
                  className="field-control textarea-control"
                  rows={8}
                  value={manualText}
                  onChange={(event) => setManualText(event.target.value)}
                  placeholder="Separate posts with a blank line..."
                />
              </div>
            )}

            <button type="button" className="primary-button" onClick={handleAnalyze} disabled={loading}>
              {loading ? "Scanning & Verifying..." : "Run VeriSense Pipeline"}
            </button>
          </div>

          {error && <p className="error-message">{error}</p>}
          {historyWarning && <p className="warning-message" role="status">{historyWarning}</p>}

          {result && (
            <div className="results-section">
              <div className="summary-grid">
                <div className="summary-card">
                  <span className="summary-label">Total Scanned</span>
                  <strong>{result.summary.total_scanned}</strong>
                </div>
                <div className="summary-card success">
                  <span className="summary-label">Eligible</span>
                  <strong>{result.summary.eligible_count}</strong>
                </div>
                <div className="summary-card danger">
                  <span className="summary-label">Excluded</span>
                  <strong>{result.summary.excluded_count}</strong>
                </div>
              </div>

              <h2 className="results-heading">Eligible Claims Analyzed</h2>
              {result.eligible_posts.map((item, index) => (
                <AnalysisCard
                  key={`${item.post_id || "post"}-${index}`}
                  item={item}
                />
              ))}

              {result.excluded_posts.length > 0 && (
                <>
                  <h3 className="filtered-heading">Filtered Out (Strict Scope Enforcement)</h3>
                  {result.excluded_posts.map((excluded, index) => (
                    <div key={index} className="excluded-item">
                      <span className="excluded-domain">[{excluded.domain}]</span> {excluded.text}
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
