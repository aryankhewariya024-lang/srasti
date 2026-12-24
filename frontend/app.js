import { CoreOrb } from "/static/components/CoreOrb.js";
import { ActivityModal, IntegrationModal, JobsModal, MemoryModal, MobilePairModal, SettingsModal } from "/static/components/Modals.js";

const { useEffect, useRef, useState } = React;
const html = htm.bind(React.createElement);

async function api(path, options = {}) {
  const token = localStorage.getItem("srasti_mobile_token") || "";
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && data?.needs_pin) {
    localStorage.removeItem("srasti_mobile_token");
  }
  return data;
}

function App() {
  const [boot, setBoot] = useState(null);
  const [bootError, setBootError] = useState("");
  const [needsPin, setNeedsPin] = useState(false);
  const [pinInput, setPinInput] = useState("");
  const [pinError, setPinError] = useState("");
  const [pinSubmitting, setPinSubmitting] = useState(false);
  const [mobileInfo, setMobileInfo] = useState(null);
  const [mobileLoading, setMobileLoading] = useState(false);
  const [isLocalHost] = useState(() => ["127.0.0.1", "localhost", "::1"].includes(location.hostname));
  const [phoneVoice, setPhoneVoice] = useState(() => localStorage.getItem("srasti_phone_voice") === "1");
  const [orbState, setOrbState] = useState({ status: "idle", task_id: null, activity: "" });
  const [moodState, setMoodState] = useState({ mood: "sweet", label: "Sweet & Loving", accent: "#00e5ff" });
  const [micMode, setMicMode] = useState("listening");
  const [voiceStatus, setVoiceStatus] = useState("");
  const [pttHeld, setPttHeld] = useState(false);
  const [skydivePreview, setSkydivePreview] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [modal, setModal] = useState(null); // 'memory' | 'settings' | 'activity' | 'jobs' | 'mobile' | { integration }
  const chatEndRef = useRef(null);
  const audioRef = useRef({ micLevel: 0, ttsLevel: 0 });
  const micMeterFillRef = useRef(null);
  const lastMicModeRef = useRef("listening");
  const lastTtsStatusRef = useRef("idle");
  const phoneVoiceRef = useRef(phoneVoice);

  useEffect(() => {
    phoneVoiceRef.current = phoneVoice;
  }, [phoneVoice]);

  const loadBootstrap = async () => {
    try {
      const data = await api("/api/bootstrap");
      if (data?.needs_pin) {
        setNeedsPin(true);
        setBoot(null);
        setBootError("");
        return;
      }
      setNeedsPin(false);
      setBoot(data);
      setBootError("");
      setMessages(data.messages || []);
      setOrbState(data.state || { status: "idle", task_id: null, activity: "" });
      if (data.mood) setMoodState(data.mood);
      if (data.voice_status) setVoiceStatus(data.voice_status);
    } catch (err) {
      setBootError(String(err));
      setTimeout(loadBootstrap, 1200);
    }
  };

  useEffect(() => {
    loadBootstrap();
  }, []);

  const bootReady = !!boot && !needsPin;
  useEffect(() => {
    if (!bootReady) return;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const token = localStorage.getItem("srasti_mobile_token") || "";
    const wsUrl = `${proto}//${location.host}/ws${token ? `?token=${encodeURIComponent(token)}` : ""}`;
    const ws = new WebSocket(wsUrl);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        const { type, payload } = msg;
        if (type === "state") {
          setOrbState(payload);
        } else if (type === "mood_update") {
          setMoodState(payload);
        } else if (type === "mic_level") {
          const lvl = payload.level || 0;
          audioRef.current.micLevel = lvl;
          if (micMeterFillRef.current) {
            micMeterFillRef.current.style.width = `${Math.round(lvl * 100)}%`;
          }
          const nextMode = payload.mode || "listening";
          if (nextMode !== lastMicModeRef.current) {
            lastMicModeRef.current = nextMode;
            setMicMode(nextMode);
          }
        } else if (type === "voice_status") {
          setVoiceStatus(payload.message || "");
        } else if (type === "tts_state") {
          audioRef.current.ttsLevel = payload.level || 0;
          const nextTts = payload.status === "speaking" ? "speaking" : "idle";
          if (nextTts !== lastTtsStatusRef.current) {
            lastTtsStatusRef.current = nextTts;
            setOrbState((prev) => ({
              ...prev,
              status: nextTts === "speaking" ? "speaking" : prev.status === "speaking" ? "idle" : prev.status,
            }));
          }
        } else if (type === "chat_message") {
          setMessages((prev) => [...prev.slice(-60), payload]);
          if (payload?.role === "assistant" && payload?.content && phoneVoiceRef.current && "speechSynthesis" in window) {
            try {
              window.speechSynthesis.cancel();
              const utter = new SpeechSynthesisUtterance(payload.content);
              utter.lang = /[\u0900-\u097F]/.test(payload.content) ? "hi-IN" : "en-IN";
              window.speechSynthesis.speak(utter);
            } catch (_) {}
          }
        } else if (type === "confirmations") {
          setBoot((prev) => (prev ? { ...prev, confirmations: payload.items || [] } : prev));
        } else if (type === "task_update") {
          setBoot((prev) => {
            if (!prev) return prev;
            const others = (prev.tasks || []).filter((t) => t.id !== payload.id);
            return { ...prev, tasks: [payload, ...others].slice(0, 25) };
          });
        } else if (type === "notification") {
          setBoot((prev) => (prev ? { ...prev, notifications: [payload, ...(prev.notifications || [])] } : prev));
        } else if (type === "settings_updated") {
          setBoot((prev) => (prev ? { ...prev, settings: payload } : prev));
        } else if (type === "mic_paused") {
          setBoot((prev) => (prev ? { ...prev, mic_paused: payload.paused } : prev));
        }
      } catch (_) {}
    };

    const sysTimer = setInterval(async () => {
      try {
        const sys = await api("/api/system");
        setBoot((prev) => (prev ? { ...prev, system: sys } : prev));
      } catch (_) {}
    }, 4000);

    return () => {
      ws.close();
      clearInterval(sysTimer);
    };
  }, [bootReady]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    if (!pttHeld) return;
    const stopPtt = () => {
      setPttHeld(false);
      api("/api/voice/ptt/stop", { method: "POST" });
    };
    window.addEventListener("pointerup", stopPtt);
    window.addEventListener("pointercancel", stopPtt);
    return () => {
      window.removeEventListener("pointerup", stopPtt);
      window.removeEventListener("pointercancel", stopPtt);
    };
  }, [pttHeld]);

  const skydiveOn = !!(boot?.settings?.skydive_enabled && !boot?.settings?.privacy_mode);
  useEffect(() => {
    if (!skydiveOn) {
      setSkydivePreview(null);
      return;
    }
    let alive = true;
    const grab = async () => {
      try {
        const res = await api("/api/skydive/frame");
        if (alive && res.ok) setSkydivePreview(res.image);
      } catch (_) {}
    };
    grab();
    const id = setInterval(grab, 1800);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [skydiveOn]);

  const handlePinSubmit = async (e) => {
    e.preventDefault();
    const clean = pinInput.replace(/\D/g, "").slice(0, 6);
    if (clean.length !== 6 || pinSubmitting) {
      setPinError("Enter the 6-digit PIN shown on SRASTI on your laptop.");
      return;
    }
    setPinSubmitting(true);
    setPinError("");
    try {
      const res = await api("/api/mobile/auth", {
        method: "POST",
        body: JSON.stringify({ pin: clean }),
      });
      if (res.ok && res.token) {
        localStorage.setItem("srasti_mobile_token", res.token);
        setPinInput("");
        setNeedsPin(false);
        await loadBootstrap();
      } else {
        setPinError(res.error || "Invalid PIN");
      }
    } catch (err) {
      setPinError(String(err));
    } finally {
      setPinSubmitting(false);
    }
  };

  const openPhoneModal = async () => {
    setModal("mobile");
    setMobileLoading(true);
    try {
      const info = await api("/api/mobile/info");
      setMobileInfo(info);
    } finally {
      setMobileLoading(false);
    }
  };

  if (needsPin) {
    return html`
      <div className="pin-screen">
        <form className="pin-card" onSubmit=${handlePinSubmit}>
          <div className="brand-title">SRASTI PHONE ACCESS</div>
          <div className="activity-sub">
            Open SRASTI on your laptop → click <strong>Phone App</strong> → enter the 6-digit Pairing PIN below.
          </div>
          <input
            className="pin-input"
            type="password"
            inputMode="numeric"
            pattern="[0-9]*"
            maxLength="6"
            placeholder="••••••"
            value=${pinInput}
            onInput=${(e) => setPinInput(e.target.value.replace(/\D/g, "").slice(0, 6))}
            autoFocus
          />
          ${pinError && html`<div className="activity-sub" style=${{ color: "#ff8a80" }}>${pinError}</div>`}
          <button type="submit" className="send-btn" disabled=${pinSubmitting}>
            ${pinSubmitting ? "Verifying..." : "Unlock SRASTI"}
          </button>
        </form>
      </div>
    `;
  }

  if (!boot) {
    return html`<div className="hud-shell" style=${{ placeItems: "center", display: "grid" }}>
      <div className="brand-title">INITIALIZING SRASTI CORE...</div>
      ${bootError && html`<div className="activity-sub" style=${{ color: "#ff8a80" }}>${bootError}</div>`}
    </div>`;
  }

  const { settings, system, memory_stats, memories, tasks, jobs, notifications, integrations, confirmations, vault_keys, activity_logs, startup_enabled, mic_available, mic_paused } = boot;
  const privacy = !!settings.privacy_mode;
  const unreadCount = notifications.filter((n) => !n.read).length;
  const activeTask = tasks.find((t) => t.status === "running");
  const providerKeyMap = { gemini: "gemini_api_key", openai: "openai_api_key", groq: "groq_api_key", anthropic: "anthropic_api_key" };
  const neededKey = providerKeyMap[settings.llm_provider];
  const hasProviderKey = !neededKey || vault_keys.some((k) => k.name === neededKey && k.configured);

  const sendCommand = async (textOverride) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;
    if (!textOverride) setInput("");
    setSending(true);
    try {
      await api("/api/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, speak: !!settings.tts_enabled }),
      });
    } finally {
      setSending(false);
    }
  };

  const handleQuickAction = async (action, args = {}) => {
    const res = await api("/api/quick-action", {
      method: "POST",
      body: JSON.stringify({ action, args }),
    });
    if (action === "read_screen_ocr" && res.ok) {
      setMessages((prev) => [...prev, { role: "assistant", content: `Screen OCR (${res.line_count} lines):\n${res.text || "(no text)"}` }]);
    } else if (action === "organize_downloads" && res.ok) {
      setMessages((prev) => [...prev, { role: "assistant", content: `Downloads organized: ${res.moved_count} files moved.` }]);
    }
    const sys = await api("/api/system");
    setBoot((prev) => (prev ? { ...prev, system: sys } : prev));
  };

  const togglePrivacy = async () => {
    const res = await api("/api/settings", {
      method: "POST",
      body: JSON.stringify({ privacy_mode: !privacy }),
    });
    setBoot((prev) => ({ ...prev, settings: res.settings }));
  };

  const toggleMicPause = async () => {
    const res = await api("/api/voice/pause", { method: "POST" });
    setBoot((prev) => ({ ...prev, mic_paused: res.paused }));
  };

  const statusDot = (status) => {
    if (status === "connected" || status === "authorized_browser") return "dot-green";
    if (status === "configured") return "dot-amber";
    return "dot-muted";
  };

  return html`
    <div className="hud-shell">
      <!-- Top Bar -->
      <header className="hud-topbar">
        <div className="brand">
          <div className="brand-dot" style=${privacy ? { background: "var(--amber)", boxShadow: "0 0 12px var(--amber)" } : {}}></div>
          <div>
            <div className="brand-title">SRASTI</div>
            <div className="brand-sub">PERSONAL AI DESKTOP AGENT · ${settings.llm_provider?.toUpperCase()} / ${settings.llm_model}</div>
          </div>
        </div>
        <div className="topbar-controls">
          <button
            className=${`pill-btn ${settings.study_mode ? "active" : ""}`}
            onClick=${async () => {
              const res = await api("/api/settings", {
                method: "POST",
                body: JSON.stringify({ study_mode: !settings.study_mode }),
              });
              setBoot((prev) => ({ ...prev, settings: res.settings }));
            }}
          >
            ${settings.study_mode ? "Study Mode: ON" : "Study Mode: OFF"}
          </button>
          <button
            className=${`pill-btn ${settings.skydive_enabled ? "active" : ""}`}
            onClick=${async () => {
              const res = await api("/api/settings", {
                method: "POST",
                body: JSON.stringify({ skydive_enabled: !settings.skydive_enabled }),
              });
              setBoot((prev) => ({ ...prev, settings: res.settings }));
            }}
          >
            ${settings.skydive_enabled ? "Skydive Vision: ON" : "Skydive Vision: OFF"}
          </button>
          <button
            className=${`pill-btn ${settings.auto_confirm_actions ? "active" : ""}`}
            onClick=${async () => {
              const res = await api("/api/settings", {
                method: "POST",
                body: JSON.stringify({ auto_confirm_actions: !settings.auto_confirm_actions }),
              });
              setBoot((prev) => ({ ...prev, settings: res.settings }));
            }}
          >
            ${settings.auto_confirm_actions ? "Auto-Allow: ON" : "Ask Confirm: ON"}
          </button>
          <button className=${`pill-btn ${privacy ? "amber" : ""}`} onClick=${togglePrivacy}>
            ${privacy ? "Privacy Mode: ON" : "Privacy Mode: OFF"}
          </button>
          <button className="pill-btn" onClick=${() => api("/api/voice/interrupt", { method: "POST" })}>Interrupt Voice</button>
          <button className="pill-btn" onClick=${() => setModal("jobs")}>Autonomous (${jobs.length})</button>
          <button className="pill-btn" onClick=${() => setModal("memory")}>Memory (${memory_stats.total})</button>
          <button className="pill-btn" onClick=${() => setModal("activity")}>Audit Log</button>
          ${isLocalHost && html`
            <button
              className=${`pill-btn ${settings.mini_pet_enabled ? "active" : ""}`}
              onClick=${async () => {
                const res = await api("/api/pet/toggle", {
                  method: "POST",
                  body: JSON.stringify({ enabled: !settings.mini_pet_enabled }),
                });
                if (res.settings) setBoot((prev) => ({ ...prev, settings: res.settings }));
              }}
            >
              ${settings.mini_pet_enabled ? "Mini Pet: ON" : "Mini Pet: OFF"}
            </button>
          `}
          ${isLocalHost && html`
            <button className="pill-btn active" onClick=${openPhoneModal}>Phone App</button>
          `}
          <button
            className=${`pill-btn ${phoneVoice ? "active" : ""}`}
            onClick=${() => {
              const next = !phoneVoice;
              setPhoneVoice(next);
              localStorage.setItem("srasti_phone_voice", next ? "1" : "0");
              if (!next && "speechSynthesis" in window) {
                window.speechSynthesis.cancel();
              }
            }}
          >
            ${phoneVoice ? "Phone Voice: ON" : "Phone Voice: OFF"}
          </button>
          <button className=${`pill-btn ${hasProviderKey ? "active" : "amber"}`} onClick=${() => setModal("settings")}>
            ${hasProviderKey ? "Settings & Vault" : "Add AI Key"}
          </button>
        </div>
      </header>

      <!-- Main 3-Column HUD -->
      <div className="hud-grid">
        <!-- Left Column: System Telemetry, Desktop Controls & Connected Apps -->
        <div className="col">
          <div className="panel">
            <div className="panel-header">
              <span className="panel-title">8. System Information</span>
              <span className="panel-badge">${system.battery_percent != null ? `BAT ${system.battery_percent}%` : "AC POWER"}</span>
            </div>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">CPU Load</div>
                <div className="metric-val">${system.cpu_percent}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Memory</div>
                <div className="metric-val">${system.memory_percent}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Disk Used</div>
                <div className="metric-val">${system.disk_percent}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Volume / Bright</div>
                <div className="metric-val">${system.volume ?? "--"}% / ${system.brightness ?? "--"}%</div>
              </div>
            </div>
            <div className="activity-sub" style=${{ marginTop: "8px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              Focus: ${system.active_window || "Desktop"}
            </div>
            <div className="slider-row">
              <span>Vol</span>
              <input type="range" min="0" max="100" value=${system.volume ?? 50} onChange=${(e) => handleQuickAction("set_volume", { level: Number(e.target.value) })} />
            </div>
            <div className="slider-row">
              <span>Brg</span>
              <input type="range" min="0" max="100" value=${system.brightness ?? 70} onChange=${(e) => handleQuickAction("set_brightness", { level: Number(e.target.value) })} />
            </div>
            <div style=${{ display: "flex", gap: "5px", flexWrap: "wrap", marginTop: "8px" }}>
              <button className="small-btn" onClick=${() => handleQuickAction("media_control", { action: "play_pause" })}>Play/Pause</button>
              <button className="small-btn" onClick=${() => handleQuickAction("media_control", { action: "next" })}>Next</button>
              <button className="small-btn" onClick=${() => handleQuickAction("take_screenshot")}>Screenshot</button>
              <button className="small-btn" onClick=${() => handleQuickAction("read_screen_ocr")}>Screen OCR</button>
              <button className="small-btn" onClick=${() => handleQuickAction("organize_downloads", { target_folder: "downloads", dry_run: false })}>Sort Downloads</button>
              <button className="small-btn" onClick=${() => api("/api/skydive/clear", { method: "POST" })}>Clear Overlay</button>
            </div>
            ${skydivePreview && html`
              <div style=${{ marginTop: "8px", border: "1px solid var(--border-hud)", borderRadius: "8px", overflow: "hidden" }}>
                <img src=${skydivePreview} style=${{ width: "100%", display: "block", maxHeight: "120px", objectFit: "cover" }} />
              </div>
            `}
          </div>

          <div className="panel" style=${{ flex: 1 }}>
            <div className="panel-header">
              <span className="panel-title">4. Connected Applications</span>
              <span className="panel-badge">${integrations.filter((i) => i.status !== "disconnected").length}/${integrations.length}</span>
            </div>
            <div className="scroll-area">
              ${integrations.map(
                (i) => html`
                  <div key=${i.id} className="list-item list-row">
                    <div>
                      <div><span className=${`status-dot ${statusDot(i.status)}`}></span><strong>${i.name}</strong></div>
                      <div className="activity-sub">${i.status} · ${i.mode}</div>
                    </div>
                    <div style=${{ display: "flex", gap: "4px" }}>
                      ${i.status === "disconnected"
                        ? html`<button className="small-btn" onClick=${() => setModal({ integration: i })}>Connect</button>`
                        : html`
                            <button className="small-btn" onClick=${async () => {
                              const r = await api(`/api/integrations/${i.id}/check`, { method: "POST" });
                              setMessages((prev) => [...prev, { role: "assistant", content: JSON.stringify(r, null, 2) }]);
                            }}>Check</button>
                            <button className="small-btn" onClick=${async () => {
                              await api(`/api/integrations/${i.id}/disconnect`, { method: "POST" });
                              loadBootstrap();
                            }}>Off</button>
                          `}
                    </div>
                  </div>
                `
              )}
            </div>
          </div>
        </div>

        <!-- Center Column: AI Orb, Status, Confirmations & Conversation -->
        <div className="center-col">
          <div className="orb-stage">
            <div className="orb-wrap">
              <${CoreOrb} status=${orbState.status} audioRef=${audioRef} privacyMode=${privacy} mood=${moodState?.mood || "sweet"} />
              <div className="orb-meta">
                <div className="panel-title">1. SRASTI Status · Mood: ${moodState?.label || "Sweet & Loving"}</div>
                <div className="state-label" style=${{ color: moodState?.accent || "var(--cyan)" }}>${privacy ? "PRIVACY LOCK" : orbState.status}</div>
                <div className="activity-sub">
                  ${orbState.activity || (activeTask ? `Running: ${activeTask.title}` : "Standing by for your command, Sir.")}
                </div>
                <div style=${{ display: "flex", gap: "5px", flexWrap: "wrap", marginTop: "4px" }}>
                  ${["auto", "sweet", "playful", "caring", "focus"].map((m) => html`
                    <button
                      key=${m}
                      className=${`small-btn ${(settings.conversation_mood || "auto") === m ? "active" : ""}`}
                      style=${(settings.conversation_mood || "auto") === m ? { borderColor: "var(--cyan)", color: "var(--cyan)" } : {}}
                      onClick=${async () => {
                        const r = await api("/api/mood", { method: "POST", body: JSON.stringify({ mood: m }) });
                        if (r.mood) setMoodState(r.mood);
                        if (r.settings) setBoot((prev) => ({ ...prev, settings: r.settings }));
                      }}
                    >
                      ${m.toUpperCase()}
                    </button>
                  `)}
                </div>
                ${activeTask && html`
                  <button className="pill-btn danger" style=${{ alignSelf: "flex-start" }} onClick=${() => api(`/api/tasks/${activeTask.id}/stop`, { method: "POST" })}>
                    Stop Active Task
                  </button>
                `}
              </div>
            </div>

            <div className="voice-controls">
              <div className="panel-title">2. Microphone Status</div>
              <div className="activity-sub">
                ${!mic_available ? "No Mic Detected" : mic_paused ? "Mic Paused" : `${micMode.toUpperCase()} · Wake: ${settings.wake_word_enabled ? "ON" : "OFF"}`}
              </div>
              <div className="activity-sub" style=${{ color: "var(--cyan)", fontSize: "11px", textAlign: "right" }}>
                ${voiceStatus || "Ready"}
              </div>
              <div className="mic-meter-wrap">
                <div ref=${micMeterFillRef} className="mic-meter-fill" style=${{ width: "0%" }}></div>
              </div>
              <div style=${{ display: "flex", gap: "6px", flexWrap: "wrap", justifyContent: "flex-end" }}>
                <button
                  className=${`pill-btn ${settings.wake_word_enabled ? "active" : ""}`}
                  onClick=${async () => {
                    const res = await api("/api/settings", {
                      method: "POST",
                      body: JSON.stringify({ wake_word_enabled: !settings.wake_word_enabled }),
                    });
                    setBoot((prev) => ({ ...prev, settings: res.settings }));
                  }}
                >
                  ${settings.wake_word_enabled ? "Wake: Hey SRASTI" : "Always Listening"}
                </button>
                <button
                  className=${`pill-btn ${micMode === "ptt" ? "active" : ""}`}
                  onClick=${() => api("/api/voice/listen-once", { method: "POST" })}
                >
                  Talk Now
                </button>
                <button
                  className=${`pill-btn ${pttHeld ? "active" : ""}`}
                  onPointerDown=${() => { setPttHeld(true); api("/api/voice/ptt/start", { method: "POST" }); }}
                >
                  Hold PTT
                </button>
                <button className=${`pill-btn ${mic_paused ? "amber" : ""}`} onClick=${toggleMicPause}>
                  ${mic_paused ? "Resume" : "Pause"}
                </button>
              </div>
            </div>
          </div>

          ${confirmations.length > 0 && html`
            <div className="confirm-banner">
              <div className="confirm-text">
                <strong>Permission Required:</strong> ${confirmations[0].summary}
              </div>
              <div className="confirm-actions">
                <button className="pill-btn active" onClick=${() => api(`/api/confirmations/${confirmations[0].id}`, { method: "POST", body: JSON.stringify({ approved: true }) })}>
                  Approve
                </button>
                <button className="pill-btn danger" onClick=${() => api(`/api/confirmations/${confirmations[0].id}`, { method: "POST", body: JSON.stringify({ approved: false }) })}>
                  Deny
                </button>
              </div>
            </div>
          `}

          <div className="panel chat-panel">
            <div className="panel-header">
              <span className="panel-title">Conversational Core (English · Hindi · Hinglish)</span>
              <button className="small-btn" onClick=${async () => { await api("/api/chat/clear", { method: "POST" }); setMessages([]); }}>Clear</button>
            </div>
            <div className="scroll-area chat-stream">
              ${messages.length === 0 && html`
                <div className="msg assistant">
                  <div className="msg-role">SRASTI</div>
                  Namaste Sir. All core systems are online. Say "Hey SRASTI" or type a command in English, Hindi, or Hinglish.
                </div>
              `}
              ${messages.map(
                (m, idx) => html`
                  <div key=${idx} className=${`msg ${m.role}`}>
                    <div className="msg-role">${m.role === "user" ? settings.user_name || "You" : "SRASTI"}</div>
                    ${m.content}
                  </div>
                `
              )}
              <div ref=${chatEndRef} />
            </div>
          </div>

          <div className="command-box">
            <div className="quick-chips">
              ${[
                "Explain Thermodynamics",
                "What's on my screen?",
                "Highlight Settings on screen",
                "Flirt with me",
                "What's happening on my laptop?",
                "Chrome kholo",
              ].map((q) => html`<button key=${q} className="chip" onClick=${() => sendCommand(q)}>${q}</button>`)}
            </div>
            <div className="input-row">
              <input
                className="cmd-input"
                value=${input}
                onInput=${(e) => setInput(e.target.value)}
                onKeyDown=${(e) => e.key === "Enter" && sendCommand()}
                placeholder="Type a command or ask SRASTI in English, Hindi, or Hinglish..."
              />
              <button className="send-btn" disabled=${sending} onClick=${() => sendCommand()}>
                ${sending ? "Thinking..." : "Send"}
              </button>
            </div>
          </div>
        </div>

        <!-- Right Column: Recent Tasks, Notifications & Memory Status -->
        <div className="col">
          <div className="panel" style=${{ flex: 1 }}>
            <div className="panel-header">
              <span className="panel-title">5. Recent Tasks</span>
              <button className="small-btn" onClick=${() => api("/api/tasks/stop-all", { method: "POST" })}>Stop All</button>
            </div>
            <div className="scroll-area">
              ${tasks.length === 0 && html`<div className="activity-sub">No tasks executed yet.</div>`}
              ${tasks.map(
                (t) => html`
                  <div key=${t.id} className="list-item">
                    <div className="list-row">
                      <strong style=${{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>${t.title}</strong>
                      <span className="panel-badge">${t.status}</span>
                    </div>
                    ${t.steps?.length > 0 && html`
                      <div className="activity-sub" style=${{ marginTop: "4px" }}>
                        ${t.steps.map((s) => `${s.step} [${s.status}]`).join(" → ")}
                      </div>
                    `}
                  </div>
                `
              )}
            </div>
          </div>

          <div className="panel" style=${{ height: "200px" }}>
            <div className="panel-header">
              <span className="panel-title">6. Notifications (${unreadCount} new)</span>
              <button className="small-btn" onClick=${async () => { await api("/api/notifications/read", { method: "POST" }); loadBootstrap(); }}>Mark Read</button>
            </div>
            <div className="scroll-area">
              ${notifications.length === 0 && html`<div className="activity-sub">No notifications yet.</div>`}
              ${notifications.map(
                (n) => html`
                  <div key=${n.id} className="list-item">
                    <div className="list-row">
                      <strong>${n.title}</strong>
                      <span className="panel-badge">${n.source}</span>
                    </div>
                    <div className="activity-sub">${n.message}</div>
                  </div>
                `
              )}
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <span className="panel-title">7. Memory Status</span>
              <button className="small-btn" onClick=${() => setModal("memory")}>Manage</button>
            </div>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Stored Memories</div>
                <div className="metric-val">${memory_stats.total}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Startup Hook</div>
                <div className="metric-val">${startup_enabled ? "ON" : "OFF"}</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      ${modal === "memory" && html`
        <${MemoryModal}
          memories=${memories}
          onClose=${() => setModal(null)}
          onAdd=${async (item) => { await api("/api/memories", { method: "POST", body: JSON.stringify(item) }); loadBootstrap(); }}
          onDelete=${async (id) => { await api(`/api/memories/${id}`, { method: "DELETE" }); loadBootstrap(); }}
          onExport=${() => window.open("/api/memories/export", "_blank")}
        />
      `}

      ${modal === "settings" && html`
        <${SettingsModal}
          settings=${settings}
          vaultKeys=${vault_keys}
          startupEnabled=${startup_enabled}
          onSaveSettings=${async (updates) => { await api("/api/settings", { method: "POST", body: JSON.stringify(updates) }); loadBootstrap(); }}
          onSaveSecret=${async (name, value) => { await api("/api/vault", { method: "POST", body: JSON.stringify({ name, value }) }); loadBootstrap(); }}
          onToggleStartup=${async (enabled) => { await api(`/api/startup?enabled=${enabled}`, { method: "POST" }); loadBootstrap(); }}
          onClose=${() => setModal(null)}
        />
      `}

      ${modal === "activity" && html`<${ActivityModal} logs=${activity_logs} onClose=${() => setModal(null)} />`}

      ${modal === "jobs" && html`
        <${JobsModal}
          jobs=${jobs}
          onCreateJob=${async (j) => { await api("/api/jobs", { method: "POST", body: JSON.stringify(j) }); loadBootstrap(); }}
          onRunJob=${async (id) => { await api(`/api/jobs/${id}/run`, { method: "POST" }); loadBootstrap(); }}
          onToggleJob=${async (id, enabled) => { await api(`/api/jobs/${id}?enabled=${enabled}`, { method: "PATCH" }); loadBootstrap(); }}
          onDeleteJob=${async (id) => { await api(`/api/jobs/${id}`, { method: "DELETE" }); loadBootstrap(); }}
          onClose=${() => setModal(null)}
        />
      `}

      ${modal === "mobile" && html`
        <${MobilePairModal}
          info=${mobileInfo}
          loading=${mobileLoading}
          onRotatePin=${async () => {
            const res = await api("/api/mobile/regenerate-pin", { method: "POST" });
            if (res.ok) {
              setMobileInfo((prev) => (prev ? { ...prev, pin: res.pin } : prev));
            }
          }}
          onClose=${() => setModal(null)}
        />
      `}

      ${modal && typeof modal === "object" && modal.integration && html`
        <${IntegrationModal}
          integration=${modal.integration}
          onConnect=${async (id, payload) => {
            const res = await api(`/api/integrations/${id}/connect`, { method: "POST", body: JSON.stringify(payload) });
            await loadBootstrap();
            return res;
          }}
          onClose=${() => setModal(null)}
        />
      `}
    </div>
  `;
}

ReactDOM.createRoot(document.getElementById("root")).render(html`<${App} />`);
