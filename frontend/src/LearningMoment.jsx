import { useEffect, useState } from "react";
import { api } from "./api";

function imageUrl(reference) {
  if (!reference) return "";
  if (/^https?:\/\//i.test(reference)) return reference;
  return `${api.defaults.baseURL}${reference}`;
}

export default function LearningMoment({ item }) {
  const analysisId = item.analysisId;
  const [moment, setMoment] = useState(
    item.learningMoment || (analysisId ? { status: "generating" } : null),
  );
  const [retryError, setRetryError] = useState("");

  useEffect(() => {
    if (!analysisId) return undefined;
    if (moment?.status === "completed" || moment?.status === "failed") return undefined;

    let active = true;
    let timer;
    const poll = async () => {
      try {
        const response = await api.get(
          `/api/learning-moments/${encodeURIComponent(analysisId)}`,
        );
        if (!active) return;
        setMoment(response.data);
        if (response.data.status !== "completed" && response.data.status !== "failed") {
          timer = window.setTimeout(poll, 2500);
        }
      } catch {
        if (active) timer = window.setTimeout(poll, 2500);
      }
    };

    poll();
    return () => {
      active = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [analysisId, moment?.status]);

  if (!moment) return null;

  if (moment.status === "generating" || moment.status === "generating_image") {
    return (
      <section className="learning-moment learning-moment-loading" aria-live="polite">
        <span className="learning-moment-label">Personalised Learning</span>
        <p>{moment.status === "generating_image" ? "Creating your cartoon..." : "Preparing the educational lesson..."}</p>
      </section>
    );
  }

  if (moment.status === "failed") {
    return (
      <section className="learning-moment learning-moment-failed" aria-live="polite">
        <span className="learning-moment-label">Personalised Learning</span>
        <p>{moment.error || "The Learning Moment could not be generated, but your analysis is complete."}</p>
        {retryError && <p role="alert">{retryError}</p>}
        {analysisId && (
          <button
            type="button"
            className="secondary-button"
            onClick={async () => {
              setRetryError("");
              setMoment({ status: "generating" });
              try {
                const response = await api.post(
                  `/api/learning-moments/${encodeURIComponent(analysisId)}/retry`,
                );
                setMoment(response.data);
              } catch (requestError) {
                setRetryError(
                  requestError.response?.data?.detail || "Unable to retry the Learning Moment.",
                );
                setMoment((current) => ({ ...current, status: "failed" }));
              }
            }}
          >
            Retry Learning Moment
          </button>
        )}
      </section>
    );
  }

  if (moment.status !== "completed") return null;

  return (
    <section className="learning-moment">
      <span className="learning-moment-label">Personalised Learning</span>
      {moment.title && <h3 className="learning-moment-title">{moment.title}</h3>}
      {moment.imageReference && (
        <img
          className="learning-moment-image"
          src={imageUrl(moment.imageReference)}
          alt={`Educational cartoon: ${moment.title || "Learning Moment"}`}
        />
      )}
      <div className="learning-moment-copy">
        {moment.explanation && (
          <p><strong>The lesson:</strong> {moment.explanation}</p>
        )}
        {moment.takeaway && (
          <p className="learning-moment-takeaway"><strong>Takeaway:</strong> {moment.takeaway}</p>
        )}
        {moment.manipulationTechnique && moment.manipulationTechnique !== "None detected" && (
          <p><strong>Manipulation technique:</strong> {moment.manipulationTechnique}</p>
        )}
      </div>
    </section>
  );
}
