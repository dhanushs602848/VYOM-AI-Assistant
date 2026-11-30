/**
 * VYOM – Waveform visualizer reacting to genuine audio/TTS amplitude
 */
export class Waveform {
  constructor(canvas) {
    this._canvas = canvas;
    this._ctx = canvas.getContext('2d');
    this._active = false;
    this._bars = 28;
    this._heights = new Array(this._bars).fill(0);
    this._targets = new Array(this._bars).fill(0);
    this._amplitude = 0;
    this._phase = 0;
    this._frame = null;
    this._draw();
  }

  activate() {
    if (this._active) return;
    this._active = true;
    this._animate();
  }

  deactivate() {
    this._active = false;
    this._amplitude = 0;
  }

  setAmplitude(val) {
    this._amplitude = Math.max(0, Math.min(1, Number(val) || 0));
  }

  _animate() {
    if (!this._active) {
      this._decay();
      return;
    }
    this._phase += 0.22;
    const base = Math.max(0.06, this._amplitude);
    for (let i = 0; i < this._bars; i++) {
      const centerWeight = 1 - Math.abs((i - (this._bars - 1) / 2) / (this._bars / 2)) * 0.55;
      const wave = 0.65 + 0.35 * Math.sin(this._phase + i * 0.45);
      this._targets[i] = Math.min(1, base * centerWeight * wave);
    }
    this._update();
    this._draw();
    this._frame = requestAnimationFrame(() => this._animate());
  }

  _decay() {
    let anyActive = false;
    for (let i = 0; i < this._bars; i++) {
      this._heights[i] *= 0.82;
      if (this._heights[i] > 0.01) anyActive = true;
    }
    this._draw();
    if (anyActive) this._frame = requestAnimationFrame(() => this._decay());
  }

  _update() {
    for (let i = 0; i < this._bars; i++) {
      this._heights[i] += (this._targets[i] - this._heights[i]) * 0.35;
    }
  }

  _draw() {
    const { width, height } = this._canvas;
    const ctx = this._ctx;
    ctx.clearRect(0, 0, width, height);
    if (!this._active && this._heights.every(h => h < 0.01)) return;

    const barW = width / this._bars - 3;
    for (let i = 0; i < this._bars; i++) {
      const h = Math.max(3, this._heights[i] * height * 0.82);
      const x = i * (barW + 3);
      const y = (height - h) / 2;

      const grad = ctx.createLinearGradient(0, y, 0, y + h);
      grad.addColorStop(0, '#00D9FF');
      grad.addColorStop(1, '#8B5CF6');

      ctx.fillStyle = grad;
      ctx.globalAlpha = this._active ? 0.9 : 0.3;
      ctx.beginPath();
      ctx.roundRect(x, y, barW, h, barW / 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
}
