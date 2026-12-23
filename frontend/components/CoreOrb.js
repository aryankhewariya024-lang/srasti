const { useEffect, useRef } = React;
const html = htm.bind(React.createElement);

function getMoodPalette(status, mood, privacyMode) {
  if (privacyMode) {
    return { main: "#ffab00", sec: "#ff6d00", blush: "rgba(255,171,0,0.22)", glow: "rgba(255,171,0,0.36)" };
  }
  if (status === "thinking") {
    return { main: "#448aff", sec: "#00e5ff", blush: "rgba(68,138,255,0.18)", glow: "rgba(41,121,255,0.45)" };
  }
  switch (mood) {
    case "playful":
      return { main: "#ff7eb6", sec: "#00e5ff", blush: "rgba(255,126,182,0.34)", glow: "rgba(255,126,182,0.42)" };
    case "caring":
      return { main: "#4de8c2", sec: "#00e5ff", blush: "rgba(77,232,194,0.24)", glow: "rgba(77,232,194,0.38)" };
    case "focus":
      return { main: "#2979ff", sec: "#00e5ff", blush: "rgba(41,121,255,0.16)", glow: "rgba(41,121,255,0.42)" };
    case "protective":
      return { main: "#ff9100", sec: "#ff5252", blush: "rgba(255,110,64,0.30)", glow: "rgba(255,145,0,0.44)" };
    case "sweet":
    default:
      return { main: "#00e5ff", sec: "#ff80ab", blush: "rgba(255,128,171,0.28)", glow: "rgba(0,229,255,0.44)" };
  }
}

export function CoreOrb({ status, audioRef, privacyMode, mood = "sweet" }) {
  const canvasRef = useRef(null);
  const stateRef = useRef({ status, privacyMode, mood });

  useEffect(() => {
    stateRef.current = { status, privacyMode, mood };
  }, [status, privacyMode, mood]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let animId = 0;
    let phase = 0;
    let smoothAudio = 0;
    let smoothMouth = 0;
    let blinkTimer = 140;
    let blinkVal = 0;
    let winkSide = 0;

    const render = () => {
      const { status: st, privacyMode: priv, mood: activeMood } = stateRef.current;
      const audio = audioRef?.current || { micLevel: 0, ttsLevel: 0 };
      const rawLvl = st === "speaking" ? (audio.ttsLevel || 0.28) : st === "listening" ? (audio.micLevel || 0.08) : 0;
      smoothAudio += (rawLvl - smoothAudio) * 0.22;

      const w = canvas.width;
      const h = canvas.height;
      const cx = w / 2;
      const cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      const speed = st === "thinking" ? 0.05 : st === "speaking" ? 0.036 : st === "listening" ? 0.026 : 0.015;
      phase += speed;

      const pal = getMoodPalette(st, activeMood, priv);
      const pulse = Math.sin(phase * 2) * 2.2 + smoothAudio * 14;

      // Ambient holographic aura
      const aura = ctx.createRadialGradient(cx, cy, 18, cx, cy, 88 + pulse * 0.6);
      aura.addColorStop(0, pal.glow);
      aura.addColorStop(0.6, "rgba(0, 120, 215, 0.10)");
      aura.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(cx, cy, 90 + pulse * 0.6, 0, Math.PI * 2);
      ctx.fill();

      // Outer segmented HUD arcs
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(phase * 0.7);
      ctx.strokeStyle = pal.main;
      ctx.globalAlpha = 0.75;
      ctx.lineWidth = 2;
      for (let i = 0; i < 6; i++) {
        const a0 = (i * Math.PI) / 3 + 0.12;
        const a1 = ((i + 1) * Math.PI) / 3 - 0.18;
        ctx.beginPath();
        ctx.arc(0, 0, 78, a0, a1);
        ctx.stroke();
      }
      ctx.restore();

      // Counter-rotating dashed inner ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-phase * 1.1);
      ctx.strokeStyle = pal.sec;
      ctx.globalAlpha = 0.65;
      ctx.lineWidth = 1.5;
      ctx.setLineDash([7, 6]);
      ctx.beginPath();
      ctx.arc(0, 0, 67, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Radial voice waveform bars around face
      const bars = 48;
      ctx.save();
      ctx.translate(cx, cy);
      for (let i = 0; i < bars; i++) {
        const angle = (i / bars) * Math.PI * 2;
        const harmonic = Math.sin(phase * 4.5 + i * 0.55) * 0.5 + 0.5;
        const amp = 2.5 + harmonic * 3.5 + smoothAudio * 15 * (0.45 + harmonic * 0.85);
        const r0 = 51;
        const r1 = r0 + amp;
        ctx.strokeStyle = i % 2 === 0 ? pal.main : pal.sec;
        ctx.globalAlpha = 0.55 + smoothAudio * 0.45;
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(Math.cos(angle) * r0, Math.sin(angle) * r0);
        ctx.lineTo(Math.cos(angle) * r1, Math.sin(angle) * r1);
        ctx.stroke();
      }
      ctx.restore();

      // Luminous face sphere
      const faceR = 47 + Math.sin(phase * 1.6) * 0.8;
      const faceGrad = ctx.createRadialGradient(cx - 10, cy - 14, 6, cx, cy, faceR);
      faceGrad.addColorStop(0, "rgba(22, 54, 92, 0.96)");
      faceGrad.addColorStop(0.75, "rgba(8, 24, 46, 0.96)");
      faceGrad.addColorStop(1, "rgba(4, 14, 30, 0.98)");
      ctx.fillStyle = faceGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, faceR, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = pal.main;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.arc(cx, cy, faceR, 0, Math.PI * 2);
      ctx.stroke();

      // Subtle cheek blush
      ctx.fillStyle = pal.blush;
      ctx.beginPath();
      ctx.ellipse(cx - 21, cy + 5, 8.5, 5, 0, 0, Math.PI * 2);
      ctx.ellipse(cx + 21, cy + 5, 8.5, 5, 0, 0, Math.PI * 2);
      ctx.fill();

      // Blink & occasional playful wink
      blinkTimer -= 1;
      if (blinkTimer <= 0) {
        blinkTimer = 150 + Math.floor(Math.random() * 110);
        winkSide = activeMood === "playful" && Math.random() < 0.35 ? 1 : 0;
        blinkVal = 1.0;
      }
      if (blinkVal > 0) {
        blinkVal = Math.max(0, blinkVal - 0.14);
      }

      // Subtle alive eye gaze
      const gazeX = st === "thinking" ? Math.sin(phase * 1.3) * 3.2 : Math.sin(phase * 0.45) * 1.3;
      const gazeY = st === "thinking" ? -2.2 : st === "listening" ? 0.5 : Math.cos(phase * 0.35) * 0.8;

      const drawEye = (ex, ey, isRight) => {
        const localBlink = winkSide === 1 && !isRight ? 0 : blinkVal;
        const eyeOpen = Math.max(0.08, 1 - Math.sin(localBlink * Math.PI));

        // Eyebrow
        ctx.save();
        ctx.strokeStyle = "#d9f8ff";
        ctx.lineWidth = 2.0;
        ctx.lineCap = "round";
        ctx.beginPath();
        const browTilt = activeMood === "protective" ? (isRight ? -4 : 4)
          : activeMood === "playful" ? (isRight ? -3 : -1)
          : activeMood === "caring" ? (isRight ? 1.5 : -1.5)
          : 0;
        const browLift = st === "listening" ? -2.5 : 0;
        ctx.moveTo(ex - 9, ey - 12 + browLift - browTilt * 0.5);
        ctx.quadraticCurveTo(ex, ey - 15 + browLift, ex + 9, ey - 12 + browLift + browTilt * 0.5);
        ctx.stroke();
        ctx.restore();

        // Eye socket + iris
        ctx.save();
        ctx.beginPath();
        const ry = 7.8 * eyeOpen;
        ctx.ellipse(ex, ey, 7.6, ry, 0, 0, Math.PI * 2);
        ctx.fillStyle = "#04101f";
        ctx.fill();
        ctx.clip();

        if (eyeOpen > 0.22) {
          const irisGrad = ctx.createRadialGradient(ex + gazeX, ey + gazeY, 1, ex + gazeX, ey + gazeY, 6.2);
          irisGrad.addColorStop(0, "#ffffff");
          irisGrad.addColorStop(0.42, pal.main);
          irisGrad.addColorStop(1, "#004d80");
          ctx.fillStyle = irisGrad;
          ctx.beginPath();
          ctx.arc(ex + gazeX, ey + gazeY, 5.4, 0, Math.PI * 2);
          ctx.fill();

          // Specular catchlight
          ctx.fillStyle = "#ffffff";
          ctx.beginPath();
          ctx.arc(ex + gazeX - 2, ey + gazeY - 2, 1.7, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();

        // Upper eyelash arc
        ctx.strokeStyle = pal.main;
        ctx.lineWidth = 1.9;
        ctx.beginPath();
        ctx.ellipse(ex, ey, 7.8, Math.max(0.8, ry), 0, Math.PI, Math.PI * 2);
        ctx.stroke();
      };

      drawEye(cx - 16, cy - 8, false);
      drawEye(cx + 16, cy - 8, true);

      // Voice-reactive lip-sync mouth
      const targetMouth = st === "speaking"
        ? Math.min(1, 0.22 + smoothAudio * 0.85 + Math.abs(Math.sin(phase * 6.5)) * 0.35)
        : st === "listening"
        ? Math.min(0.42, 0.08 + smoothAudio * 0.5)
        : 0;
      smoothMouth += (targetMouth - smoothMouth) * 0.32;

      const my = cy + 17;
      const smileLift = activeMood === "protective" ? -3
        : activeMood === "playful" ? 4.5
        : activeMood === "caring" ? 2.2
        : st === "thinking" ? 0.5 : 3.5;

      ctx.save();
      if (smoothMouth > 0.09) {
        const openH = 1.5 + smoothMouth * 8.5;
        const mouthW = 11 + smoothMouth * 3;
        ctx.fillStyle = "rgba(0, 229, 255, 0.25)";
        ctx.strokeStyle = pal.main;
        ctx.lineWidth = 2.1;
        ctx.beginPath();
        ctx.moveTo(cx - mouthW, my);
        ctx.quadraticCurveTo(cx, my - openH * 0.45, cx + mouthW, my);
        ctx.quadraticCurveTo(cx, my + openH * 1.25 + smileLift * 0.3, cx - mouthW, my);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else {
        ctx.strokeStyle = pal.main;
        ctx.lineWidth = 2.2;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(cx - 11, my);
        ctx.quadraticCurveTo(cx, my + smileLift * 1.4, cx + 11, my);
        ctx.stroke();
      }
      ctx.restore();

      animId = requestAnimationFrame(render);
    };

    animId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(animId);
  }, []);

  return html`<canvas ref=${canvasRef} width="190" height="190" className="orb-canvas" />`;
}
