import LearningMoment from "./LearningMoment";

function formatDate(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function EvidenceList({ title, evidence }) {
  if (!Array.isArray(evidence) || evidence.length === 0) return null;

  return (
    <div className="references-block">
      <strong>{title}</strong>
      <ul>
        {evidence.map((item, index) => {
          const entry = typeof item === "string" ? { title: item } : item;
          return (
            <li key={`${entry.url || entry.title || "evidence"}-${index}`}>
              {entry.url ? (
                <a href={entry.url} target="_blank" rel="noreferrer">
                  {entry.title || entry.source || entry.url}
                </a>
              ) : (
                entry.title || entry.source || JSON.stringify(entry)
              )}
              {entry.source && <span className="evidence-source"> ({entry.source})</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export default function AnalysisCard({ item }) {
  const analysis = item.analysis || {};
  const postText = item.postText ?? item.text ?? "";
  const evidenceLinks = item.evidenceLinks ?? item.evidence_links ?? [];
  const techniques = analysis.manipulation_techniques
    ?? item.manipulationTechniques
    ?? [];
  const analyzedAt = formatDate(item.analyzedAt);
  const postedAt = formatDate(item.originalPostedAt ?? item.created_at);
  const highlightedPhrases = item.highlightedPhrases
    ?? analysis.highlighted_phrases
    ?? [];
  const supportingEvidence = item.supportingEvidence
    ?? analysis.supporting_evidence
    ?? [];
  const contradictingEvidence = item.contradictingEvidence
    ?? analysis.contradicting_evidence
    ?? [];
  const hasPersonalisedLearning = item.learningMoment?.status !== "not_requested"
    && Boolean(item.analysisId || item.learningMoment);

  return (
    <article className="result-card">
      <div className={`analysis-learning-layout${hasPersonalisedLearning ? " has-personalised-learning" : ""}`}>
        <div className="analysis-main">
          <div className="result-meta">
            {(item.domain || analysis.domain) && (
              <span className="domain-badge">{item.domain || analysis.domain}</span>
            )}
            {analysis.verdict && (
              <span className="verdict-badge">Verdict: {analysis.verdict}</span>
            )}
            {item.author && <span className="history-meta">{item.author}</span>}
            {analyzedAt && <span className="history-meta">Analyzed {analyzedAt}</span>}
            {postedAt && <span className="history-meta">Posted {postedAt}</span>}
          </div>

          <p className="quoted-text">{postText}</p>
          {item.postUrl && (
            <p className="history-original-link">
              <a href={item.postUrl} target="_blank" rel="noreferrer">View original post</a>
            </p>
          )}

          <div className="detail-list">
            {analysis.extracted_claim && (
              <p><strong>Extracted Claim:</strong> {analysis.extracted_claim}</p>
            )}
            {highlightedPhrases.length > 0 && (
              <p><strong>Highlighted Phrases:</strong> {highlightedPhrases.join(", ")}</p>
            )}
            {techniques.length > 0 && (
              <p><strong>Influence / Manipulation Tactics:</strong> {techniques.join(", ")}</p>
            )}
            {analysis.explanation && (
              <p><strong>Educational Explanation:</strong> {analysis.explanation}</p>
            )}
          </div>

          <EvidenceList title="Supporting Evidence" evidence={supportingEvidence} />
          <EvidenceList title="Contradicting Evidence" evidence={contradictingEvidence} />
          <EvidenceList
            title="Retrieved Evidence and Sources"
            evidence={evidenceLinks}
          />
        </div>

        {hasPersonalisedLearning && <LearningMoment item={item} />}
      </div>
    </article>
  );
}
