"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { store } from "@/lib/store";
import { Levels, analyze } from "@/lib/levels";
import { AudioEngine } from "@/lib/audio";

/* The palette lives in globals.css as --phase (set by body.state-*) so the orb,
   the halo, the glow and the status copy can never drift apart. These are only
   used if the stylesheet is unavailable. */
const FALLBACK = { idle: "#A5A9FF", listening: "#16CDBB", processing: "#FFB454", speaking: "#D879F5" };
const GLOW_FALLBACK = { idle: "#777EFF", listening: "#00FFE0", processing: "#FF9D36", speaking: "#B34DFF" };
const PHASE_VARS = { idle: "--orb-idle", listening: "--orb-listening", processing: "--orb-processing", speaking: "--orb-speaking" };
const GLOW_VARS = { idle: "--orb-glow-idle", listening: "--orb-glow-listening", processing: "--orb-glow-processing", speaking: "--orb-glow-speaking" };
const CSS_COLOUR = /^(#([0-9a-f]{3}|[0-9a-f]{6})|rgba?\(|hsla?\()/i;
const WHITE = new THREE.Color(0xffffff);
const HEADROOM = 1.28;
const MIN_DISTANCE = 8.2;
const MAX_DISTANCE = 34;

/* Global Animation speed multiplier, 1 is the original pace */
const SPEED = 3


const colourCache = new Map();

/* Read every frame instead of only on phase change: the body class is applied by
   an effect, so a phase change can be observed one frame before --phase updates.
   Keying the cache on the resolved value keeps that race harmless. */
function phaseColour(phase) {
  let css = "";
  try {
    css = getComputedStyle(document.documentElement).getPropertyValue(PHASE_VARS[phase] || PHASE_VARS.idle).trim();
  } catch (_) {
    css = "";
  }
  if (!CSS_COLOUR.test(css)) css = FALLBACK[phase] || FALLBACK.idle;
  let colour = colourCache.get(css);
  if (!colour) {
    colour = new THREE.Color().setStyle(css);
    colourCache.set(css, colour);
  }
  return colour;
}

function phaseGlowColour(phase) {
  let css = "";
  try { css = getComputedStyle(document.documentElement).getPropertyValue(GLOW_VARS[phase] || GLOW_VARS.idle).trim(); } catch (_) {}
  if (!CSS_COLOUR.test(css)) css = GLOW_FALLBACK[phase] || GLOW_FALLBACK.idle;
  return new THREE.Color().setStyle(css);
}

function makeGlowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  const context = canvas.getContext("2d");
  const gradient = context.createRadialGradient(128, 128, 0, 128, 128, 128);
  gradient.addColorStop(0, "rgba(255, 255, 255, 1)");
  gradient.addColorStop(0.13, "rgba(255, 255, 255, .92)");
  gradient.addColorStop(0.42, "rgba(255, 255, 255, .26)");
  gradient.addColorStop(1, "rgba(255, 255, 255, 0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(canvas);
}

export default function CubeScene() {
  const mountRef = useRef(null);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 120);
    camera.position.set(0, 0, 8.5);
    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "high-performance" });
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.appendChild(renderer.domElement);

    const core = new THREE.Group();
    core.position.y = 0;
    scene.add(core);
    const glowTexture = makeGlowTexture();
    const glowMaterial = new THREE.SpriteMaterial({ map: glowTexture, color: 0x8294ff, transparent: true, opacity: 0.78, depthWrite: false, blending: THREE.AdditiveBlending });
    const glow = new THREE.Sprite(glowMaterial);
    glow.scale.set(6.6, 6.6, 1);
    core.add(glow);

    const shellMaterial = new THREE.MeshBasicMaterial({ color: 0x8294ff, transparent: true, opacity: 0.09, wireframe: true, blending: THREE.AdditiveBlending, depthWrite: false });
    const shell = new THREE.Mesh(new THREE.IcosahedronGeometry(1.58, 3), shellMaterial);
    core.add(shell);
    const innerMaterial = new THREE.MeshBasicMaterial({ color: 0x8294ff, transparent: true, opacity: 0.68, blending: THREE.AdditiveBlending, depthWrite: false });
    const inner = new THREE.Mesh(new THREE.IcosahedronGeometry(0.34, 2), innerMaterial);
    core.add(inner);

    const rings = [];
    [{ radius: 1.98, tiltX: 1.17, tiltY: -0.24, speed: 0.18, opacity: 0.68 }, { radius: 2.38, tiltX: 0.68, tiltY: 0.58, speed: -0.12, opacity: 0.38 }, { radius: 2.75, tiltX: 1.45, tiltY: -0.78, speed: 0.08, opacity: 0.23 }].forEach((spec) => {
      const material = new THREE.MeshBasicMaterial({ color: 0x8294ff, transparent: true, opacity: spec.opacity, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false });
      const ring = new THREE.Mesh(new THREE.TorusGeometry(spec.radius, 0.012, 8, 120), material);
      ring.rotation.set(spec.tiltX, spec.tiltY, 0);
      ring.userData = spec;
      rings.push(ring);
      core.add(ring);
    });

    const compact = (container.clientWidth || window.innerWidth) < 760;
    const particleCount = compact ? 260 : 420;
    const positions = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i += 1) {
      const radius = 1.84 + Math.random() * 1.28;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      positions[i * 3] = radius * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = radius * Math.cos(phi);
      positions[i * 3 + 2] = radius * Math.sin(phi) * Math.sin(theta);
    }
    const particlesGeometry = new THREE.BufferGeometry();
    particlesGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const particlesMaterial = new THREE.PointsMaterial({ color: 0x8294ff, size: 0.027, transparent: true, opacity: 0.72, sizeAttenuation: true, blending: THREE.AdditiveBlending, depthWrite: false });
    const particles = new THREE.Points(particlesGeometry, particlesMaterial);
    core.add(particles);

    const fieldGeometry = new THREE.BufferGeometry();
    const fieldCount = compact ? 140 : 260;
    const fieldPositions = new Float32Array(fieldCount * 3);
    for (let i = 0; i < fieldCount; i += 1) {
      fieldPositions[i * 3] = (Math.random() - 0.5) * 18;
      fieldPositions[i * 3 + 1] = (Math.random() - 0.5) * 12;
      fieldPositions[i * 3 + 2] = -3 - Math.random() * 7;
    }
    fieldGeometry.setAttribute("position", new THREE.BufferAttribute(fieldPositions, 3));
    const fieldMaterial = new THREE.PointsMaterial({ color: 0x7d91d5, size: 0.018, transparent: true, opacity: 0.42, depthWrite: false });
    const field = new THREE.Points(fieldGeometry, fieldMaterial);
    scene.add(field);

    const onResize = () => {
      const width = container.clientWidth || window.innerWidth;
      const height = container.clientHeight || window.innerHeight;
      if (!width || !height) return;
      camera.aspect = width / height;

      const root = getComputedStyle(document.documentElement);
      const fit = (parseFloat(root.getPropertyValue("--orb-fit")) || 6.2) * HEADROOM;
      const top = parseFloat(root.getPropertyValue("--orb-top"));
      const centreY = Number.isFinite(top) ? top / 100 : 0.5;

      const vFov = (camera.fov * Math.PI) / 180;
      const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect);
      const distance = Math.min(Math.max(Math.max(fit / 2 / Math.tan(vFov / 2), fit / 2 / Math.tan(hFov / 2)), MIN_DISTANCE), MAX_DISTANCE);
      camera.position.z = distance;

      // The halo and glow sit on --orb-top, so the core is lifted the same way
      // or the two drift apart once the layout stacks.
      core.position.y = (0.5 - centreY) * 2 * distance * Math.tan(vFov / 2);

      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, width < 760 ? 1.5 : 1.75));
      renderer.setSize(width, height, false);
      camera.updateProjectionMatrix();
    };
    window.addEventListener("resize", onResize);
    window.addEventListener("orientationchange", onResize);
    onResize();

    const current = phaseColour(store.get().phase).clone();
    const shellColour = new THREE.Color();
    const innerColour = new THREE.Color();
    const ringColour = new THREE.Color();

    let rafId;
    let energy = 0;
    const animate = (now) => {
      rafId = requestAnimationFrame(animate);
      const time = now * 0.001 * SPEED;
      const phase = store.get().phase;
      const active = phase === "listening" || phase === "speaking";
      if (phase === "speaking" && AudioEngine.analyser) analyze(AudioEngine.analyser, Levels);
      else if (phase === "listening" && AudioEngine.micAnalyser) analyze(AudioEngine.micAnalyser, Levels);
      else Levels.env += (0 - Levels.env) * 0.05;
      const targetEnergy = active ? Levels.env : phase === "processing" ? 0.36 : 0.04;
      energy += (targetEnergy - energy) * 0.065;

      current.lerp(phaseColour(phase), 0.07);
      shellColour.copy(current);
      innerColour.copy(current).lerp(WHITE, 0.58);
      ringColour.copy(current).lerp(WHITE, 0.4);
      shellMaterial.color.copy(shellColour);
      innerMaterial.color.copy(innerColour);
      glowMaterial.color.copy(phaseGlowColour(phase));

      rings.forEach((ring, index) => { ring.material.color.copy(ringColour); ring.rotation.z += ring.userData.speed * 0.01 * SPEED; ring.scale.setScalar(1 + energy * (0.08 + index * 0.025)); });
      const pulse = 1 + Math.sin(time * 2.5) * 0.026 + energy * 0.26;
      inner.scale.setScalar(pulse); shell.scale.setScalar(1 + energy * 0.11);
      shell.rotation.y += 0.004 * SPEED; shell.rotation.x = Math.sin(time * 0.55) * 0.18;
      particles.rotation.y -= (0.0008 + energy * 0.002) * SPEED; particles.rotation.z = Math.sin(time * 0.18) * 0.16;
      glowMaterial.opacity = 0.6 + energy * 0.35; glow.scale.setScalar(1 + energy * 0.28);
      core.rotation.y += 0.002 * SPEED;
      field.rotation.y = time * 0.008;
      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("orientationchange", onResize);
      shell.geometry.dispose(); shellMaterial.dispose(); inner.geometry.dispose(); innerMaterial.dispose();
      rings.forEach((ring) => { ring.geometry.dispose(); ring.material.dispose(); });
      particlesGeometry.dispose(); particlesMaterial.dispose(); fieldGeometry.dispose(); fieldMaterial.dispose(); glowTexture.dispose(); glowMaterial.dispose(); renderer.dispose();
      if (renderer.domElement.parentNode === container) container.removeChild(renderer.domElement);
    };
  }, []);
  return <div id="scene" ref={mountRef} aria-hidden="true" />;
}
