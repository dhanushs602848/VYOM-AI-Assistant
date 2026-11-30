/**
 * VYOM – Waveform visualizer (canvas-based)
 */
export class Waveform {
  constructor(canvas) {
    this._canvas = canvas;
    this._ctx = canvas.getContext('2d');
    this._active = false;
    this._bars = 32;
    this._heights = new Array(this._bars).fill(0);
    this._targets = new Array(this._bars).fill(0);
    this._frame = null;
    this._draw();
  }

  activate() {
    this._active = true;
    this._animate();
  }

  deactivate() {
    this._active = false;
  }

  _animate() {
    if (!this._active) {
      this._decay();
      return;
    }
    // Simulate reactive bars when no actual audio amplitude
    for (let i = 0; i < this._bars; i++) {
      this._targets[i] = Math.random() * 0.9 + 0.1;
    }
    this._frame = requestAnimationFrame(() => this._animate());
    this._update();
    this._draw();
  }

  _decay() {
    let anyActive = false;
    for (let i = 0; i < this._bars; i++) {
      this._heights[i] *= 0.85;
      if (this._heights[i] > 0.01) anyActive = true;
    }
    this._draw();
    if (anyActive) requestAnimationFrame(() => this._decay());
  }

  _update() {
    for (let i = 0; i < this._bars; i++) {
      this._heights[i] += (this._targets[i] - this._heights[i]) * 0.3;
    }
  }

  _draw() {
    const { width, height } = this._canvas;
    const ctx = this._ctx;
    ctx.clearRect(0, 0, width, height);

    if (!this._active && this._heights.every(h => h < 0.01)) return;

    const barW = width / this._bars - 2;
    const cx = '#00D9FF';
    const vx = '#8B5CF6';

    for (let i = 0; i < this._bars; i++) {
      const h = this._heights[i] * height * 0.8;
      const x = i * (barW + 2);
      const y = (height - h) / 2;

      const grad = ctx.createLinearGradient(0, y, 0, y + h);
      grad.addColorStop(0, cx);
      grad.addColorStop(1, vx);

      ctx.fillStyle = grad;
      ctx.globalAlpha = this._active ? 0.85 : 0.3;
      ctx.beginPath();
      ctx.roundRect(x, y, barW, h, barW / 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  resize(w, h) {
    this._canvas.width  = w;
    this._canvas.height = h;
  }
}
