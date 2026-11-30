import { useState } from "react";
import { api } from "./api";

export default function ProfilePage({ user, onSaved, onCancel }) {
  const [fullName, setFullName] = useState(user.fullName || "");
  const [age, setAge] = useState(user.profile?.age ?? "");
  const [gender, setGender] = useState(user.profile?.gender || "");
  const [occupation, setOccupation] = useState(user.profile?.occupation || "");
  const [educationLevel, setEducationLevel] = useState(user.profile?.educationLevel || "");
  const [country, setCountry] = useState(user.profile?.country || "");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const response = await api.put("/api/profile", {
        fullName,
        age: age === "" ? null : Number(age),
        gender: gender || null,
        occupation,
        educationLevel,
        country,
      });
      onSaved(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to save your profile.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-shell">
      <section className="auth-card profile-card">
        <p className="eyebrow">{user.profileComplete ? "Your VeriSense account" : "One last step"}</p>
        <h1>{user.profileComplete ? "Edit your profile" : "Set up your profile"}</h1>
        <p className="auth-description">
          {user.profileComplete
            ? "Update your details whenever you like."
            : "Add a few details to personalize your VeriSense experience."}
        </p>
        {error && <p className="error-message" role="alert">{error}</p>}
        <form className="auth-form profile-form" onSubmit={handleSubmit}>
          <div className="field-block">
            <label htmlFor="profile-name">Full name</label>
            <input
              id="profile-name"
              className="field-control"
              type="text"
              autoComplete="name"
              maxLength={120}
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              required
            />
          </div>
          <div className="profile-fields">
            <div className="field-block">
              <label htmlFor="profile-age">Age <span className="optional-label">Optional</span></label>
              <input
                id="profile-age"
                className="field-control"
                type="number"
                min="1"
                max="120"
                value={age}
                onChange={(event) => setAge(event.target.value)}
              />
            </div>
            <div className="field-block">
              <label htmlFor="profile-gender">Gender <span className="optional-label">Optional</span></label>
              <select
                id="profile-gender"
                className="field-control"
                value={gender}
                onChange={(event) => setGender(event.target.value)}
              >
                <option value="">Prefer not to say</option>
                <option value="Woman">Woman</option>
                <option value="Man">Man</option>
                <option value="Non-binary">Non-binary</option>
                <option value="Self-describe">Self-describe</option>
              </select>
            </div>
          </div>
          <div className="field-block">
            <label htmlFor="profile-occupation">Occupation</label>
            <input
              id="profile-occupation"
              className="field-control"
              type="text"
              maxLength={120}
              value={occupation}
              onChange={(event) => setOccupation(event.target.value)}
              required
            />
          </div>
          <div className="field-block">
            <label htmlFor="profile-education">Education level</label>
            <select
              id="profile-education"
              className="field-control"
              value={educationLevel}
              onChange={(event) => setEducationLevel(event.target.value)}
              required
            >
              <option value="" disabled>Select education level</option>
              <option value="Secondary school">Secondary school</option>
              <option value="High school">High school</option>
              <option value="Vocational / trade">Vocational / trade</option>
              <option value="Undergraduate">Undergraduate</option>
              <option value="Graduate">Graduate</option>
              <option value="Postgraduate">Postgraduate</option>
              <option value="Other">Other</option>
            </select>
          </div>
          <div className="field-block">
            <label htmlFor="profile-country">Country</label>
            <input
              id="profile-country"
              className="field-control"
              type="text"
              autoComplete="country-name"
              maxLength={100}
              value={country}
              onChange={(event) => setCountry(event.target.value)}
              required
            />
          </div>
          <div className="profile-actions">
            {onCancel && (
              <button type="button" className="secondary-button" onClick={onCancel}>
                Cancel
              </button>
            )}
            <button type="submit" className="primary-button" disabled={loading}>
              {loading ? "Saving..." : "Save profile"}
            </button>
          </div>
        </form>
      </section>
    </main>
  );
}
