import { useState } from "react";
import { api } from "./api";

export default function AuthPage({ onAuthenticated, initialError = "" }) {
  const [mode, setMode] = useState("welcome");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (mode === "register" && password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setLoading(true);
    try {
      const endpoint = mode === "register" ? "/api/auth/register" : "/api/auth/login";
      const payload = mode === "register"
        ? { fullName, email, password }
        : { email, password };
      const response = await api.post(endpoint, payload);
      onAuthenticated(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to connect to VeriSense.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-shell">
      <section className="auth-card">
        <p className="eyebrow">AI-assisted media literacy</p>
        <h1>VeriSense</h1>
        <p className="auth-description">
          Check claims, understand persuasion tactics, and build confidence in evaluating information.
        </p>

        {initialError && <p className="error-message" role="alert">{initialError}</p>}
        {error && <p className="error-message" role="alert">{error}</p>}

        {mode === "welcome" ? (
          <div className="auth-actions">
            <button type="button" className="primary-button" onClick={() => setMode("register")}>
              Create an account
            </button>
            <button type="button" className="secondary-button" onClick={() => setMode("login")}>
              Log in
            </button>
          </div>
        ) : (
          <>
            <h2>{mode === "register" ? "Create your account" : "Welcome back"}</h2>
            <form className="auth-form" onSubmit={handleSubmit}>
              {mode === "register" && (
                <div className="field-block">
                  <label htmlFor="full-name">Full name</label>
                  <input
                    id="full-name"
                    className="field-control"
                    type="text"
                    autoComplete="name"
                    maxLength={120}
                    value={fullName}
                    onChange={(event) => setFullName(event.target.value)}
                    required
                  />
                </div>
              )}
              <div className="field-block">
                <label htmlFor="email">Email</label>
                <input
                  id="email"
                  className="field-control"
                  type="email"
                  autoComplete="email"
                  maxLength={254}
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  required
                />
              </div>
              <div className="field-block">
                <label htmlFor="password">Password</label>
                <input
                  id="password"
                  className="field-control"
                  type="password"
                  autoComplete={mode === "register" ? "new-password" : "current-password"}
                  minLength={8}
                  maxLength={128}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                />
              </div>
              {mode === "register" && (
                <div className="field-block">
                  <label htmlFor="confirm-password">Confirm password</label>
                  <input
                    id="confirm-password"
                    className="field-control"
                    type="password"
                    autoComplete="new-password"
                    minLength={8}
                    maxLength={128}
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                    required
                  />
                </div>
              )}
              <button type="submit" className="primary-button" disabled={loading}>
                {loading ? "Please wait..." : mode === "register" ? "Register" : "Log in"}
              </button>
            </form>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setError("");
                setMode(mode === "register" ? "login" : "register");
              }}
            >
              {mode === "register" ? "Already have an account? Log in" : "New to VeriSense? Create an account"}
            </button>
            <button type="button" className="text-button back-button" onClick={() => setMode("welcome")}>
              Back
            </button>
          </>
        )}
      </section>
    </main>
  );
}
