const { useEffect, useRef } = React;
const html = htm.bind(React.createElement);

export function CoreOrb({ status, audioRef, privacyMode }) {
  const canvasRef = useRef(null);
  const stateRef = useRef({ status, privacyMode });

  useEffect(() => {
    stateRef.current = { status, privacyMode };
  }, [status, privacyMode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let animId = 0;
    let phase = 0;

    const render = () => {
      const { status: st, privacyMode: priv } = stateRef.current;
      const audio = audioRef?.current || { micLevel: 0, ttsLevel: 0 };
      const lvl = st === "speaking" ? audio.ttsLevel : audio.micLevel;
      const w = canvas.width;
      const h = canvas.height;
      const cx = w / 2;
      const cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      const speed = st === "thinking" ? 0.055 : st === "speaking" ? 0.04 : st === "listening" ? 0.028 : 0.014;
      phase += speed;

      const palette = priv
        ? { main: "#ffab00", sec: "#ff6d00", glow: "rgba(255,171,0,0.35)" }
        : st === "thinking"
        ? { main: "#2979ff", sec: "#00e5ff", glow: "rgba(41,121,255,0.45)" }
        : st === "speaking"
        ? { main: "#00e5ff", sec: "#00e676", glow: "rgba(0,229,255,0.5)" }
        : { main: "#00e5ff", sec: "#2979ff", glow: "rgba(0,229,255,0.35)" };

      const pulse = Math.sin(phase * 2) * 3 + (lvl || 0) * 16;

      // Ambient glow
      const grad = ctx.createRadialGradient(cx, cy, 10, cx, cy, 78 + pulse);
      grad.addColorStop(0, palette.glow);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, 80 + pulse, 0, Math.PI * 2);
      ctx.fill();

      // Outer segmented HUD ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(phase);
      ctx.strokeStyle = palette.main;
      ctx.lineWidth = 2;
      for (let i = 0; i < 6; i++) {
        const a0 = (i * Math.PI) / 3 + 0.1;
        const a1 = ((i + 1) * Math.PI) / 3 - 0.16;
        ctx.beginPath();
        ctx.arc(0, 0, 68, a0, a1);
        ctx.stroke();
      }
      ctx.restore();

      // Counter-rotating inner ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-phase * 1.6);
      ctx.strokeStyle = palette.sec;
      ctx.lineWidth = 1.6;
      ctx.setLineDash([8, 6]);
      ctx.beginPath();
      ctx.arc(0, 0, 54, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Reactive sound-wave ring
      const bars = 40;
      ctx.save();
      ctx.translate(cx, cy);
      for (let i = 0; i < bars; i++) {
        const angle = (i / bars) * Math.PI * 2;
        const wave = Math.sin(phase * 4 + i * 0.6) * 0.5 + 0.5;
        const amp = 4 + wave * 6 + (lvl || 0) * 20 * (0.4 + wave);
        const r0 = 36;
        const r1 = 36 + amp;
        ctx.strokeStyle = i % 2 === 0 ? palette.main : palette.sec;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(Math.cos(angle) * r0, Math.sin(angle) * r0);
        ctx.lineTo(Math.cos(angle) * r1, Math.sin(angle) * r1);
        ctx.stroke();
      }
      ctx.restore();

      // Core sphere
      const coreGrad = ctx.createRadialGradient(cx - 5, cy - 5, 2, cx, cy, 26 + pulse * 0.25);
      coreGrad.addColorStop(0, "#ffffff");
      coreGrad.addColorStop(0.4, palette.main);
      coreGrad.addColorStop(1, "rgba(0, 40, 80, 0.9)");
      ctx.fillStyle = coreGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, 25 + pulse * 0.25, 0, Math.PI * 2);
      ctx.fill();

      animId = requestAnimationFrame(render);
    };

    animId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(animId);
  }, []);

  return html`<canvas ref=${canvasRef} width="170" height="170" className="orb-canvas" />`;
}
