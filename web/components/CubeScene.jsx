"use client";

/* Liquid glass matrix cube — the VUI centerpiece.
 * Jarvis-style: slow, fluid motion. The cube breathes and glows with the
 * TTS envelope, with no jarring morphs, jitter, or fast spinning. */

import { useEffect, useRef } from "react";
import * as THREE from "three";

import { store } from "@/lib/store";
import { Levels, analyze } from "@/lib/levels";
import { AudioEngine } from "@/lib/audio";

export default function CubeScene() {
  const mountRef = useRef(null);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const width = container.clientWidth || window.innerWidth;
    const height = container.clientHeight || window.innerHeight;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, width / height, 0.1, 1000);
    camera.position.set(0, 0, 5.6);

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.appendChild(renderer.domElement);

    const ambient = new THREE.AmbientLight(0xffffff, 0.55);
    scene.add(ambient);

    const keyLight = new THREE.PointLight(0x818cf8, 1.4);
    keyLight.position.set(4, 5, 6);
    scene.add(keyLight);

    const fillLight = new THREE.PointLight(0x22d3ee, 0.7);
    fillLight.position.set(-5, -4, 4);
    scene.add(fillLight);

    const group = new THREE.Group();
    scene.add(group);

    const cubeGeo = new THREE.BoxGeometry(0.78, 0.78, 0.78);

    const blocks = [];
    const spacing = 1.12;
    let i = 0;
    for (let x = -1; x <= 1; x++) {
      for (let y = -1; y <= 1; y++) {
        for (let z = -1; z <= 1; z++) {
          const material = new THREE.MeshPhongMaterial({
            color: 0xffffff,
            specular: 0xffffff,
            shininess: 140,
            transparent: true,
            opacity: 0.26,
            side: THREE.DoubleSide,
            emissive: 0x6366f1,
            emissiveIntensity: 0.1,
          });
          const mesh = new THREE.Mesh(cubeGeo, material);
          const px = x * spacing;
          const py = y * spacing;
          const pz = z * spacing;
          mesh.position.set(px, py, pz);
          mesh.userData = {
            phase: (x + 1) * 1.7 + (y + 1) * 2.3 + (z + 1) * 2.9,
            baseX: px,
            baseY: py,
            baseZ: pz,
            index: i++,
          };
          blocks.push(mesh);
          group.add(mesh);
        }
      }
    }

    const glowCanvas = document.createElement("canvas");
    glowCanvas.width = glowCanvas.height = 256;
    const gctx = glowCanvas.getContext("2d");
    const grad = gctx.createRadialGradient(128, 128, 8, 128, 128, 128);
    grad.addColorStop(0, "rgba(199,200,255,1)");
    grad.addColorStop(0.4, "rgba(99,102,241,0.5)");
    grad.addColorStop(1, "rgba(99,102,241,0)");
    gctx.fillStyle = grad;
    gctx.fillRect(0, 0, 256, 256);

    const glow = new THREE.Mesh(
      new THREE.PlaneGeometry(5.4, 5.4),
      new THREE.MeshBasicMaterial({
        map: new THREE.CanvasTexture(glowCanvas),
        transparent: true,
        opacity: 0.3,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    glow.position.z = -1.6;
    scene.add(glow);

    const mouse = { x: 0, y: 0 };
    const onMouseMove = (e) => {
      mouse.x = (e.clientX / window.innerWidth - 0.5) * 2;
      mouse.y = (e.clientY / window.innerHeight - 0.5) * 2;
    };
    document.addEventListener("mousemove", onMouseMove);

    const onResize = () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    };
    window.addEventListener("resize", onResize);

    // smoothed display values so motion stays slow and fluid
    const smooth = { total: 0, treble: 0 };

    let rafId;
    const animate = (t) => {
      rafId = requestAnimationFrame(animate);
      const time = t * 0.001;

      const phase = store.get().phase;
      const speaking = phase === "speaking";
      const listening = phase === "listening";
      const processing = phase === "processing";

      if (speaking && AudioEngine.analyser) analyze(AudioEngine.analyser, Levels);
      else if (listening && AudioEngine.micAnalyser) analyze(AudioEngine.micAnalyser, Levels);
      else Levels.env += (0 - Levels.env) * 0.04;

      const L = Levels;
      const energy = speaking || listening ? L.env : 0;
      const targetTotal = Math.min(1, energy + (processing ? 0.25 : 0));
      smooth.total += (targetTotal - smooth.total) * 0.045;
      smooth.treble += ((speaking ? L.treble : 0) - smooth.treble) * 0.05;
      const total = smooth.total;

      // --- Scale: gentle breathing + slow envelope swell ---
      const breath = 1 + Math.sin(time * 0.5) * 0.012;
      const scale = breath * (1 + total * 0.32);
      group.scale.setScalar(scale);

      // --- Glow: brightness follows the smoothed envelope ---
      glow.material.opacity = 0.24 + total * 0.5;
      glow.scale.setScalar(1 + total * 0.55);

      // --- Hue: fixed indigo, drifting slightly cyan with treble ---
      let hue = 0.68 + smooth.treble * 0.06;
      if (processing) hue = 0.62;
      hue = Math.max(0.58, Math.min(0.74, hue));

      // --- Lights ---
      fillLight.intensity = 0.6 + smooth.treble * 1.6 + total * 1.1;
      keyLight.intensity = 1.2 + total * 1.6;

      // --- Slow flowing wave through the lattice (small, calm) ---
      const waveAmp = 0.045 + total * 0.12;
      for (let bi = 0; bi < blocks.length; bi++) {
        const b = blocks[bi];
        const u = b.userData;

        const wave =
          Math.sin(time * 0.9 + u.phase) *
          Math.sin(time * 0.55 - u.baseX * 1.2 - u.baseY * 0.9 - u.baseZ * 1.4);
        const amp = waveAmp * wave;
        b.position.x = u.baseX + amp;
        b.position.y = u.baseY + amp;
        b.position.z = u.baseZ + amp;

        b.material.opacity = 0.24 + total * 0.32;
        b.material.emissiveIntensity = 0.1 + total * 1.3;
        b.material.emissive.setHSL(hue, 0.85, 0.55);
        b.material.color.setHSL(hue, 0.7, 0.68);
      }

      // --- Rotation: slow, stately yaw, slight tilt follows envelope ---
      group.rotation.y += 0.0011 * (1 + total * 2.2);
      group.rotation.x = Math.sin(time * 0.22) * 0.05 + total * 0.07;

      // --- Camera: subtle mouse parallax ---
      camera.position.x += (mouse.x * 0.45 - camera.position.x) * 0.015;
      camera.position.y += (mouse.y * 0.3 - camera.position.y) * 0.015;
      camera.lookAt(0, 0, 0);

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      document.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("resize", onResize);
      blocks.forEach((b) => {
        b.geometry.dispose();
        b.material.dispose();
      });
      glow.geometry.dispose();
      glow.material.map?.dispose();
      glow.material.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, []);

  return <div id="scene" ref={mountRef} />;
}
