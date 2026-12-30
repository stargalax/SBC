import { useEffect, useState } from "react";

const API_BASE = "https://sbc-xzl7.onrender.com";

export default function App() {
  const [leads, setLeads] = useState([]);
  const [loadingLeads, setLoadingLeads] = useState(true);
  const [selectedLead, setSelectedLead] = useState(null);
  const [result, setResult] = useState(null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  const [usage, setUsage] = useState(null);

  function fetchUsage() {
    fetch(`${API_BASE}/api/usage`)
      .then((res) => res.json())
      .then((data) => setUsage(data))
      .catch(() => { });
  }
  useEffect(() => {
    fetchUsage();
    fetch(`${API_BASE}/api/leads?min_score=0`)
      .then((res) => res.json())
      .then((data) => setLeads(data.leads || []))
      .catch(() => setError("Could not load leads from FastAPI. Make sure backend is running on port 8000."))
      .finally(() => setLoadingLeads(false));
  }, []);

  async function openLeadPage(lead) {
    setSelectedLead(lead);
    setResult(null);
    setError("");
    setGenerating(true);

    try {
      const res = await fetch(`${API_BASE}/api/research`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          company_name: lead.company_name,
          domain: lead.source_url || "",
          signal_context: lead.reason || "",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to generate outreach");
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  function goBack() {
    setSelectedLead(null);
    setResult(null);
    setError("");
  }

  function copyText(text, label) {
    navigator.clipboard.writeText(text);
    setCopied(label);
    setTimeout(() => setCopied(""), 2000);
  }

  return (
    <div style={styles.page}>
      <div style={styles.container}>
        {!selectedLead ? (
          <>
            <h1 style={styles.title}>GTM Signal Pipeline &amp; Lead Table</h1>
            <p style={styles.subtitle}>
              Click any company below to open its tailored compliance brief, cold email, and LinkedIn DM.
            </p>

            {error && <div style={styles.error}>{error}</div>}

            <div style={styles.tableCard}>
              {loadingLeads ? (
                <p style={styles.muted}>Loading live leads from SQLite...</p>
              ) : leads.length === 0 ? (
                <p style={styles.muted}>No leads found. Run pipeline.py first to populate gtm_pipeline.db.</p>
              ) : (
                <table style={styles.table}>
                  <thead>
                    <tr>
                      <th style={styles.th}>Company</th>
                      <th style={styles.th}>Country</th>
                      <th style={styles.th}>Compliance Fit</th>
                      <th style={styles.th}>Score</th>
                      <th style={styles.th}>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {leads.map((lead) => (
                      <tr
                        key={lead.id}
                        style={styles.tr}
                        onClick={() => openLeadPage(lead)}
                      >
                        <td style={styles.td}>
                          <strong>{lead.company_name}</strong>
                        </td>
                        <td style={styles.td}>{lead.country}</td>
                        <td style={styles.td}>{lead.compliance_fit}</td>
                        <td style={styles.td}>
                          <span
                            style={{
                              ...styles.scoreBadge,
                              background: lead.urgency_score >= 75 ? "#dcfce7" : "#fef9c3",
                              color: lead.urgency_score >= 75 ? "#166534" : "#854d0e",
                            }}
                          >
                            {lead.urgency_score}/100
                          </span>
                        </td>
                        <td style={styles.td}>
                          <button
                            type="button"
                            style={styles.viewBtn}
                            onClick={(e) => {
                              e.stopPropagation();
                              openLeadPage(lead);
                            }}
                          >
                            Open →
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
            {usage && (
              <div style={styles.usageWidget}>
                <div style={styles.usageTitle}>Groq API Usage</div>
                <div style={styles.usageRow}>
                  <span>Requests:</span>
                  <strong>{usage.requests_made}</strong>
                </div>
                <div style={styles.usageRow}>
                  <span>Tokens used:</span>
                  <strong>{usage.tokens_used.toLocaleString()}</strong>
                </div>
                {usage.remaining_requests != null && (
                  <div style={styles.usageRow}>
                    <span>Req left:</span>
                    <strong>
                      {usage.remaining_requests}
                      {usage.limit_requests ? ` / ${usage.limit_requests}` : ""}
                    </strong>
                  </div>
                )}
                {usage.remaining_tokens != null && (
                  <div style={styles.usageRow}>
                    <span>Tokens left:</span>
                    <strong>
                      {Number(usage.remaining_tokens).toLocaleString()}
                    </strong>
                  </div>
                )}
              </div>
            )}
          </>
        ) : (
          <>
            <button type="button" onClick={goBack} style={styles.backBtn}>
              ← Back to Leads
            </button>

            <h1 style={styles.title}>{selectedLead.company_name}</h1>
            <p style={styles.subtitle}>
              {selectedLead.country} · Score: <strong>{selectedLead.urgency_score}/100</strong> ·{" "}
              {selectedLead.compliance_fit}
            </p>

            {error && <div style={styles.error}>Error: {error}</div>}

            {generating && (
              <div style={styles.card}>
                <p style={styles.muted}>
                  Generating tailored compliance brief, cold email, and LinkedIn DM...
                </p>
              </div>
            )}

            {result && (
              <>
                <div style={styles.card}>
                  <h2 style={styles.sectionTitle}>Account Snapshot</h2>
                  <p style={styles.text}>{result.company_summary}</p>
                  <div style={styles.badges}>
                    {result.recommended_frameworks?.map((fw) => (
                      <span key={fw} style={styles.badge}>
                        {fw}
                      </span>
                    ))}
                  </div>
                  <h3 style={styles.smallTitle}>Buying Triggers</h3>
                  <ul style={styles.list}>
                    {result.buying_triggers?.map((t, i) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ul>
                </div>

                <div style={styles.card}>
                  <div style={styles.row}>
                    <h2 style={styles.sectionTitle}>Cold Email</h2>
                    <button
                      style={styles.copyBtn}
                      onClick={() =>
                        copyText(
                          `Subject: ${result.cold_email_subject}\n\n${result.cold_email_body}`,
                          "email"
                        )
                      }
                    >
                      {copied === "email" ? "Copied!" : "Copy Email"}
                    </button>
                  </div>
                  <p style={styles.text}>
                    <strong>Subject:</strong> {result.cold_email_subject}
                  </p>
                  <pre style={styles.pre}>{result.cold_email_body}</pre>
                </div>

                <div style={styles.card}>
                  <div style={styles.row}>
                    <h2 style={styles.sectionTitle}>LinkedIn DM</h2>
                    <button
                      style={styles.copyBtn}
                      onClick={() => copyText(result.linkedin_dm, "dm")}
                    >
                      {copied === "dm" ? "Copied!" : "Copy DM"}
                    </button>
                  </div>
                  <pre style={styles.pre}>{result.linkedin_dm}</pre>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}

const styles = {
  page: {
    fontFamily: "system-ui, -apple-system, sans-serif",
    background: "#f8fafc",
    minHeight: "100vh",
    padding: "2rem 1rem",
    color: "#0f172a",
  },
  container: { maxWidth: 900, margin: "0 auto" },
  title: { margin: 0, fontSize: "1.75rem", color: "#0f172a" },
  subtitle: { color: "#475569", marginTop: "0.4rem", marginBottom: "1.25rem" },
  tableCard: {
    background: "#ffffff",
    border: "1px solid #e2e8f0",
    borderRadius: 10,
    overflowX: "auto",
  },
  table: { width: "100%", borderCollapse: "collapse", textAlign: "left" },
  th: {
    padding: "0.85rem 1rem",
    borderBottom: "1px solid #e2e8f0",
    background: "#f1f5f9",
    color: "#334155",
    fontSize: "0.85rem",
    fontWeight: 600,
  },
  tr: { cursor: "pointer", borderBottom: "1px solid #e2e8f0" },
  td: { padding: "0.85rem 1rem", fontSize: "0.92rem", color: "#0f172a" },
  scoreBadge: {
    padding: "0.2rem 0.6rem",
    borderRadius: 999,
    fontSize: "0.8rem",
    fontWeight: 600,
  },
  viewBtn: {
    padding: "0.35rem 0.7rem",
    borderRadius: 6,
    border: "1px solid #cbd5e1",
    background: "#ffffff",
    color: "#0f172a",
    cursor: "pointer",
    fontSize: "0.82rem",
    fontWeight: 600,
  },
  backBtn: {
    marginBottom: "1rem",
    padding: "0.45rem 0.85rem",
    borderRadius: 6,
    border: "1px solid #cbd5e1",
    background: "#ffffff",
    color: "#0f172a",
    cursor: "pointer",
    fontWeight: 600,
  },
  card: {
    background: "#ffffff",
    border: "1px solid #e2e8f0",
    borderRadius: 10,
    padding: "1.25rem",
    marginBottom: "1rem",
  },
  row: { display: "flex", justifyContent: "space-between", alignItems: "center" },
  sectionTitle: { margin: 0, fontSize: "1.1rem", color: "#0f172a" },
  smallTitle: { margin: "0.75rem 0 0.25rem", fontSize: "0.95rem", color: "#0f172a" },
  text: { color: "#1e293b", lineHeight: 1.5, margin: "0.5rem 0" },
  list: { color: "#1e293b", paddingLeft: "1.25rem", margin: "0.25rem 0" },
  badges: { display: "flex", gap: "0.5rem", flexWrap: "wrap", marginTop: "0.5rem" },
  badge: {
    background: "#dbeafe",
    color: "#1e40af",
    padding: "0.2rem 0.6rem",
    borderRadius: 999,
    fontSize: "0.8rem",
    fontWeight: 600,
  },
  copyBtn: {
    padding: "0.35rem 0.75rem",
    borderRadius: 6,
    border: "1px solid #cbd5e1",
    background: "#f1f5f9",
    color: "#0f172a",
    cursor: "pointer",
    fontSize: "0.8rem",
    fontWeight: 600,
  },
  pre: {
    whiteSpace: "pre-wrap",
    fontFamily: "inherit",
    margin: "0.5rem 0 0",
    lineHeight: 1.5,
    color: "#1e293b",
  },
  muted: { color: "#64748b", padding: "1rem", margin: 0 },
  error: {
    background: "#fee2e2",
    color: "#991b1b",
    padding: "0.75rem 1rem",
    borderRadius: 8,
    marginBottom: "1rem",
  },
  usageWidget: {
    position: "fixed",
    bottom: 16,
    right: 16,
    background: "#0f172a",
    color: "#f8fafc",
    padding: "0.7rem 0.9rem",
    borderRadius: 10,
    fontSize: "0.78rem",
    minWidth: 165,
    boxShadow: "0 4px 12px rgba(0,0,0,0.18)",
    zIndex: 50,
  },
  usageTitle: {
    fontWeight: 700,
    marginBottom: "0.35rem",
    color: "#93c5fd",
    fontSize: "0.75rem",
    textTransform: "uppercase",
    letterSpacing: "0.04em",
  },
  usageRow: {
    display: "flex",
    justifyContent: "space-between",
    gap: "0.75rem",
    marginTop: "0.15rem",
  }
};