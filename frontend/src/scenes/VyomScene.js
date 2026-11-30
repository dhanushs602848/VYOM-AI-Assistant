/**
 * VYOM Scene – Three.js 3D interactive assistant orb
 * States: idle | listening | processing | speaking | error
 */
import * as THREE from 'three';

export class VyomScene {
  constructor(canvas) {
    this._canvas = canvas;
    this._state = 'idle';
    this._animFrame = null;
    this._clock = new THREE.Clock();
    this._mouse = new THREE.Vector2();
    this._targetCamPos = new THREE.Vector3(0, 0, 5);
    this._amplitude = 0;  // audio amplitude 0-1
    this._stateBlend = { idle: 1, listening: 0, processing: 0, speaking: 0, error: 0 };
    this._particles = [];
    this._rings = [];
    this._waves = [];
    this._quality = 'medium';
    this._reducedMotion = false;
    this._paused = false;
    this._maxParticles = 150;
    this._activeParticleLimit = 100;

    this._setup();
    this._buildScene();
    this._bindEvents();
    this._animate();
  }

  // ── Setup ────────────────────────────────────────
  _setup() {
    const W = this._canvas.clientWidth  || 400;
    const H = this._canvas.clientHeight || 400;

    this._renderer = new THREE.WebGLRenderer({
      canvas: this._canvas,
      antialias: true,
      alpha: true,
    });
    this._renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this._renderer.setSize(W, H);
    this._renderer.setClearColor(0x000000, 0);

    this._scene = new THREE.Scene();

    this._camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    this._camera.position.set(0, 0, 5);
  }

  // ── Build Scene ──────────────────────────────────
  _buildScene() {
    this._buildCoreSphere();
    this._buildInnerGlow();
    this._buildRings();
    this._buildParticles();
    this._buildEnergyWaves();
    this._buildHolographicGrid();
    this._buildLights();
  }

  _buildCoreSphere() {
    // Core orb geometry
    const geo = new THREE.SphereGeometry(1.0, 64, 64);

    // Custom shader material for the orb
    const mat = new THREE.ShaderMaterial({
      uniforms: {
        uTime:       { value: 0 },
        uState:      { value: 0 },   // 0=idle,1=listen,2=process,3=speak,4=error
        uAmplitude:  { value: 0 },
        uColorA:     { value: new THREE.Color('#00D9FF') },
        uColorB:     { value: new THREE.Color('#8B5CF6') },
        uColorError: { value: new THREE.Color('#EF4444') },
      },
      vertexShader: `
        uniform float uTime;
        uniform float uState;
        uniform float uAmplitude;
        varying vec3 vNormal;
        varying vec3 vPos;
        varying float vNoise;

        // Simple noise function
        float hash(vec3 p) {
          p = fract(p * 0.3183099 + 0.1);
          p *= 17.0;
          return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
        }
        float noise(vec3 x) {
          vec3 i = floor(x);
          vec3 f = fract(x);
          f = f*f*(3.0-2.0*f);
          return mix(mix(mix(hash(i+vec3(0,0,0)),hash(i+vec3(1,0,0)),f.x),
                        mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),
                    mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),
                        mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z);
        }

        void main() {
          vNormal = normal;
          vPos = position;

          float n = noise(normal * 2.0 + uTime * 0.3);
          vNoise = n;

          // Idle / Paused / Activating / Listening / Processing / Speaking
          float listenPulse = uState == 1.0 ? sin(uTime * 4.2 + length(position) * 6.0) * 0.08 : 0.0;
          float actPulse    = uState == 5.0 ? sin(uTime * 7.0 + length(position) * 4.0) * 0.10 : 0.0;
          float speakDisp   = uState == 3.0 ? uAmplitude * n * 0.25 : 0.0;
          float procDisp    = uState == 2.0 ? n * 0.12 : 0.0;
          float pausedDisp  = uState == 6.0 ? sin(uTime * 0.35) * 0.015 : 0.0;
          float idleDisp    = uState == 0.0 ? n * 0.05 + sin(uTime * 0.8) * 0.03 : 0.0;

          float disp = listenPulse + actPulse + speakDisp + procDisp + pausedDisp + idleDisp;
          vec3 newPos = position + normal * disp;
          vPos = newPos;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(newPos, 1.0);
        }
      `,
      fragmentShader: `
        uniform float uTime;
        uniform float uState;
        uniform float uAmplitude;
        uniform vec3 uColorA;
        uniform vec3 uColorB;
        uniform vec3 uColorError;
        varying vec3 vNormal;
        varying vec3 vPos;
        varying float vNoise;

        void main() {
          vec3 viewDir = normalize(cameraPosition - vPos);
          float fresnel = pow(1.0 - dot(vNormal, viewDir), 2.5);

          // Color selection by state (0=idle,1=listen,2=process,3=speak,4=error,5=activating,6=paused)
          vec3 col;
          if (uState == 4.0) {
            col = uColorError;
          } else if (uState == 6.0) {
            col = mix(vec3(0.24, 0.27, 0.38), uColorB, 0.25);
          } else if (uState == 5.0) {
            col = mix(vec3(0.55, 0.45, 0.98), uColorA, 0.65 + sin(uTime*6.0)*0.2);
          } else if (uState == 1.0) {
            col = mix(uColorA, vec3(0.5, 1.0, 1.0), vNoise * 0.5 + sin(uTime*3.0)*0.25);
          } else if (uState == 2.0) {
            col = mix(uColorB, uColorA, vNoise + sin(uTime*5.0)*0.3);
          } else if (uState == 3.0) {
            float spkMix = vNoise * uAmplitude * 2.0 + sin(uTime*6.0)*0.2;
            col = mix(uColorA, uColorB, clamp(spkMix, 0.0, 1.0));
          } else {
            col = mix(uColorB, uColorA, vNoise * 0.55 + sin(uTime*0.5)*0.18);
          }

          // Rim light / fresnel glow
          vec3 rimColor = mix(uColorA, uColorB, sin(uTime * 0.7 + vNoise * 3.0) * 0.5 + 0.5);
          col = mix(col, rimColor, fresnel * 0.7);

          // Core brightness
          float core = 1.0 - length(vPos) * 0.4;
          col += core * col * 0.3;

          // Brightness modulation
          float brightness = 0.78;
          if (uState == 1.0) brightness = 1.0 + sin(uTime*4.0)*0.15;
          if (uState == 2.0) brightness = 0.9 + abs(sin(uTime*8.0))*0.4;
          if (uState == 3.0) brightness = 0.85 + uAmplitude * 0.5;
          if (uState == 4.0) brightness = 0.6 + abs(sin(uTime*2.0))*0.3;
          if (uState == 5.0) brightness = 1.1 + abs(sin(uTime*6.0))*0.25;
          if (uState == 6.0) brightness = 0.45;

          gl_FragColor = vec4(col * brightness, 0.9 + fresnel * 0.1);
        }
      `,
      transparent: true,
      side: THREE.FrontSide,
    });

    this._coreMesh = new THREE.Mesh(geo, mat);
    this._scene.add(this._coreMesh);
    this._orbMat = mat;
  }

  _buildInnerGlow() {
    // Inner glow sphere (additive blending)
    const geo = new THREE.SphereGeometry(0.92, 32, 32);
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color('#00D9FF'),
      transparent: true,
      opacity: 0.08,
      side: THREE.BackSide,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this._innerGlow = new THREE.Mesh(geo, mat);
    this._scene.add(this._innerGlow);

    // Outer halo
    const hGeo = new THREE.SphereGeometry(1.3, 32, 32);
    const hMat = new THREE.MeshBasicMaterial({
      color: new THREE.Color('#00D9FF'),
      transparent: true,
      opacity: 0.03,
      side: THREE.BackSide,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this._halo = new THREE.Mesh(hGeo, hMat);
    this._scene.add(this._halo);
  }

  _buildRings() {
    const ringDefs = [
      { radius: 1.5, tube: 0.012, tilt: 15,  speed: 0.6,  color: '#00D9FF', opacity: 0.7 },
      { radius: 1.9, tube: 0.008, tilt: -40, speed: -0.4, color: '#8B5CF6', opacity: 0.5 },
      { radius: 2.4, tube: 0.006, tilt: 60,  speed: 0.25, color: '#00D9FF', opacity: 0.3 },
      { radius: 2.8, tube: 0.004, tilt: -20, speed: -0.15,color: '#A78BFA', opacity: 0.2 },
    ];

    ringDefs.forEach(def => {
      const geo = new THREE.TorusGeometry(def.radius, def.tube, 16, 120);
      const mat = new THREE.MeshBasicMaterial({
        color: new THREE.Color(def.color),
        transparent: true,
        opacity: def.opacity,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const ring = new THREE.Mesh(geo, mat);
      ring.rotation.x = THREE.MathUtils.degToRad(def.tilt);
      ring.userData = { speed: def.speed, baseTilt: def.tilt, mat };
      this._rings.push(ring);
      this._scene.add(ring);
    });
  }

  _buildParticles() {
    const count = 150;
    const positions = new Float32Array(count * 3);
    const colors    = new Float32Array(count * 3);
    const sizes     = new Float32Array(count);

    for (let i = 0; i < count; i++) {
      const theta = Math.random() * Math.PI * 2;
      const phi   = Math.acos(2 * Math.random() - 1);
      const r     = 1.8 + Math.random() * 1.5;
      positions[i*3]   = r * Math.sin(phi) * Math.cos(theta);
      positions[i*3+1] = r * Math.sin(phi) * Math.sin(theta);
      positions[i*3+2] = r * Math.cos(phi);

      const cyan   = new THREE.Color('#00D9FF');
      const violet = new THREE.Color('#8B5CF6');
      const c = Math.random() < 0.6 ? cyan : violet;
      colors[i*3]   = c.r;
      colors[i*3+1] = c.g;
      colors[i*3+2] = c.b;

      sizes[i] = Math.random() * 3 + 1;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('color',    new THREE.BufferAttribute(colors,    3));
    geo.setAttribute('size',     new THREE.BufferAttribute(sizes,     1));

    const mat = new THREE.PointsMaterial({
      size: 0.04,
      vertexColors: true,
      transparent: true,
      opacity: 0.7,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });

    this._particleSystem = new THREE.Points(geo, mat);
    this._particleGeo = geo;
    this._particlePositions = positions;
    this._particleCount = count;
    this._scene.add(this._particleSystem);
  }

  _buildEnergyWaves() {
    // Create 3 pulsing ring waves for listening/speaking states
    for (let i = 0; i < 3; i++) {
      const geo = new THREE.RingGeometry(1.0, 1.05, 64);
      const mat = new THREE.MeshBasicMaterial({
        color: new THREE.Color('#00D9FF'),
        transparent: true,
        opacity: 0,
        side: THREE.DoubleSide,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const wave = new THREE.Mesh(geo, mat);
      wave.userData = { phase: i * (Math.PI * 2 / 3), mat };
      this._waves.push(wave);
      this._scene.add(wave);
    }
  }

  _buildHolographicGrid() {
    // Faint holographic hexagonal overlay effect using line segments
    const geo = new THREE.EdgesGeometry(new THREE.IcosahedronGeometry(1.02, 1));
    const mat = new THREE.LineBasicMaterial({
      color: new THREE.Color('#00D9FF'),
      transparent: true,
      opacity: 0.08,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this._holoGrid = new THREE.LineSegments(geo, mat);
    this._scene.add(this._holoGrid);
  }

  _buildLights() {
    // Ambient
    const ambient = new THREE.AmbientLight(0xffffff, 0.1);
    this._scene.add(ambient);

    // Cyan point light
    this._lightCyan = new THREE.PointLight(0x00D9FF, 2, 10);
    this._lightCyan.position.set(3, 2, 3);
    this._scene.add(this._lightCyan);

    // Violet point light
    this._lightViolet = new THREE.PointLight(0x8B5CF6, 1.5, 10);
    this._lightViolet.position.set(-3, -1, 2);
    this._scene.add(this._lightViolet);

    // Error red light (initially off)
    this._lightError = new THREE.PointLight(0xEF4444, 0, 8);
    this._lightError.position.set(0, 2, 2);
    this._scene.add(this._lightError);
  }

  // ── State Machine ────────────────────────────────
  setState(state) {
    if (this._state === state) return;
    this._state = state;

    // Map state to shader enum (supports all 7 states)
    const stateMap = { idle: 0, listening: 1, processing: 2, speaking: 3, error: 4, activating: 5, paused: 6 };
    if (this._orbMat) {
      this._orbMat.uniforms.uState.value = stateMap[state] ?? 0;
    }

    console.log(`[VyomScene] State → ${state}`);
  }

  setAmplitude(val) {
    this._amplitude = Math.max(0, Math.min(1, val));
    if (this._orbMat) {
      this._orbMat.uniforms.uAmplitude.value = this._amplitude;
    }
  }

  // ── Animation Loop ───────────────────────────────
  setQuality(level) {
    const q = ['low', 'medium', 'high'].includes(level) ? level : 'medium';
    this._quality = q;
    const pr = q === 'low' ? 1 : q === 'medium' ? Math.min(window.devicePixelRatio, 1.5) : Math.min(window.devicePixelRatio, 2);
    this._renderer.setPixelRatio(pr);
    this._activeParticleLimit = q === 'low' ? 45 : q === 'medium' ? 100 : 150;
    if (this._particleGeo) {
      this._particleGeo.setDrawRange(0, this._activeParticleLimit);
    }
    this._handleResize();
  }

  setReducedMotion(enabled) {
    this._reducedMotion = Boolean(enabled);
  }

  setPaused(paused) {
    const next = Boolean(paused);
    if (this._paused === next) return;
    this._paused = next;
    if (next) {
      if (this._animFrame) {
        cancelAnimationFrame(this._animFrame);
        this._animFrame = null;
      }
    } else if (!this._animFrame) {
      this._clock.getDelta();
      this._animate();
    }
  }

  _animate() {
    if (this._paused || document.hidden) {
      this._animFrame = null;
      return;
    }
    this._animFrame = requestAnimationFrame(() => this._animate());
    const t = this._clock.getElapsedTime();
    this._update(this._reducedMotion ? t * 0.25 : t);
    this._renderer.render(this._scene, this._camera);
  }

  _update(t) {
    if (!this._orbMat) return;
    this._orbMat.uniforms.uTime.value = t;

    // ── Core orb ──────────────────────────
    const isActivating = this._state === 'activating';
    const isListening  = this._state === 'listening';
    const isProcessing = this._state === 'processing';
    const isSpeaking   = this._state === 'speaking';
    const isPaused     = this._state === 'paused';
    const isError      = this._state === 'error';

    // Float motion (idle/speaking)
    let targetY = isPaused ? 0 : Math.sin(t * 0.5) * 0.08;
    if (isSpeaking) targetY += Math.sin(t * 8) * this._amplitude * 0.05;
    this._coreMesh.position.y += (targetY - this._coreMesh.position.y) * 0.05;

    // Scale
    let targetScale = 1.0;
    if (isActivating) targetScale = 1.08 + Math.sin(t * 6) * 0.04;
    if (isListening)  targetScale = 1.05 + Math.sin(t * 3) * 0.03;
    if (isProcessing) targetScale = 1.02;
    if (isSpeaking)   targetScale = 1.0 + this._amplitude * 0.08;
    if (isPaused)     targetScale = 0.92;
    if (isError)      targetScale = 0.95 + Math.sin(t * 5) * 0.02;
    this._coreMesh.scale.setScalar(
      this._coreMesh.scale.x + (targetScale - this._coreMesh.scale.x) * 0.1
    );

    // ── Inner glow ──────────────────────────
    let glowOpacity = 0.09;
    if (isActivating) glowOpacity = 0.18 + Math.sin(t * 6) * 0.05;
    if (isListening)  glowOpacity = 0.15 + Math.sin(t * 4) * 0.05;
    if (isProcessing) glowOpacity = 0.12 + Math.abs(Math.sin(t * 8)) * 0.08;
    if (isSpeaking)   glowOpacity = 0.1 + this._amplitude * 0.15;
    if (isPaused)     glowOpacity = 0.03;
    if (isError)      glowOpacity = 0.1;
    this._innerGlow.material.opacity += (glowOpacity - this._innerGlow.material.opacity) * 0.1;

    if (isListening || isProcessing || isActivating) {
      this._innerGlow.material.color.set(isProcessing ? '#8B5CF6' : '#00D9FF');
    } else if (isPaused) {
      this._innerGlow.material.color.set('#64748B');
    } else if (isError) {
      this._innerGlow.material.color.set('#EF4444');
    } else {
      this._innerGlow.material.color.set('#8B5CF6');
    }

    // ── Halo ────────────────────────────────
    this._halo.material.opacity = isPaused ? 0.01 : 0.035 + Math.sin(t * 0.5) * 0.01;

    // ── Rings ───────────────────────────────
    const ringSpeedMult = isPaused ? 0.15 : isActivating ? 2.5 : isProcessing ? 3.5 : isSpeaking ? 1.5 : isListening ? 1.8 : 1.0;
    this._rings.forEach((ring, i) => {
      ring.rotation.z += ring.userData.speed * 0.01 * ringSpeedMult;
      const targetOpacity = isError ? 0.1 : (i < 2 ? 0.6 + Math.sin(t + i) * 0.1 : 0.3);
      ring.userData.mat.opacity += (targetOpacity - ring.userData.mat.opacity) * 0.05;
      if (isError) ring.userData.mat.color.set('#EF4444');
      else if (i % 2 === 0) ring.userData.mat.color.set('#00D9FF');
      else ring.userData.mat.color.set('#8B5CF6');
    });

    // ── Particles ───────────────────────────
    const pos = this._particlePositions;
    const convergeFactor = isListening ? 0.015 : 0;
    const limit = Math.min(this._particleCount, this._activeParticleLimit);
    for (let i = 0; i < limit; i++) {
      const ix = i*3, iy = i*3+1, iz = i*3+2;
      const phase = i * 0.5;
      pos[ix]  += Math.sin(t * 0.3 + phase) * 0.001;
      pos[iy]  += Math.cos(t * 0.4 + phase) * 0.001 - convergeFactor * 0.5;
      pos[iz]  += Math.sin(t * 0.25 + phase + 1) * 0.001;
      // Keep in sphere
      const len = Math.sqrt(pos[ix]**2 + pos[iy]**2 + pos[iz]**2);
      if (len < 1.5 || len > 3.5) {
        const theta = Math.random() * Math.PI * 2;
        const phi   = Math.acos(2 * Math.random() - 1);
        const r     = 2.0 + Math.random() * 1.3;
        pos[ix] = r * Math.sin(phi) * Math.cos(theta);
        pos[iy] = r * Math.sin(phi) * Math.sin(theta);
        pos[iz] = r * Math.cos(phi);
      }
    }
    this._particleGeo.attributes.position.needsUpdate = true;

    // Particle opacity by state
    let pOpacity = 0.6;
    if (isListening)  pOpacity = 0.9;
    if (isProcessing) pOpacity = 0.8;
    if (isError)      pOpacity = 0.2;
    this._particleSystem.material.opacity += (pOpacity - this._particleSystem.material.opacity) * 0.05;

    // ── Energy waves ─────────────────────────
    const showWaves = isListening || isSpeaking;
    this._waves.forEach((wave, i) => {
      const phase = wave.userData.phase;
      let scale, opacity;
      if (showWaves) {
        const p = ((t * 0.8 + phase / (Math.PI * 2)) % 1);
        scale = 1.0 + p * 2.5;
        opacity = (1 - p) * (isSpeaking ? 0.5 + this._amplitude * 0.5 : 0.4);
      } else {
        scale = 1.0;
        opacity = 0;
      }
      wave.scale.setScalar(scale);
      wave.userData.mat.opacity += (opacity - wave.userData.mat.opacity) * 0.1;
      wave.rotation.z = t * 0.1 + i * 0.5;
      if (isSpeaking) wave.userData.mat.color.set('#A78BFA');
      else wave.userData.mat.color.set('#00D9FF');
    });

    // ── Holographic grid ─────────────────────
    this._holoGrid.rotation.y = t * 0.08;
    this._holoGrid.rotation.x = t * 0.04;
    const gridOpacity = isProcessing ? 0.15 : 0.06;
    this._holoGrid.material.opacity += (gridOpacity - this._holoGrid.material.opacity) * 0.05;

    // ── Lights ────────────────────────────────
    this._lightCyan.intensity   = isListening ? 3.5 : 2.0 + Math.sin(t * 0.8) * 0.3;
    this._lightViolet.intensity = isProcessing ? 3.0 : 1.5 + Math.sin(t * 0.6 + 1) * 0.2;
    this._lightError.intensity  = isError ? 2.5 + Math.sin(t * 3) * 0.5 : 0;

    // ── Camera mouse tracking ─────────────────
    const targetX = this._mouse.x * 0.8;
    const targetY2 = this._mouse.y * 0.4;
    this._camera.position.x += (targetX - this._camera.position.x) * 0.03;
    this._camera.position.y += (-targetY2 - this._camera.position.y) * 0.03;
    this._camera.lookAt(0, 0, 0);
  }

  // ── Events ───────────────────────────────────────
  _bindEvents() {
    const rect = () => this._canvas.getBoundingClientRect();
    this._canvas.addEventListener('mousemove', (e) => {
      const r = rect();
      this._mouse.x = ((e.clientX - r.left) / r.width  - 0.5) * 2;
      this._mouse.y = ((e.clientY - r.top)  / r.height - 0.5) * 2;
    });
    this._canvas.addEventListener('mouseleave', () => {
      this._mouse.set(0, 0);
    });

    // Resize
    this._ro = new ResizeObserver(() => this._handleResize());
    this._ro.observe(this._canvas);

    this._onVisChange = () => {
      if (document.hidden) this.setPaused(true);
      else this.setPaused(false);
    };
    document.addEventListener('visibilitychange', this._onVisChange);
  }

  _handleResize() {
    const W = this._canvas.clientWidth;
    const H = this._canvas.clientHeight;
    if (!W || !H) return;
    this._renderer.setSize(W, H, false);
    this._camera.aspect = W / H;
    this._camera.updateProjectionMatrix();
  }

  // ── Cleanup ──────────────────────────────────────
  destroy() {
    if (this._animFrame) cancelAnimationFrame(this._animFrame);
    if (this._ro) this._ro.disconnect();
    if (this._onVisChange) document.removeEventListener('visibilitychange', this._onVisChange);
    this._renderer.dispose();
  }

  // ── Helpers ──────────────────────────────────────
  get currentState() { return this._state; }

  static isWebGLAvailable() {
    try {
      const canvas = document.createElement('canvas');
      return !!(canvas.getContext('webgl2') || canvas.getContext('webgl'));
    } catch { return false; }
  }
}
