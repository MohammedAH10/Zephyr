"use client";

/* Liquid glass matrix cube — the VUI centerpiece.
 * Glows and expands with the TTS envelope (word stress) and shifts
 * hue/frequency-response while the LLM speaks. */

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
    const camera = new THREE.PerspectiveCamera(75, width / height, 0.1, 1000);
    camera.position.set(0, 0, 5.2);

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.appendChild(renderer.domElement);

    const ambient = new THREE.AmbientLight(0xffffff, 0.5);
    scene.add(ambient);

    const lightMagenta = new THREE.PointLight(0xff00ff, 1);
    lightMagenta.position.set(5, 5, 5);
    scene.add(lightMagenta);

    const lightCyan = new THREE.PointLight(0x00ffff, 1);
    lightCyan.position.set(-5, -5, 5);
    scene.add(lightCyan);

    const group = new THREE.Group();
    scene.add(group);

    const cubeGeo = new THREE.BoxGeometry(0.8, 0.8, 0.8);
    const pyramidGeo = new THREE.ConeGeometry(0.5, 0.8, 4);
    const prismGeo = new THREE.CylinderGeometry(0.4, 0.4, 0.8, 3);
    const geos = [cubeGeo, pyramidGeo, prismGeo];

    const blocks = [];
    const spacing = 1.1;
    let i = 0;
    for (let x = -1; x <= 1; x++) {
      for (let y = -1; y <= 1; y++) {
        for (let z = -1; z <= 1; z++) {
          const material = new THREE.MeshPhongMaterial({
            color: 0xffffff,
            specular: 0xffffff,
            shininess: 110,
            transparent: true,
            opacity: 0.38,
            side: THREE.DoubleSide,
            emissive: 0x6366f1,
            emissiveIntensity: 0.15,
          });
          const mesh = new THREE.Mesh(cubeGeo, material);
          mesh.position.set(x * spacing, y * spacing, z * spacing);
          mesh.userData = {
            phase: Math.random() * Math.PI * 2,
            morphTime: Math.random() * Math.PI * 2,
            morphSpeed: 0.22 + Math.random() * 0.4,
            morphIndex: 0,
            rotSpeed: new THREE.Vector3(
              (Math.random() - 0.5) * 0.05,
              (Math.random() - 0.5) * 0.05,
              (Math.random() - 0.5) * 0.05
            ),
            baseX: x * spacing,
            baseY: y * spacing,
            baseZ: z * spacing,
            index: i++,
          };
          blocks.push(mesh);
          group.add(mesh);
        }
      }
    }

    const glowCanvas = document.createElement("canvas");
    glowCanvas.width = glowCanvas.height = 128;
    const gctx = glowCanvas.getContext("2d");
    const grad = gctx.createRadialGradient(64, 64, 4, 64, 64, 64);
    grad.addColorStop(0, "rgba(192,193,255,1)");
    grad.addColorStop(0.35, "rgba(99,102,241,0.55)");
    grad.addColorStop(1, "rgba(99,102,241,0)");
    gctx.fillStyle = grad;
    gctx.fillRect(0, 0, 128, 128);

    const glow = new THREE.Mesh(
      new THREE.PlaneGeometry(4.6, 4.6),
      new THREE.MeshBasicMaterial({
        map: new THREE.CanvasTexture(glowCanvas),
        transparent: true,
        opacity: 0.35,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    glow.position.z = -1.4;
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

    let rafId;
    const animate = (t) => {
      rafId = requestAnimationFrame(animate);
      const time = t * 0.001;

      const phase = store.get().phase;
      const speaking = phase === "speaking";
      const listening = phase === "listening";
      const processing = phase === "processing";

      // analyze whatever audio is driving the VUI this frame
      if (speaking && AudioEngine.analyser) analyze(AudioEngine.analyser, Levels);
      else if (listening && AudioEngine.micAnalyser) analyze(AudioEngine.micAnalyser, Levels);
      else Levels.env += (0 - Levels.env) * 0.04;

      const L = Levels;
      const energy = speaking || listening ? L.env : 0;
      const boost = processing ? 0.3 : 0;
      const total = Math.min(1, energy + boost);

      // --- Scale: expand with the speaking envelope (word stress) ---
      const breath = 1 + Math.sin(time * 0.8) * 0.018;
      const scale = breath * (1 + total * 0.55 + (speaking ? L.treble * 0.12 : 0));
      group.scale.setScalar(scale);

      // --- Glow sprite: brightness follows amplitude ---
      glow.material.opacity = 0.28 + total * 0.55 + (speaking ? L.treble * 0.3 : 0);
      glow.scale.setScalar(1 + total * 0.8);

      // --- Hue: purple at low frequencies, cyan at high ---
      let hue = 0.76 + (L.treble - L.bass) * 0.16 + (speaking ? -0.04 : 0);
      if (processing) hue = 0.62;
      hue = Math.max(0.56, Math.min(0.86, hue));

      // --- Lights ---
      lightCyan.intensity = 0.8 + L.treble * 3.2 + total * 1.6;
      lightMagenta.intensity = 0.8 + L.bass * 3.2 + total * 1.6;

      const waveAmp = 0.1 + total * 0.55 + L.bass * 0.5;
      const waveSpeed = 5 + total * 10;
      const rotBoost = 1 + total * 6 + (processing ? 2.5 : 0);
      const jitter = L.treble * 0.05 + (processing ? 0.012 : 0);

      for (let bi = 0; bi < blocks.length; bi++) {
        const b = blocks[bi];
        const u = b.userData;

        b.rotation.x += u.rotSpeed.x * rotBoost + (Math.random() - 0.5) * jitter;
        b.rotation.y += u.rotSpeed.y * rotBoost + (Math.random() - 0.5) * jitter;
        b.rotation.z += u.rotSpeed.z * rotBoost;

        const wave =
          waveAmp *
          Math.sin(time * waveSpeed + u.index * 0.7) *
          Math.sin(time * 3.1 - u.baseX * 2.4 - u.baseY * 1.7 - u.baseZ * 3.1);
        b.position.x = u.baseX + wave * 0.6;
        b.position.y = u.baseY + wave + Math.sin(time * 1.3 + u.phase) * 0.04;
        b.position.z = u.baseZ + wave * 0.6;

        b.material.opacity = 0.3 + Math.sin(time * 1.6 + u.phase) * 0.12 + total * 0.3;
        b.material.emissiveIntensity = 0.12 + total * 1.9 + (speaking ? L.treble * 0.8 : 0);
        b.material.emissive.setHSL(hue, 0.85, 0.55);
        b.material.color.setHSL(hue, 0.75, 0.66);

        const cycle = Math.floor((time + u.morphTime) * u.morphSpeed) % 3;
        if (cycle !== u.morphIndex) {
          u.morphIndex = cycle;
          b.geometry = geos[cycle];
        }
      }

      group.rotation.y += 0.003 * (processing ? 4 : 1) + total * 0.004;
      group.rotation.x += 0.0015 + total * 0.002;

      camera.position.x += (mouse.x * 0.55 - camera.position.x) * 0.02;
      camera.position.y += (mouse.y * 0.35 - camera.position.y) * 0.02;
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
