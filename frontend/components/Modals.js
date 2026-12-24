const { useState } = React;
const html = htm.bind(React.createElement);

export function MemoryModal({ memories, onClose, onAdd, onDelete, onExport }) {
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("preference");
  const [key, setKey] = useState("");
  const [content, setContent] = useState("");

  const visible = memories.filter((m) => {
    if (filter !== "all" && m.category !== filter) return false;
    if (search && !`${m.key} ${m.content}`.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  const handleSave = async (e) => {
    e.preventDefault();
    if (!key.trim() || !content.trim()) return;
    await onAdd({ category, key: key.trim(), content: content.trim() });
    setKey("");
    setContent("");
  };

  return html`
    <div className="modal-backdrop" onClick=${onClose}>
      <div className="modal-card" onClick=${(e) => e.stopPropagation()}>
        <div className="panel-header">
          <span className="panel-title">Persistent Memory Vault (${memories.length})</span>
          <div style=${{ display: "flex", gap: "8px" }}>
            <button className="small-btn" onClick=${onExport}>Export JSON</button>
            <button className="small-btn" onClick=${onClose}>Close</button>
          </div>
        </div>
        <div className="form-grid">
          <div className="field">
            <label>Filter Category</label>
            <select value=${filter} onChange=${(e) => setFilter(e.target.value)}>
              <option value="all">All Categories</option>
              <option value="preference">Preferences</option>
              <option value="instruction">Instructions</option>
              <option value="fact">Personal Facts</option>
              <option value="language">Language</option>
              <option value="task_pattern">Task Patterns</option>
            </select>
          </div>
          <div className="field">
            <label>Search Memories</label>
            <input value=${search} onInput=${(e) => setSearch(e.target.value)} placeholder="Search key or value..." />
          </div>
        </div>

        <form onSubmit=${handleSave} className="list-item" style=${{ display: "flex", gap: "8px", alignItems: "center" }}>
          <select value=${category} onChange=${(e) => setCategory(e.target.value)} style=${{ background: "#030812", color: "#e6f4ff", border: "1px solid rgba(0,229,255,0.22)", borderRadius: "6px", padding: "6px" }}>
            <option value="preference">preference</option>
            <option value="instruction">instruction</option>
            <option value="fact">fact</option>
            <option value="language">language</option>
          </select>
          <input value=${key} onInput=${(e) => setKey(e.target.value)} placeholder="Memory key" style=${{ flex: 1, background: "#030812", color: "#e6f4ff", border: "1px solid rgba(0,229,255,0.22)", borderRadius: "6px", padding: "6px" }} />
          <input value=${content} onInput=${(e) => setContent(e.target.value)} placeholder="Memory detail" style=${{ flex: 2, background: "#030812", color: "#e6f4ff", border: "1px solid rgba(0,229,255,0.22)", borderRadius: "6px", padding: "6px" }} />
          <button type="submit" className="pill-btn active">Save</button>
        </form>

        <div className="modal-body">
          ${visible.length === 0 && html`<div className="activity-sub">No stored memories match your filter.</div>`}
          ${visible.map(
            (m) => html`
              <div key=${m.id} className="list-item list-row">
                <div>
                  <span className="panel-badge" style=${{ marginRight: "8px" }}>${m.category}</span>
                  <strong>${m.key}:</strong> ${m.content}
                </div>
                <button className="small-btn" onClick=${() => onDelete(m.id)}>Delete</button>
              </div>
            `
          )}
        </div>
      </div>
    </div>
  `;
}

export function SettingsModal({ settings, vaultKeys, startupEnabled, onSaveSettings, onSaveSecret, onToggleStartup, onClose }) {
  const [form, setForm] = useState({ ...settings });
  const [secretName, setSecretName] = useState("gemini_api_key");
  const [secretVal, setSecretVal] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const handleSave = async () => {
    await onSaveSettings(form);
    setStatusMsg("Settings saved securely.");
  };

  const handleSecret = async (e) => {
    e.preventDefault();
    if (!secretVal.trim()) return;
    await onSaveSecret(secretName, secretVal.trim());
    setSecretVal("");
    setStatusMsg(`Encrypted '${secretName}' saved in Windows Vault.`);
  };

  return html`
    <div className="modal-backdrop" onClick=${onClose}>
      <div className="modal-card" onClick=${(e) => e.stopPropagation()}>
        <div className="panel-header">
          <span className="panel-title">AI Configuration & Encrypted API Vault</span>
          <button className="small-btn" onClick=${onClose}>Close</button>
        </div>

        <div className="modal-body">
          ${statusMsg && html`<div className="list-item" style=${{ borderColor: "var(--green)", color: "var(--green)" }}>${statusMsg}</div>`}

          <div className="form-grid">
            <div className="field">
              <label>Address Me As</label>
              <input value=${form.user_name || "Sir"} onInput=${(e) => setForm({ ...form, user_name: e.target.value })} />
            </div>
            <div className="field">
              <label>Preferred Language</label>
              <select value=${form.preferred_language} onChange=${(e) => setForm({ ...form, preferred_language: e.target.value })}>
                <option value="hinglish">Hinglish (Hindi + English)</option>
                <option value="english">English</option>
                <option value="hindi">Hindi</option>
              </select>
            </div>
            <div className="field">
              <label>Personality Mode</label>
              <select value=${form.personality_mode || "charming"} onChange=${(e) => setForm({ ...form, personality_mode: e.target.value })}>
                <option value="charming">Charming, Affectionate & Witty</option>
                <option value="friendly">Warm & Friendly Companion</option>
                <option value="professional">Classic Professional JARVIS</option>
              </select>
            </div>
            <div className="field">
              <label>Conversation Mood</label>
              <select value=${form.conversation_mood || "auto"} onChange=${(e) => setForm({ ...form, conversation_mood: e.target.value })}>
                <option value="auto">Auto Adaptive (Smart Mood)</option>
                <option value="sweet">Sweet & Loving</option>
                <option value="playful">Playful & Flirty</option>
                <option value="caring">Caring & Deep Listener</option>
                <option value="focus">JARVIS Focus</option>
                <option value="protective">Protective Care</option>
              </select>
            </div>
            <div className="field">
              <label>AI Provider</label>
              <select value=${form.llm_provider} onChange=${(e) => setForm({ ...form, llm_provider: e.target.value })}>
                <option value="gemini">Google Gemini</option>
                <option value="openai">OpenAI</option>
                <option value="groq">Groq</option>
                <option value="anthropic">Anthropic Claude</option>
                <option value="ollama">Ollama (Local Offline)</option>
              </select>
            </div>
            <div className="field">
              <label>Model Name</label>
              <input value=${form.llm_model} onInput=${(e) => setForm({ ...form, llm_model: e.target.value })} placeholder="gemini-3.5-flash-lite" />
            </div>
            <div className="field">
              <label>Voice Recognition Language</label>
              <select value=${form.stt_language} onChange=${(e) => setForm({ ...form, stt_language: e.target.value })}>
                <option value="en-IN">English / Hinglish (en-IN)</option>
                <option value="hi-IN">Hindi (hi-IN)</option>
                <option value="en-US">English US (en-US)</option>
              </select>
            </div>
            <div className="field">
              <label>Female TTS Engine</label>
              <select value=${form.tts_engine} onChange=${(e) => setForm({ ...form, tts_engine: e.target.value })}>
                <option value="edge">Edge Neural (Neerja / Swara)</option>
                <option value="sapi">Offline Windows SAPI (Zira)</option>
              </select>
            </div>
          </div>

          <div style=${{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.wake_word_enabled} onChange=${(e) => setForm({ ...form, wake_word_enabled: e.target.checked })} />
              Wake word ("Hey SRASTI")
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.tts_enabled} onChange=${(e) => setForm({ ...form, tts_enabled: e.target.checked })} />
              Voice Replies (TTS)
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.voice_barge_in} onChange=${(e) => setForm({ ...form, voice_barge_in: e.target.checked })} />
              Headphone Voice Barge-In
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.study_mode} onChange=${(e) => setForm({ ...form, study_mode: e.target.checked })} />
              Study Mode (Personal Tutor)
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.auto_confirm_actions} onChange=${(e) => setForm({ ...form, auto_confirm_actions: e.target.checked })} />
              Auto-Allow Commands (No Permission Prompt)
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.minimize_to_tray} onChange=${(e) => setForm({ ...form, minimize_to_tray: e.target.checked })} />
              Minimize to System Tray on Close
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.mini_pet_enabled} onChange=${(e) => setForm({ ...form, mini_pet_enabled: e.target.checked })} />
              Mini Desktop Character (200px)
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!form.mobile_access_enabled} onChange=${(e) => setForm({ ...form, mobile_access_enabled: e.target.checked })} />
              Phone Wi-Fi Access (PWA)
            </label>
            <label className="pill-btn">
              <input type="checkbox" checked=${!!startupEnabled} onChange=${(e) => onToggleStartup(e.target.checked)} />
              Start Automatically with Windows
            </label>
            <button className="pill-btn active" onClick=${handleSave}>Save Settings</button>
          </div>

          <div className="panel-header" style=${{ marginTop: "8px" }}>
            <span className="panel-title">Encrypted API Key Vault (Windows DPAPI + Fernet)</span>
          </div>
          <form onSubmit=${handleSecret} className="form-grid">
            <div className="field">
              <label>Credential Key</label>
              <select value=${secretName} onChange=${(e) => setSecretName(e.target.value)}>
                <option value="gemini_api_key">gemini_api_key</option>
                <option value="openai_api_key">openai_api_key</option>
                <option value="groq_api_key">groq_api_key</option>
                <option value="anthropic_api_key">anthropic_api_key</option>
                <option value="telegram_bot_token">telegram_bot_token</option>
              </select>
            </div>
            <div className="field">
              <label>Secret Value (stored encrypted)</label>
              <div style=${{ display: "flex", gap: "6px" }}>
                <input type="password" value=${secretVal} onInput=${(e) => setSecretVal(e.target.value)} placeholder="Paste key..." style=${{ flex: 1 }} />
                <button type="submit" className="pill-btn active">Encrypt & Save</button>
              </div>
            </div>
          </form>

          <div>
            ${vaultKeys.filter((k) => k.configured).map(
              (k) => html`
                <div key=${k.name} className="list-item list-row">
                  <span><strong>${k.name}</strong> (${k.source}) — <code>${k.masked}</code></span>
                  <button className="small-btn" onClick=${() => onSaveSecret(k.name, "")}>Remove</button>
                </div>
              `
            )}
          </div>
        </div>
      </div>
    </div>
  `;
}

export function IntegrationModal({ integration, onConnect, onClose }) {
  const [token, setToken] = useState("");
  const [phoneId, setPhoneId] = useState("");
  const [clientSecrets, setClientSecrets] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const handleConnect = async (payload) => {
    setBusy(true);
    setError("");
    const res = await onConnect(integration.id, payload);
    setBusy(false);
    if (!res.ok) {
      setError(res.error || "Connection failed.");
    } else {
      onClose();
    }
  };

  return html`
    <div className="modal-backdrop" onClick=${onClose}>
      <div className="modal-card" onClick=${(e) => e.stopPropagation()}>
        <div className="panel-header">
          <span className="panel-title">Connect ${integration.name} (${integration.mode})</span>
          <button className="small-btn" onClick=${onClose}>Close</button>
        </div>
        <div className="modal-body">
          <div className="activity-sub">${integration.metadata?.description}</div>
          ${error && html`<div className="list-item" style=${{ borderColor: "var(--red)", color: "#ff8a80" }}>${error}</div>`}

          ${integration.id === "telegram" && html`
            <div className="field">
              <label>Telegram Bot Token (from @BotFather)</label>
              <input type="password" value=${token} onInput=${(e) => setToken(e.target.value)} placeholder="123456:ABC-DEF..." />
            </div>
            <button className="pill-btn active" disabled=${busy} onClick=${() => handleConnect({ token })}>
              ${busy ? "Verifying..." : "Verify & Connect Telegram"}
            </button>
          `}

          ${(integration.id === "gmail" || integration.id === "calendar") && html`
            <div className="field">
              <label>Google OAuth Desktop client_secrets.json (paste JSON if first time)</label>
              <textarea rows="5" value=${clientSecrets} onInput=${(e) => setClientSecrets(e.target.value)} placeholder='{"installed":{"client_id":"...","client_secret":"..."}}' />
            </div>
            <button className="pill-btn active" disabled=${busy} onClick=${() => handleConnect({ client_secrets_json: clientSecrets })}>
              ${busy ? "Waiting for Google Sign-In..." : `Authorize ${integration.name} via Google OAuth`}
            </button>
          `}

          ${(integration.id === "whatsapp" || integration.id === "instagram") && html`
            <div className="list-item">
              <strong>Option 1 (Recommended): Authorized Browser Session</strong>
              <p className="activity-sub" style=${{ marginTop: "4px" }}>
                Opens ${integration.name} in your browser so you can scan QR / sign in with MFA yourself. SRASTI never stores your password or bypasses security.
              </p>
              <button className="pill-btn active" style=${{ marginTop: "8px" }} disabled=${busy} onClick=${() => handleConnect({})}>
                Open Authorized ${integration.name} Session
              </button>
            </div>
            <div className="list-item">
              <strong>Option 2: Official Meta Cloud / Graph API Token</strong>
              <div className="form-grid" style=${{ marginTop: "8px" }}>
                <div className="field">
                  <label>Access Token</label>
                  <input type="password" value=${token} onInput=${(e) => setToken(e.target.value)} />
                </div>
                ${integration.id === "whatsapp" && html`
                  <div className="field">
                    <label>WhatsApp Phone Number ID</label>
                    <input value=${phoneId} onInput=${(e) => setPhoneId(e.target.value)} />
                  </div>
                `}
              </div>
              <button className="pill-btn" style=${{ marginTop: "8px" }} disabled=${busy || !token} onClick=${() => handleConnect({ access_token: token, phone_number_id: phoneId })}>
                Connect via Official API
              </button>
            </div>
          `}
        </div>
      </div>
    </div>
  `;
}

export function ActivityModal({ logs, onClose }) {
  return html`
    <div className="modal-backdrop" onClick=${onClose}>
      <div className="modal-card" onClick=${(e) => e.stopPropagation()}>
        <div className="panel-header">
          <span className="panel-title">Transparent Security & Activity Audit Log</span>
          <button className="small-btn" onClick=${onClose}>Close</button>
        </div>
        <div className="modal-body">
          ${logs.map(
            (l) => html`
              <div key=${l.id} className="list-item list-row">
                <div>
                  <span className="panel-badge" style=${{ marginRight: "6px" }}>${l.category}</span>
                  <strong>${l.action}</strong> — <span style=${{ color: "var(--muted)" }}>${l.detail}</span>
                </div>
                <span className="panel-badge">${l.status}</span>
              </div>
            `
          )}
        </div>
      </div>
    </div>
  `;
}

export function JobsModal({ jobs, onCreateJob, onRunJob, onToggleJob, onDeleteJob, onClose }) {
  const [name, setName] = useState("Morning Notification Briefing");
  const [scheduleType, setScheduleType] = useState("daily_time");
  const [scheduleExpr, setScheduleExpr] = useState("08:30");
  const [actionType, setActionType] = useState("morning_briefing");
  const [message, setMessage] = useState("");

  const handleAdd = async (e) => {
    e.preventDefault();
    await onCreateJob({ name, schedule_type: scheduleType, schedule_expr: scheduleExpr, action_type: actionType, message });
    setMessage("");
  };

  return html`
    <div className="modal-backdrop" onClick=${onClose}>
      <div className="modal-card" onClick=${(e) => e.stopPropagation()}>
        <div className="panel-header">
          <span className="panel-title">Autonomous Background Routines</span>
          <button className="small-btn" onClick=${onClose}>Close</button>
        </div>
        <form onSubmit=${handleAdd} className="form-grid">
          <div className="field">
            <label>Routine Name</label>
            <input value=${name} onInput=${(e) => setName(e.target.value)} required />
          </div>
          <div className="field">
            <label>Autonomous Action</label>
            <select value=${actionType} onChange=${(e) => setActionType(e.target.value)}>
              <option value="morning_briefing">Morning Notification Summary</option>
              <option value="organize_downloads">Organize Downloads by File Type</option>
              <option value="unfinished_tasks">Remind About Unfinished Tasks</option>
              <option value="reminder">Custom Reminder</option>
            </select>
          </div>
          <div className="field">
            <label>Schedule Type</label>
            <select value=${scheduleType} onChange=${(e) => setScheduleType(e.target.value)}>
              <option value="daily_time">Daily at Time (HH:MM)</option>
              <option value="interval_minutes">Every N Minutes</option>
              <option value="once_delay_minutes">Once after N Minutes</option>
            </select>
          </div>
          <div className="field">
            <label>Timing (e.g. 08:30 or 60)</label>
            <input value=${scheduleExpr} onInput=${(e) => setScheduleExpr(e.target.value)} required />
          </div>
          <div className="field" style=${{ gridColumn: "1 / -1" }}>
            <label>Optional Note / Reminder Text</label>
            <div style=${{ display: "flex", gap: "8px" }}>
              <input value=${message} onInput=${(e) => setMessage(e.target.value)} style=${{ flex: 1 }} placeholder="Optional reminder note..." />
              <button type="submit" className="pill-btn active">Add Routine</button>
            </div>
          </div>
        </form>
        <div className="modal-body">
          ${jobs.map(
            (j) => html`
              <div key=${j.id} className="list-item list-row">
                <div>
                  <strong>${j.name}</strong>
                  <div className="activity-sub">${j.action_type} · ${j.schedule_type} (${j.schedule_expr}) · last: ${j.last_status}</div>
                </div>
                <div style=${{ display: "flex", gap: "6px" }}>
                  <button className="small-btn" onClick=${() => onRunJob(j.id)}>Run Now</button>
                  <button className="small-btn" onClick=${() => onToggleJob(j.id, !j.enabled)}>${j.enabled ? "Pause" : "Enable"}</button>
                  <button className="small-btn" onClick=${() => onDeleteJob(j.id)}>Delete</button>
                </div>
              </div>
            `
          )}
        </div>
      </div>
    </div>
  `;
}

export function MobilePairModal({ info, loading, onRotatePin, onClose }) {
  const [copied, setCopied] = useState("");

  const copyText = async (txt, key = "url") => {
    try {
      await navigator.clipboard.writeText(txt);
      setCopied(key);
      setTimeout(() => setCopied(""), 1800);
    } catch (_) {}
  };

  return html`
    <div className="modal-backdrop" onClick=${onClose}>
      <div className="modal-card" onClick=${(e) => e.stopPropagation()}>
        <div className="panel-header">
          <span className="panel-title">Phone App (Android APK & Wi-Fi PWA)</span>
          <button className="small-btn" onClick=${onClose}>Close</button>
        </div>
        ${loading && html`<div className="activity-sub">Loading phone pairing details...</div>`}
        ${!loading && info && html`
          <div className="modal-body">
            ${!info.mobile_access_enabled && html`
              <div className="list-item" style=${{ borderColor: "var(--amber)", color: "var(--amber)" }}>
                Phone Wi-Fi Access is currently disabled in Settings. Enable "Phone Wi-Fi Access (PWA)" and restart SRASTI to allow Wi-Fi connections.
              </div>
            `}
            ${info.apk_available && html`
              <div className="pair-box" style=${{ borderColor: "var(--cyan)" }}>
                <div className="metric-label">Download Android App (.apk) on your Phone</div>
                <div style=${{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                  <code style=${{ color: "var(--cyan)", fontSize: "13px", wordBreak: "break-all", flex: 1 }}>${info.apk_url}</code>
                  <button className="small-btn" onClick=${() => copyText(info.apk_url, "apk")}>${copied === "apk" ? "Copied!" : "Copy APK Link"}</button>
                  <a className="pill-btn active" href="/download/srasti.apk" download="srasti.apk" style=${{ textDecoration: "none" }}>Download APK</a>
                </div>
              </div>
            `}
            <div className="pair-box">
              <div className="metric-label">Or Open Live App Link in Chrome (Android) / Safari (iPhone)</div>
              <div style=${{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                <code style=${{ color: "var(--cyan)", fontSize: "14px", wordBreak: "break-all", flex: 1 }}>${info.url}</code>
                <button className="small-btn" onClick=${() => copyText(info.url, "url")}>${copied === "url" ? "Copied!" : "Copy URL"}</button>
              </div>
            </div>

            <div className="pair-box">
              <div className="metric-label">Enter this 6-digit Pairing PIN on your phone</div>
              <div style=${{ display: "flex", gap: "12px", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
                <span className="pair-pin-code">${info.pin}</span>
                <button className="small-btn" onClick=${onRotatePin}>Rotate PIN</button>
              </div>
            </div>

            <div className="pair-box">
              <div className="metric-label">Quick Setup Steps</div>
              <div className="activity-sub" style=${{ lineHeight: 1.55 }}>
                • Android APK: Open <strong>${info.apk_url || `${info.url}download/srasti.apk`}</strong> on your phone on the same Wi-Fi → download & install <strong>srasti.apk</strong> → open SRASTI and enter the 6-digit PIN.<br/>
                • Browser PWA (Android / iPhone): Open <strong>${info.url}</strong> → enter the PIN → tap <strong>Add to Home screen</strong>.<br/>
                • Firewall tip: If your phone cannot reach the link, allow Python / port <strong>${info.port}</strong> on your <strong>Private Wi-Fi</strong> profile in Windows Defender Firewall.
              </div>
            </div>
          </div>
        `}
      </div>
    </div>
  `;
}
