/**
 * MOVIE MAGIC - Client-Side Interactivity
 * Seat selection, live availability polling, promo code copy, and UI helpers.
 */

document.addEventListener("DOMContentLoaded", () => {
  initSnowCrystals();
  initSeatSelector();
  initAdminSeatManager();
  initPromoCopy();
  initPasswordToggles();
});

function initSnowCrystals() {
  const canvas = document.getElementById("snow-canvas");
  if (!canvas) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return;
  }

  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  let width = 0;
  let height = 0;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);

  function resize() {
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  window.addEventListener("resize", resize);

  const count = Math.min(75, Math.max(36, Math.floor(window.innerWidth / 22)));
  const particles = Array.from({ length: count }, (_, idx) => createCrystal(true, idx % 3 !== 0));

  function createCrystal(randomY, isDetailedCrystal) {
    const isGoldTint = Math.random() < 0.18;
    return {
      x: Math.random() * width,
      y: randomY ? Math.random() * height : -20,
      radius: isDetailedCrystal ? 4.5 + Math.random() * 5.5 : 1.4 + Math.random() * 2.2,
      speedY: 0.45 + Math.random() * 1.15,
      drift: (Math.random() - 0.5) * 0.45,
      swayAmp: 0.3 + Math.random() * 0.7,
      swayPhase: Math.random() * Math.PI * 2,
      angle: Math.random() * Math.PI * 2,
      spin: (Math.random() - 0.5) * 0.014,
      opacity: isDetailedCrystal ? 0.28 + Math.random() * 0.38 : 0.2 + Math.random() * 0.45,
      detailed: isDetailedCrystal,
      color: isGoldTint ? "245, 224, 140" : "226, 238, 255",
    };
  }

  function drawSnowCrystal(p) {
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.angle);
    ctx.strokeStyle = `rgba(${p.color}, ${p.opacity})`;
    ctx.fillStyle = `rgba(${p.color}, ${p.opacity})`;

    if (!p.detailed) {
      ctx.beginPath();
      ctx.arc(0, 0, p.radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      return;
    }

    ctx.lineWidth = 1.1;
    ctx.lineCap = "round";
    const r = p.radius;
    const branchAt = r * 0.58;
    const branchLen = r * 0.34;

    for (let i = 0; i < 6; i++) {
      ctx.save();
      ctx.rotate((i * Math.PI) / 3);
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(0, -r);
      ctx.moveTo(0, -branchAt);
      ctx.lineTo(-branchLen * 0.65, -(branchAt + branchLen * 0.65));
      ctx.moveTo(0, -branchAt);
      ctx.lineTo(branchLen * 0.65, -(branchAt + branchLen * 0.65));
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }

  function animate() {
    ctx.clearRect(0, 0, width, height);
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      p.swayPhase += 0.015;
      p.y += p.speedY;
      p.x += p.drift + Math.sin(p.swayPhase) * p.swayAmp * 0.35;
      p.angle += p.spin;

      if (p.y > height + 24 || p.x < -30 || p.x > width + 30) {
        particles[i] = createCrystal(false, p.detailed);
        continue;
      }
      drawSnowCrystal(p);
    }
    requestAnimationFrame(animate);
  }

  requestAnimationFrame(animate);
}

function initSeatSelector() {
  const container = document.getElementById("seat-selector-app");
  if (!container) return;

  const maxSeats = parseInt(container.dataset.maxSeats || "10", 10);
  const currency = container.dataset.currency || "₹";
  const showId = container.dataset.showId;

  const selectedListEl = document.getElementById("selected-seats-display");
  const breakdownEl = document.getElementById("category-breakdown");
  const totalEl = document.getElementById("total-price-display");
  const countEl = document.getElementById("ticket-count-display");
  const hiddenInput = document.getElementById("selected-seats-input");
  const proceedBtn = document.getElementById("proceed-checkout-btn");
  const limitWarning = document.getElementById("seat-limit-warning");

  const selected = new Map(); // seatId -> { category, price }

  function renderSummary() {
    const seats = Array.from(selected.keys()).sort((a, b) => {
      if (a[0] !== b[0]) return a[0].localeCompare(b[0]);
      return parseInt(a.slice(1), 10) - parseInt(b.slice(1), 10);
    });

    let total = 0;
    const catTotals = { Silver: 0, Gold: 0, Platinum: 0 };
    seats.forEach((seatId) => {
      const info = selected.get(seatId);
      total += info.price;
      catTotals[info.category] = (catTotals[info.category] || 0) + 1;
    });

    if (seats.length === 0) {
      selectedListEl.innerHTML = '<span class="text-secondary">No seats selected yet</span>';
      breakdownEl.innerHTML = "";
      proceedBtn.disabled = true;
    } else {
      selectedListEl.innerHTML = seats
        .map(
          (s) =>
            `<span class="badge bg-warning text-dark me-1 mb-1 px-2 py-1">${s}</span>`
        )
        .join("");

      const parts = Object.entries(catTotals)
        .filter(([, cnt]) => cnt > 0)
        .map(([cat, cnt]) => `${cnt} × ${cat}`);
      breakdownEl.textContent = parts.join(" • ");
      proceedBtn.disabled = false;
    }

    countEl.textContent = String(seats.length);
    totalEl.textContent = `${currency}${total.toFixed(2)}`;
    hiddenInput.value = seats.join(",");
  }

  container.querySelectorAll(".seat-btn.available").forEach((btn) => {
    btn.addEventListener("click", () => {
      const seatId = btn.dataset.seat;
      const category = btn.dataset.category;
      const price = parseFloat(btn.dataset.price || "0");

      if (btn.classList.contains("booked") || btn.classList.contains("blocked")) {
        return;
      }

      if (selected.has(seatId)) {
        selected.delete(seatId);
        btn.classList.remove("selected");
        btn.setAttribute("aria-pressed", "false");
        if (limitWarning) limitWarning.classList.add("d-none");
      } else {
        if (selected.size >= maxSeats) {
          if (limitWarning) {
            limitWarning.textContent = `Maximum ${maxSeats} seats can be selected per booking.`;
            limitWarning.classList.remove("d-none");
          }
          return;
        }
        selected.set(seatId, { category, price });
        btn.classList.add("selected");
        btn.setAttribute("aria-pressed", "true");
      }
      renderSummary();
    });
  });

  // Refresh live seat availability from API so stale tabs stay accurate
  const refreshBtn = document.getElementById("refresh-seats-btn");
  if (refreshBtn && showId) {
    refreshBtn.addEventListener("click", async () => {
      try {
        const res = await fetch(`/api/shows/${encodeURIComponent(showId)}/seats`);
        if (!res.ok) return;
        const data = await res.json();
        const bookedSet = new Set(data.booked_seats || []);
        const blockedSet = new Set(data.blocked_seats || []);

        container.querySelectorAll(".seat-btn").forEach((btn) => {
          const id = btn.dataset.seat;
          if (bookedSet.has(id)) {
            btn.className = `seat-btn booked`;
            btn.disabled = true;
            selected.delete(id);
          } else if (blockedSet.has(id)) {
            btn.className = `seat-btn blocked`;
            btn.disabled = true;
            selected.delete(id);
          }
        });
        const availCountEl = document.getElementById("live-available-count");
        if (availCountEl) availCountEl.textContent = String(data.available_seats);
        renderSummary();
      } catch (_err) {
        // Silent fallback
      }
    });
  }

  renderSummary();
}

function initAdminSeatManager() {
  const manager = document.getElementById("admin-seat-manager");
  if (!manager) return;

  const hiddenInput = document.getElementById("admin-blocked-seats-input");
  const blockedDisplay = document.getElementById("admin-blocked-display");
  const blockedSet = new Set(
    (hiddenInput.value || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
  );

  function syncAdminSeats() {
    const arr = Array.from(blockedSet).sort();
    hiddenInput.value = arr.join(",");
    blockedDisplay.textContent = arr.length ? arr.join(", ") : "None";
  }

  manager.querySelectorAll(".admin-seat-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const seatId = btn.dataset.seat;
      if (btn.classList.contains("booked")) return;
      if (blockedSet.has(seatId)) {
        blockedSet.delete(seatId);
        btn.classList.remove("blocked");
        btn.classList.add("available");
      } else {
        blockedSet.add(seatId);
        btn.classList.remove("available");
        btn.classList.add("blocked");
      }
      syncAdminSeats();
    });
  });

  syncAdminSeats();
}

function initPromoCopy() {
  document.querySelectorAll("[data-copy-code]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const code = btn.dataset.copyCode;
      try {
        await navigator.clipboard.writeText(code);
        const original = btn.innerHTML;
        btn.innerHTML = '<i class="fa-solid fa-check me-1"></i>Copied';
        setTimeout(() => {
          btn.innerHTML = original;
        }, 1600);
      } catch (_err) {
        // Ignore clipboard errors in restricted contexts
      }
    });
  });
}

function initPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.togglePassword;
      const input = document.getElementById(targetId);
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
      btn.innerHTML = isPassword
        ? '<i class="fa-regular fa-eye-slash"></i>'
        : '<i class="fa-regular fa-eye"></i>';
    });
  });
}
