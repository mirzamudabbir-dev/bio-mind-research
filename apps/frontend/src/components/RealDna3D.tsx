import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  DNA_1BNA_ATOMS,
  DNA_1BNA_BONDS,
  DNA_1BNA_HBONDS,
  DNA_1BNA_RIBBONS,
} from "../data/dna1bna";

interface RealDna3DProps {
  className?: string;
  interactive?: boolean;
  paused?: boolean;
  speed?: number;
  tiltZ?: number;
  distance?: number;
  particles?: boolean;
  mode?: "hero" | "splash" | "mini" | "backdrop";
}

// Angstrom-scaled CPK atomic radii (C, N, O, P)
const ELEM_RADII = [0.46, 0.44, 0.43, 0.68];

// True DNA Base-Pair Colors (DA=Emerald Green, DT=Crimson Red, DC=Cobalt Blue, DG=Amber Gold)
const BASE_COLORS = [0x22c55e, 0xef4444, 0x3b82f6, 0xf59e0b];

// True CPK Element Colors (Carbon=Graphite Pearl, Nitrogen=Sapphire Blue, Oxygen=Crimson Red, Phosphorus=Amber Gold)
const CPK_COLORS = [0x94a3b8, 0x2563eb, 0xdc2626, 0xf59e0b];

function createStudioEnvironment(renderer: THREE.WebGLRenderer): THREE.Texture {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();

  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x090c12);

  const addPanel = (
    w: number,
    h: number,
    color: number,
    intensity: number,
    pos: [number, number, number],
  ) => {
    const geo = new THREE.PlaneGeometry(w, h);
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(color).multiplyScalar(intensity),
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(...pos);
    mesh.lookAt(0, 0, 0);
    envScene.add(mesh);
  };

  // Museum-grade neutral + warm/cool balanced softboxes
  addPanel(16, 7, 0xffffff, 2.8, [12, 13, 12]);
  addPanel(12, 12, 0x60a5fa, 1.85, [-14, 5, 8]);
  addPanel(12, 10, 0xfbbf24, 1.65, [14, -6, -9]);
  addPanel(16, 5, 0x34d399, 1.05, [0, -12, 6]);
  addPanel(10, 10, 0xf43f5e, 0.85, [-8, -8, -12]);

  const rt = pmrem.fromScene(envScene, 0.035);
  pmrem.dispose();
  return rt.texture;
}

function createSoftDotTexture(): THREE.CanvasTexture {
  const size = 64;
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const ctx = c.getContext("2d")!;
  const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, "rgba(255,255,255,0.92)");
  grad.addColorStop(0.32, "rgba(220,230,245,0.48)");
  grad.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  return new THREE.CanvasTexture(c);
}

/**
 * Photorealistic WebGL Three.js renderer for RCSB PDB: 1BNA (1.9 Å B-DNA dodecamer).
 * Uses authentic CPK element coloring (C=pearl graphite, N=blue, O=red, P=amber gold)
 * and standard DNA base-pair colors (A=green, T=red, C=blue, G=amber).
 */
export function RealDna3D({
  className = "",
  interactive = true,
  paused = false,
  speed = 1,
  tiltZ = -0.38,
  distance = 44,
  particles = true,
  mode = "hero",
}: RealDna3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = mode === "splash" ? 1.24 : mode === "backdrop" ? 1.08 : 1.16;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const envMap = createStudioEnvironment(renderer);
    scene.environment = envMap;

    const camera = new THREE.PerspectiveCamera(34, 1, 0.5, 220);
    camera.position.set(0, 0, distance);

    // Balanced scientific lighting (neutral key, sapphire & amber rim)
    scene.add(new THREE.HemisphereLight(0xf1f5f9, 0x0f141d, 0.78));

    const keyLight = new THREE.DirectionalLight(0xffffff, 2.55);
    keyLight.position.set(22, 26, 28);
    scene.add(keyLight);

    const rimBlue = new THREE.DirectionalLight(0x60a5fa, 1.55);
    rimBlue.position.set(-28, 12, -16);
    scene.add(rimBlue);

    const rimAmber = new THREE.DirectionalLight(0xfbbf24, 1.35);
    rimAmber.position.set(22, -16, -20);
    scene.add(rimAmber);

    const fillGreen = new THREE.PointLight(0x22c55e, 18, 90, 1.7);
    fillGreen.position.set(-10, -12, 18);
    scene.add(fillGreen);

    const rootGroup = new THREE.Group();
    rootGroup.rotation.z = tiltZ;
    rootGroup.rotation.x = 0.14;
    scene.add(rootGroup);

    const spinGroup = new THREE.Group();
    rootGroup.add(spinGroup);

    // 1. Real 486 Heavy Atoms — CPK backbone + A/T/C/G base colors
    const atomGeo = new THREE.SphereGeometry(
      1,
      mode === "mini" ? 12 : mode === "backdrop" ? 18 : 24,
      mode === "mini" ? 10 : mode === "backdrop" ? 14 : 18,
    );
    const atomMat = new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      roughness: 0.16,
      metalness: 0.1,
      clearcoat: 1.0,
      clearcoatRoughness: 0.08,
      reflectivity: 1.0,
      envMapIntensity: 1.45,
    });
    const atomMesh = new THREE.InstancedMesh(atomGeo, atomMat, DNA_1BNA_ATOMS.length);
    const dummy = new THREE.Object3D();
    const color = new THREE.Color();

    DNA_1BNA_ATOMS.forEach(([x, y, z, elem, _chain, res, isBB], i) => {
      const r = ELEM_RADII[elem] ?? 0.44;
      dummy.position.set(x, y, z);
      dummy.scale.setScalar(isBB && elem === 3 ? r * 1.18 : r);
      dummy.rotation.set(0, 0, 0);
      dummy.updateMatrix();
      atomMesh.setMatrixAt(i, dummy.matrix);

      if (isBB) {
        // Real CPK coloring on backbone (C=pearl graphite, O=red, P=amber gold)
        color.setHex(CPK_COLORS[elem] ?? 0x94a3b8);
      } else {
        // Real DNA base coloring (A=green, T=red, C=blue, G=amber) with subtle N lightening
        color.setHex(BASE_COLORS[res] ?? 0xffffff);
        if (elem === 1) color.lerp(new THREE.Color(0xdbeafe), 0.22);
        else if (elem === 2) color.lerp(new THREE.Color(0xfecaca), 0.18);
      }
      atomMesh.setColorAt(i, color);
    });
    atomMesh.instanceMatrix.needsUpdate = true;
    if (atomMesh.instanceColor) atomMesh.instanceColor.needsUpdate = true;
    spinGroup.add(atomMesh);

    // 2. Real 544 Covalent Bonds
    const bondGeo = new THREE.CylinderGeometry(0.145, 0.145, 1, mode === "mini" ? 6 : 12);
    const bondMat = new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      roughness: 0.24,
      metalness: 0.26,
      clearcoat: 0.85,
      envMapIntensity: 1.25,
    });
    const bondMesh = new THREE.InstancedMesh(bondGeo, bondMat, DNA_1BNA_BONDS.length);
    const upVec = new THREE.Vector3(0, 1, 0);
    const pA = new THREE.Vector3();
    const pB = new THREE.Vector3();
    const dir = new THREE.Vector3();
    const mid = new THREE.Vector3();
    const quat = new THREE.Quaternion();

    DNA_1BNA_BONDS.forEach(([ia, ib], i) => {
      const a = DNA_1BNA_ATOMS[ia];
      const b = DNA_1BNA_ATOMS[ib];
      pA.set(a[0], a[1], a[2]);
      pB.set(b[0], b[1], b[2]);
      dir.subVectors(pB, pA);
      const len = dir.length();
      mid.addVectors(pA, pB).multiplyScalar(0.5);
      quat.setFromUnitVectors(upVec, dir.clone().normalize());

      dummy.position.copy(mid);
      dummy.quaternion.copy(quat);
      dummy.scale.set(1, len, 1);
      dummy.updateMatrix();
      bondMesh.setMatrixAt(i, dummy.matrix);

      if (a[6] === 1 && b[6] === 1) {
        color.setHex(a[4] === 0 ? 0x60a5fa : 0xfbbf24).multiplyScalar(0.75);
      } else {
        color.setHex(BASE_COLORS[a[5]] ?? 0xcbd5e1).lerp(new THREE.Color(0xe2e8f0), 0.18);
      }
      bondMesh.setColorAt(i, color);
    });
    bondMesh.instanceMatrix.needsUpdate = true;
    if (bondMesh.instanceColor) bondMesh.instanceColor.needsUpdate = true;
    spinGroup.add(bondMesh);

    // 3. Smooth translucent frosted-glass sugar-phosphate ribbons (Sapphire A + Warm Amber-Gold B)
    const buildRibbon = (
      pts: ReadonlyArray<readonly [number, number, number]>,
      hex: number,
      emissiveHex: number,
    ) => {
      const vectors = pts.map(([x, y, z]) => new THREE.Vector3(x, y, z));
      const curve = new THREE.CatmullRomCurve3(vectors, false, "centripetal", 0.5);
      const tubeGeo = new THREE.TubeGeometry(
        curve,
        mode === "mini" ? 72 : 160,
        0.54,
        mode === "mini" ? 10 : 18,
        false,
      );
      const tubeMat = new THREE.MeshPhysicalMaterial({
        color: hex,
        emissive: emissiveHex,
        emissiveIntensity: 0.22,
        roughness: 0.12,
        metalness: 0.12,
        clearcoat: 1.0,
        clearcoatRoughness: 0.06,
        transparent: true,
        opacity: 0.5,
        envMapIntensity: 1.65,
        depthWrite: false,
      });
      const mesh = new THREE.Mesh(tubeGeo, tubeMat);
      spinGroup.add(mesh);
      return { tubeGeo, tubeMat };
    };

    const ribA = buildRibbon(DNA_1BNA_RIBBONS.A, 0x3b82f6, 0x1d4ed8);
    const ribB = buildRibbon(DNA_1BNA_RIBBONS.B, 0xf59e0b, 0xb45309);

    // 4. Cross-strand Watson-Crick hydrogen bonds
    const hbondPts: number[] = [];
    for (const [ia, ib] of DNA_1BNA_HBONDS) {
      const a = DNA_1BNA_ATOMS[ia];
      const b = DNA_1BNA_ATOMS[ib];
      hbondPts.push(a[0], a[1], a[2], b[0], b[1], b[2]);
    }
    const hbondGeo = new THREE.BufferGeometry();
    hbondGeo.setAttribute("position", new THREE.Float32BufferAttribute(hbondPts, 3));
    const hbondMat = new THREE.LineDashedMaterial({
      color: 0xf1f5f9,
      dashSize: 0.3,
      gapSize: 0.24,
      transparent: true,
      opacity: 0.58,
    });
    const hbondLines = new THREE.LineSegments(hbondGeo, hbondMat);
    hbondLines.computeLineDistances();
    spinGroup.add(hbondLines);

    // 5. Ambient particles colored in CPK/base tones
    let particleGeo: THREE.BufferGeometry | null = null;
    let particleMat: THREE.PointsMaterial | null = null;
    let dotTex: THREE.CanvasTexture | null = null;
    let pointCloud: THREE.Points | null = null;

    if (particles && mode !== "mini") {
      const count = mode === "splash" ? 140 : mode === "backdrop" ? 75 : 90;
      const posArr = new Float32Array(count * 3);
      const colArr = new Float32Array(count * 3);
      const palette = [
        new THREE.Color(0x3b82f6),
        new THREE.Color(0x22c55e),
        new THREE.Color(0xf59e0b),
        new THREE.Color(0xf43f5e),
      ];

      for (let i = 0; i < count; i++) {
        posArr[i * 3] = (Math.random() - 0.5) * 62;
        posArr[i * 3 + 1] = (Math.random() - 0.5) * 54;
        posArr[i * 3 + 2] = (Math.random() - 0.5) * 34 - 4;
        const c = palette[i % palette.length];
        colArr[i * 3] = c.r;
        colArr[i * 3 + 1] = c.g;
        colArr[i * 3 + 2] = c.b;
      }
      particleGeo = new THREE.BufferGeometry();
      particleGeo.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
      particleGeo.setAttribute("color", new THREE.BufferAttribute(colArr, 3));
      dotTex = createSoftDotTexture();
      particleMat = new THREE.PointsMaterial({
        size: 0.65,
        map: dotTex,
        vertexColors: true,
        transparent: true,
        opacity: mode === "backdrop" ? 0.38 : 0.5,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
      pointCloud = new THREE.Points(particleGeo, particleMat);
      scene.add(pointCloud);
    }

    const handleResize = () => {
      const w = container.clientWidth;
      const h = container.clientHeight;
      if (w === 0 || h === 0) return;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
    };
    handleResize();
    const ro = new ResizeObserver(handleResize);
    ro.observe(container);

    let dragging = false;
    let lastX = 0;
    let velX = 0;
    let targetTiltX = 0.14;
    let targetTiltZ = tiltZ;

    const onPointerDown = (e: PointerEvent) => {
      if (!interactive) return;
      dragging = true;
      lastX = e.clientX;
    };
    const onPointerMove = (e: PointerEvent) => {
      if (!interactive) return;
      const rect = container.getBoundingClientRect();
      if (dragging) {
        const dx = e.clientX - lastX;
        lastX = e.clientX;
        velX = dx * 0.008;
        spinGroup.rotation.y += velX;
      } else {
        const nx = (e.clientX - rect.left) / Math.max(1, rect.width) - 0.5;
        const ny = (e.clientY - rect.top) / Math.max(1, rect.height) - 0.5;
        targetTiltZ = tiltZ + nx * 0.12;
        targetTiltX = 0.14 + ny * 0.14;
      }
    };
    const onPointerUp = () => {
      dragging = false;
    };

    if (interactive) {
      container.addEventListener("pointerdown", onPointerDown);
      window.addEventListener("pointermove", onPointerMove);
      window.addEventListener("pointerup", onPointerUp);
    }

    let rafId = 0;
    let lastTime = performance.now();
    const clockStart = performance.now();

    const animate = (now: number) => {
      const dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      const elapsed = (now - clockStart) / 1000;

      if (!paused && !reduceMotion && !dragging) {
        spinGroup.rotation.y += dt * 0.42 * speed + velX;
        velX *= 0.92;
      }

      rootGroup.rotation.x += (targetTiltX - rootGroup.rotation.x) * 0.08;
      rootGroup.rotation.z += (targetTiltZ - rootGroup.rotation.z) * 0.08;
      rootGroup.position.y = reduceMotion || paused ? 0 : Math.sin(elapsed * 0.72) * 0.65;

      if (pointCloud && !paused && !reduceMotion) {
        pointCloud.rotation.y += dt * 0.028;
      }

      renderer.render(scene, camera);
      if (!paused && !reduceMotion) {
        rafId = window.requestAnimationFrame(animate);
      }
    };

    renderer.render(scene, camera);
    if (!paused && !reduceMotion) {
      rafId = window.requestAnimationFrame(animate);
    }

    return () => {
      window.cancelAnimationFrame(rafId);
      ro.disconnect();
      if (interactive) {
        container.removeEventListener("pointerdown", onPointerDown);
        window.removeEventListener("pointermove", onPointerMove);
        window.removeEventListener("pointerup", onPointerUp);
      }
      atomGeo.dispose();
      atomMat.dispose();
      bondGeo.dispose();
      bondMat.dispose();
      ribA.tubeGeo.dispose();
      ribA.tubeMat.dispose();
      ribB.tubeGeo.dispose();
      ribB.tubeMat.dispose();
      hbondGeo.dispose();
      hbondMat.dispose();
      particleGeo?.dispose();
      particleMat?.dispose();
      dotTex?.dispose();
      envMap.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [interactive, paused, speed, tiltZ, distance, particles, mode]);

  if (webglFailed) {
    return (
      <img
        src="/dna-studio.jpg"
        alt=""
        aria-hidden="true"
        className={`h-full w-full object-cover ${className}`}
      />
    );
  }

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className={`h-full w-full select-none ${interactive ? "cursor-grab active:cursor-grabbing" : ""} ${className}`}
    />
  );
}
