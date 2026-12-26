import { useEffect, useRef } from "react";

interface DnaHelixCanvasProps {
  className?: string;
  /** Tilt angle in radians for cinematic diagonal orientation */
  tilt?: number;
  /** Base pairs to render along the strand */
  pairs?: number;
  /** Rotation speed multiplier */
  speed?: number;
  /** Pause animation externally (WCAG 2.2.2) */
  paused?: boolean;
  /** Variant tunes visual intensity and density */
  variant?: "hero" | "splash" | "mini";
  /** Render ambient 3D particles drifting in depth */
  particles?: boolean;
}

interface RenderNode {
  z: number;
  draw: (ctx: CanvasRenderingContext2D) => void;
}

const BASE_PAIRS: Array<[string, string]> = [
  ["#34D399", "#FB7185"], // A - T (2 H-bonds)
  ["#38BDF8", "#FBBF24"], // C - G (3 H-bonds)
  ["#FB7185", "#34D399"], // T - A
  ["#FBBF24", "#38BDF8"], // G - C
];

const H_BOND_COUNTS = [2, 3, 2, 3];

/**
 * Pure HTML5 Canvas 3D-projected B-form DNA double-helix renderer.
 * Features major/minor groove phase asymmetry (~132°), depth-sorted specular
 * nucleotide spheres, hydrogen-bond rung gaps, backbone glow ribbons, and
 * drifting microscopic bokeh particles.
 */
export function DnaHelixCanvas({
  className = "",
  tilt = -0.26,
  pairs = 26,
  speed = 1,
  paused = false,
  variant = "hero",
  particles = true,
}: DnaHelixCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let rafId = 0;
    let phase = 0.6;
    let lastTime = performance.now();

    // Deterministic seeded particles for depth parallax
    const particleCount = particles ? (variant === "splash" ? 62 : variant === "hero" ? 38 : 0) : 0;
    const bokeh = Array.from({ length: particleCount }, (_, i) => {
      const s1 = Math.sin(i * 12.9898) * 43758.5453;
      const s2 = Math.sin(i * 78.233) * 43758.5453;
      const s3 = Math.sin(i * 37.719) * 43758.5453;
      const r1 = s1 - Math.floor(s1);
      const r2 = s2 - Math.floor(s2);
      const r3 = s3 - Math.floor(s3);
      return {
        x: r1,
        y: r2,
        z: 0.25 + r3 * 0.75,
        radius: 0.9 + r3 * 2.4,
        vy: 0.008 + (1 - r3) * 0.018,
        hue: i % 3 === 0 ? "34, 211, 238" : i % 3 === 1 ? "52, 211, 153" : "129, 140, 248",
      };
    });

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.round(rect.width * dpr));
      canvas.height = Math.max(1, Math.round(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);

    const drawSphere = (
      c: CanvasRenderingContext2D,
      x: number,
      y: number,
      r: number,
      color: string,
      alpha: number,
      glowColor: string,
    ) => {
      // Soft outer phosphor halo
      if (variant !== "mini" && alpha > 0.45) {
        c.save();
        c.globalAlpha = alpha * 0.34;
        const halo = c.createRadialGradient(x, y, r * 0.2, x, y, r * 3.1);
        halo.addColorStop(0, glowColor);
        halo.addColorStop(1, "rgba(0,0,0,0)");
        c.fillStyle = halo;
        c.beginPath();
        c.arc(x, y, r * 3.1, 0, Math.PI * 2);
        c.fill();
        c.restore();
      }

      // 3D specular sphere shading
      c.save();
      c.globalAlpha = alpha;
      const grad = c.createRadialGradient(x - r * 0.34, y - r * 0.36, r * 0.08, x, y, r);
      grad.addColorStop(0, "#FFFFFF");
      grad.addColorStop(0.28, color);
      grad.addColorStop(0.88, color);
      grad.addColorStop(1, "rgba(4, 10, 20, 0.92)");
      c.fillStyle = grad;
      c.beginPath();
      c.arc(x, y, r, 0, Math.PI * 2);
      c.fill();
      c.restore();
    };

    const render = (now: number) => {
      const dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;

      if (!paused && !reduceMotion) {
        phase += dt * 1.15 * speed;
      }

      const w = canvas.getBoundingClientRect().width;
      const h = canvas.getBoundingClientRect().height;
      ctx.clearRect(0, 0, w, h);

      // Ambient drifting particles
      for (const p of bokeh) {
        if (!paused && !reduceMotion) {
          p.y -= p.vy * dt * speed;
          if (p.y < -0.05) p.y = 1.05;
        }
        const px = p.x * w + Math.sin(phase * 0.6 + p.y * 8) * 10 * p.z;
        const py = p.y * h;
        const alpha = 0.12 + p.z * 0.38;
        ctx.beginPath();
        ctx.fillStyle = `rgba(${p.hue}, ${alpha})`;
        ctx.arc(px, py, p.radius, 0, Math.PI * 2);
        ctx.fill();
      }

      const cx = w * 0.5;
      const cy = h * 0.5;
      const radius = variant === "mini" ? Math.min(w, h) * 0.28 : Math.min(w, h) * 0.22;
      const helixLength = variant === "mini" ? h * 0.84 : Math.max(h * 1.12, w * 0.82);
      const cosT = Math.cos(tilt);
      const sinT = Math.sin(tilt);
      const fov = 920;

      // Subtle B-form groove asymmetry (~138° between backbones instead of flat 180°)
      const strandOffset = 2.42;
      const twistPerStep = 0.42;

      const project = (lx: number, ly: number, lz: number) => {
        const rx = lx * cosT - ly * sinT;
        const ry = lx * sinT + ly * cosT;
        const scale = fov / (fov + lz + radius * 1.6);
        return {
          x: cx + rx * scale,
          y: cy + ry * scale,
          scale,
          z: lz,
        };
      };

      const strandA: Array<{ x: number; y: number; scale: number; z: number }> = [];
      const strandB: Array<{ x: number; y: number; scale: number; z: number }> = [];
      const nodes: RenderNode[] = [];

      for (let i = 0; i < pairs; i++) {
        const t = i / (pairs - 1) - 0.5;
        const yPos = t * helixLength;
        const angleA = phase + i * twistPerStep;
        const angleB = angleA + strandOffset;

        const pA = project(Math.cos(angleA) * radius, yPos, Math.sin(angleA) * radius);
        const pB = project(Math.cos(angleB) * radius, yPos, Math.sin(angleB) * radius);
        strandA.push(pA);
        strandB.push(pB);

        const [colorA, colorB] = BASE_PAIRS[i % BASE_PAIRS.length];
        const hbonds = H_BOND_COUNTS[i % H_BOND_COUNTS.length];
        const midZ = (pA.z + pB.z) * 0.5;
        const depthNormA = Math.max(0.22, Math.min(1, 0.65 - (pA.z / (radius * 1.25)) * 0.42));
        const depthNormB = Math.max(0.22, Math.min(1, 0.65 - (pB.z / (radius * 1.25)) * 0.42));
        const rungAlpha = Math.max(0.18, Math.min(0.95, 0.58 - (midZ / (radius * 1.4)) * 0.38));

        // Base-pair rung with split nitrogenous bases and hydrogen bond gap
        nodes.push({
          z: midZ - 2,
          draw: (c) => {
            const mx1 = pA.x + (pB.x - pA.x) * 0.44;
            const my1 = pA.y + (pB.y - pA.y) * 0.44;
            const mx2 = pA.x + (pB.x - pA.x) * 0.56;
            const my2 = pA.y + (pB.y - pA.y) * 0.56;
            const avgScale = (pA.scale + pB.scale) * 0.5;
            const baseWidth = variant === "mini" ? 1.8 : 4.2;

            c.save();
            c.lineCap = "round";
            c.globalAlpha = rungAlpha * 0.92;

            // Left nucleotide stick
            c.strokeStyle = colorA;
            c.lineWidth = Math.max(1.1, baseWidth * avgScale);
            c.beginPath();
            c.moveTo(pA.x, pA.y);
            c.lineTo(mx1, my1);
            c.stroke();

            // Right nucleotide stick
            c.strokeStyle = colorB;
            c.beginPath();
            c.moveTo(mx2, my2);
            c.lineTo(pB.x, pB.y);
            c.stroke();

            // Hydrogen bond bridge dots in center
            if (variant !== "mini") {
              c.fillStyle = "rgba(226, 244, 255, 0.85)";
              const dx = mx2 - mx1;
              const dy = my2 - my1;
              const len = Math.hypot(dx, dy) || 1;
              const nx = -dy / len;
              const ny = dx / len;
              const midX = (mx1 + mx2) * 0.5;
              const midY = (my1 + my2) * 0.5;
              for (let b = 0; b < hbonds; b++) {
                const offset = (b - (hbonds - 1) / 2) * 3.1 * avgScale;
                c.beginPath();
                c.arc(midX + nx * offset, midY + ny * offset, Math.max(0.75, 1.15 * avgScale), 0, Math.PI * 2);
                c.fill();
              }
            }
            c.restore();
          },
        });

        // Sugar-phosphate backbone nodes
        const sphereR = variant === "mini" ? 3.2 : variant === "splash" ? 7.8 : 6.4;
        nodes.push({
          z: pA.z,
          draw: (c) => drawSphere(c, pA.x, pA.y, sphereR * pA.scale, "#22D3EE", depthNormA, "rgba(34, 211, 238, 0.9)"),
        });
        nodes.push({
          z: pB.z,
          draw: (c) => drawSphere(c, pB.x, pB.y, sphereR * pB.scale, "#818CF8", depthNormB, "rgba(129, 140, 248, 0.9)"),
        });
      }

      // Smooth backbone ribbons behind depth-sorted spheres
      const drawRibbon = (pts: typeof strandA, color: string, glow: string) => {
        if (pts.length < 2) return;
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        for (let i = 1; i < pts.length - 1; i++) {
          const xc = (pts[i].x + pts[i + 1].x) * 0.5;
          const yc = (pts[i].y + pts[i + 1].y) * 0.5;
          ctx.quadraticCurveTo(pts[i].x, pts[i].y, xc, yc);
        }
        const last = pts[pts.length - 1];
        ctx.lineTo(last.x, last.y);
        ctx.strokeStyle = glow;
        ctx.lineWidth = variant === "mini" ? 3.8 : 11;
        ctx.lineCap = "round";
        ctx.stroke();

        ctx.strokeStyle = color;
        ctx.lineWidth = variant === "mini" ? 1.5 : 3.2;
        ctx.stroke();
        ctx.restore();
      };

      drawRibbon(strandA, "rgba(34, 211, 238, 0.62)", "rgba(34, 211, 238, 0.14)");
      drawRibbon(strandB, "rgba(129, 140, 248, 0.62)", "rgba(129, 140, 248, 0.14)");

      // Painter's algorithm: farthest Z first
      nodes.sort((a, b) => b.z - a.z);
      for (const n of nodes) n.draw(ctx);

      if (!paused && !reduceMotion) {
        rafId = window.requestAnimationFrame(render);
      }
    };

    rafId = window.requestAnimationFrame(render);
    return () => {
      window.cancelAnimationFrame(rafId);
      ro.disconnect();
    };
  }, [tilt, pairs, speed, paused, variant, particles]);

  return <canvas ref={canvasRef} aria-hidden="true" className={`block h-full w-full ${className}`} />;
}
