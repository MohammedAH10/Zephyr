"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { store } from "@/lib/store";
import { Levels, analyze } from "@/lib/levels";
import { AudioEngine } from "@/lib/audio";

const phasePalette = { idle: 0x7c8cff, listening: 0x37e5d3, processing: 0xb17cff, speaking: 0x6f8cff };

function makeGlowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  const context = canvas.getContext("2d");
  const gradient = context.createRadialGradient(128, 128, 0, 128, 128, 128);
  gradient.addColorStop(0, "rgba(225, 244, 255, 1)");
  gradient.addColorStop(0.13, "rgba(129, 170, 255, .92)");
  gradient.addColorStop(0.42, "rgba(87, 111, 255, .26)");
  gradient.addColorStop(1, "rgba(55, 70, 255, 0)");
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
    const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 100);
    camera.position.set(0, 0, 8.5);
    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "high-performance" });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.appendChild(renderer.domElement);

    const core = new THREE.Group();
    core.position.y = 0.42;
    scene.add(core);
    const glowTexture = makeGlowTexture();
    const glowMaterial = new THREE.SpriteMaterial({ map: glowTexture, color: 0x7693ff, transparent: true, opacity: 0.78, depthWrite: false, blending: THREE.AdditiveBlending });
    const glow = new THREE.Sprite(glowMaterial);
    glow.scale.set(6.6, 6.6, 1);
    core.add(glow);

    const shellMaterial = new THREE.MeshBasicMaterial({ color: 0x90a7ff, transparent: true, opacity: 0.09, wireframe: true, blending: THREE.AdditiveBlending, depthWrite: false });
    const shell = new THREE.Mesh(new THREE.IcosahedronGeometry(1.58, 3), shellMaterial);
    core.add(shell);
    const innerMaterial = new THREE.MeshBasicMaterial({ color: 0xc9d7ff, transparent: true, opacity: 0.68, blending: THREE.AdditiveBlending, depthWrite: false });
    const inner = new THREE.Mesh(new THREE.IcosahedronGeometry(0.34, 2), innerMaterial);
    core.add(inner);

    const rings = [];
    [{ radius: 1.98, tiltX: 1.17, tiltY: -0.24, speed: 0.18, opacity: 0.68 }, { radius: 2.38, tiltX: 0.68, tiltY: 0.58, speed: -0.12, opacity: 0.38 }, { radius: 2.75, tiltX: 1.45, tiltY: -0.78, speed: 0.08, opacity: 0.23 }].forEach((spec) => {
      const material = new THREE.MeshBasicMaterial({ color: 0xaebdff, transparent: true, opacity: spec.opacity, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false });
      const ring = new THREE.Mesh(new THREE.TorusGeometry(spec.radius, 0.012, 8, 120), material);
      ring.rotation.set(spec.tiltX, spec.tiltY, 0);
      ring.userData = spec;
      rings.push(ring);
      core.add(ring);
    });

    const particleCount = 420;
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
    const particlesMaterial = new THREE.PointsMaterial({ color: 0xaebcff, size: 0.027, transparent: true, opacity: 0.72, sizeAttenuation: true, blending: THREE.AdditiveBlending, depthWrite: false });
    const particles = new THREE.Points(particlesGeometry, particlesMaterial);
    core.add(particles);

    const fieldGeometry = new THREE.BufferGeometry();
    const fieldCount = 260;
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

    const pointer = { x: 0, y: 0 };
    const onPointerMove = (event) => { pointer.x = event.clientX / window.innerWidth - 0.5; pointer.y = event.clientY / window.innerHeight - 0.5; };
    const onResize = () => {
      const width = container.clientWidth || window.innerWidth;
      const height = container.clientHeight || window.innerHeight;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("resize", onResize);
    onResize();

    let rafId;
    let energy = 0;
    const animate = (now) => {
      rafId = requestAnimationFrame(animate);
      const time = now * 0.001;
      const phase = store.get().phase;
      const active = phase === "listening" || phase === "speaking";
      if (phase === "speaking" && AudioEngine.analyser) analyze(AudioEngine.analyser, Levels);
      else if (phase === "listening" && AudioEngine.micAnalyser) analyze(AudioEngine.micAnalyser, Levels);
      else Levels.env += (0 - Levels.env) * 0.05;
      const targetEnergy = active ? Levels.env : phase === "processing" ? 0.36 : 0.04;
      energy += (targetEnergy - energy) * 0.065;
      const colour = phasePalette[phase] || phasePalette.idle;
      shellMaterial.color.setHex(colour); innerMaterial.color.setHex(colour); particlesMaterial.color.setHex(colour); glowMaterial.color.setHex(colour);
      rings.forEach((ring, index) => { ring.material.color.setHex(colour); ring.rotation.z += ring.userData.speed * 0.006; ring.scale.setScalar(1 + energy * (0.08 + index * 0.025)); });
      const pulse = 1 + Math.sin(time * 1.7) * 0.026 + energy * 0.26;
      inner.scale.setScalar(pulse); shell.scale.setScalar(1 + energy * 0.11);
      shell.rotation.y += 0.0024; shell.rotation.x = Math.sin(time * 0.34) * 0.18;
      particles.rotation.y -= 0.0008 + energy * 0.002; particles.rotation.z = Math.sin(time * 0.18) * 0.16;
      glowMaterial.opacity = 0.6 + energy * 0.35; glow.scale.setScalar(1 + energy * 0.28);
      core.rotation.y += 0.0012;
      core.position.x += (pointer.x * 0.34 - core.position.x) * 0.025;
      core.position.y += (0.42 - pointer.y * 0.23 - core.position.y) * 0.025;
      field.rotation.y = time * 0.008;
      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("pointermove", onPointerMove); window.removeEventListener("resize", onResize);
      shell.geometry.dispose(); shellMaterial.dispose(); inner.geometry.dispose(); innerMaterial.dispose();
      rings.forEach((ring) => { ring.geometry.dispose(); ring.material.dispose(); });
      particlesGeometry.dispose(); particlesMaterial.dispose(); fieldGeometry.dispose(); fieldMaterial.dispose(); glowTexture.dispose(); glowMaterial.dispose(); renderer.dispose();
      if (renderer.domElement.parentNode === container) container.removeChild(renderer.domElement);
    };
  }, []);
  return <div id="scene" ref={mountRef} aria-hidden="true" />;
}
