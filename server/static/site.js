(() => {
  "use strict";

  document.documentElement.classList.add("js-ready");

  const isRtl = document.documentElement.dir === "rtl";
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const mobileMedia = window.matchMedia("(max-width: 720px)");

  // ------------------------------------------------------------------
  // 1. Copy prompt buttons
  // ------------------------------------------------------------------
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    const defaultLabel = btn.textContent;
    const copiedLabel = btn.getAttribute("data-copied") || "Copied";
    btn.addEventListener("click", async () => {
      const value = btn.getAttribute("data-copy") || "";
      try {
        await navigator.clipboard.writeText(value);
      } catch {
        const area = document.createElement("textarea");
        area.value = value;
        area.setAttribute("readonly", "");
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        document.body.removeChild(area);
      }
      btn.textContent = copiedLabel;
      window.setTimeout(() => {
        btn.textContent = defaultLabel;
      }, 1800);
    });
  });

  // ------------------------------------------------------------------
  // 2. The Seam — Human / Agent split + live raw fetch & SHA-256
  // ------------------------------------------------------------------
  const stage = document.querySelector(".seam-stage");
  const slider = document.querySelector(".seam-slider");
  const handle = document.querySelector(".seam-handle");
  const agentPre = document.getElementById("seam-agent-pre");
  const agentStats = document.getElementById("seam-agent-stats");

  function setSeam(pct) {
    const clamped = Math.max(8, Math.min(92, Number(pct)));
    if (stage) {
      stage.style.setProperty("--seam", clamped + "%");
    }
    if (slider) {
      slider.value = String(Math.round(clamped));
    }
  }

  function setSeamMode(mode) {
    if (!stage) return;
    stage.setAttribute("data-mode", mode);
    document.querySelectorAll("[data-seam-mode]").forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-seam-mode") === mode ? "true" : "false");
    });
  }

  if (stage) {
    if (reducedMotion || mobileMedia.matches) {
      setSeam(62);
    } else {
      const start = performance.now();
      const duration = 900;
      const from = 100;
      const to = 62;
      const tick = (now) => {
        const t = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(2, -10 * t);
        setSeam(from + (to - from) * eased);
        if (t < 1) {
          requestAnimationFrame(tick);
        } else {
          setSeam(to);
        }
      };
      requestAnimationFrame(tick);
    }

    if (slider) {
      slider.addEventListener("input", () => setSeam(slider.value));
    }

    if (handle) {
      let dragging = false;
      const move = (clientX) => {
        const rect = stage.getBoundingClientRect();
        if (!rect.width) return;
        const raw = ((clientX - rect.left) / rect.width) * 100;
        setSeam(isRtl ? 100 - raw : raw);
      };
      handle.addEventListener("pointerdown", (e) => {
        dragging = true;
        handle.setPointerCapture(e.pointerId);
        move(e.clientX);
      });
      handle.addEventListener("pointermove", (e) => {
        if (dragging) move(e.clientX);
      });
      handle.addEventListener("pointerup", () => {
        dragging = false;
      });
      handle.addEventListener("pointercancel", () => {
        dragging = false;
      });
    }

    document.querySelectorAll("[data-seam-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setSeamMode(btn.getAttribute("data-seam-mode") || "human");
      });
    });

    const agentLayer = stage.querySelector(".seam-agent");
    if (agentLayer) {
      agentLayer.addEventListener("click", (e) => {
        if (!mobileMedia.matches || stage.getAttribute("data-mode") !== "human") return;
        if (e.target instanceof Element && e.target.closest("a, button")) return;
        const sel = window.getSelection();
        if (sel && sel.toString().length > 0) return;
        setSeamMode("agent");
      });
    }

    if (agentPre && agentStats) {
      fetch("/llms.txt", { headers: { Accept: "text/plain" }, cache: "no-store" })
        .then(async (res) => {
          if (!res.ok) return;
          const text = await res.text();
          agentPre.textContent = text;
          const bytes = new TextEncoder().encode(text);
          let hex = agentStats.getAttribute("data-fallback-sha") || "";
          if (window.crypto && window.crypto.subtle) {
            const digest = await window.crypto.subtle.digest("SHA-256", bytes);
            hex = Array.from(new Uint8Array(digest))
              .map((b) => b.toString(16).padStart(2, "0"))
              .join("")
              .slice(0, 16);
          }
          agentStats.textContent = `${res.status} · ${bytes.length} B · sha256 ${hex}`;
        })
        .catch(() => {
          // Keep server-rendered text and digest if offline.
        });
    }
  }

  // ------------------------------------------------------------------
  // 3. One bug, ten phases interactive inspector + Human Approval Gate
  // ------------------------------------------------------------------
  const inspector = document.getElementById("phase-inspector");
  if (!inspector) return;

  const fallbackItems = Array.from(inspector.querySelectorAll(".phase-fallback > li"));
  const phases = fallbackItems.map((li) => ({
    code: Number(li.getAttribute("data-code") || "0"),
    tag: li.getAttribute("data-tag") || "",
    title: li.getAttribute("data-title") || "",
    summary: li.getAttribute("data-summary") || "",
    ledger: li.getAttribute("data-ledger") || "",
  }));

  if (phases.length !== 10) return;

  const CODE_LINES = [
    { n: "01", text: "def charge_with_retry(order, gateway):" },
    { n: "02", text: "    legacy_retry_flag = True  # dead toggle", phaseRemoved: 6 },
    { n: "03", text: "    state = PaymentState.INIT", phaseAdded: 5 },
    { n: "04", text: "    key = order.idempotency_key", phaseAdded: 5 },
    { n: "05", text: "    for attempt in range(3):" },
    { n: "06", text: "        try:" },
    { n: "07", text: "            return gateway.charge(order.id, order.cents)", bugUntil: 5 },
    { n: "08", text: "            return gateway.charge(order.id, order.cents, key=key)", phaseAdded: 5 },
    { n: "09", text: "        except TimeoutError:" },
    { n: "10", text: "            if not legacy_retry_flag: break", phaseRemoved: 6 },
    { n: "11", text: "            if state == PaymentState.CHARGED: raise", phaseAdded: 5 },
    { n: "12", text: "            continue  # retries blindly -> double charge", bugUntil: 5 },
    { n: "13", text: "            state = PaymentState.TIMED_OUT  # safe retry", phaseAdded: 5 },
    { n: "14", text: "    raise PaymentFailed(order.id)" },
  ];

  let activeIndex = 0;
  let gateApproved = false;

  const phaseRail = inspector.querySelector(".phase-rail");
  const tabs = Array.from(inspector.querySelectorAll(".phase-tab"));
  const titleEl = document.getElementById("ins-title");
  const tagEl = document.getElementById("ins-tag");
  const summaryEl = document.getElementById("ins-summary");
  const codeEl = document.getElementById("ins-code");
  const traceEl = document.getElementById("ins-trace");
  const ledgerEl = document.getElementById("ins-ledger");
  const prevBtn = document.getElementById("ins-prev");
  const nextBtn = document.getElementById("ins-next");
  const gatePanel = document.getElementById("ins-gate");
  const gateBtn = document.getElementById("ins-gate-approve");
  const gateDoneBar = document.getElementById("ins-gate-done");
  const gateResetBtn = document.getElementById("ins-gate-reset");
  const lockMsg = document.getElementById("ins-lock-msg");

  function renderCode(phaseCode) {
    codeEl.textContent = "";
    CODE_LINES.forEach((line) => {
      if (line.phaseAdded && phaseCode < line.phaseAdded) return;
      if (line.phaseRemoved && phaseCode > line.phaseRemoved) return;

      const span = document.createElement("span");
      span.className = "code-line";
      if (line.bugUntil && phaseCode >= 1 && phaseCode < line.bugUntil) {
        span.classList.add("is-bug");
      }
      if (line.phaseRemoved && phaseCode === line.phaseRemoved) {
        span.classList.add("is-dele");
      }
      if (line.phaseAdded && phaseCode >= line.phaseAdded) {
        span.classList.add("is-added");
      }
      const prefix = line.phaseRemoved && phaseCode === line.phaseRemoved ? "₰ " : "  ";
      span.textContent = `${line.n} ${prefix}${line.text}`;
      codeEl.appendChild(span);
    });
  }

  function render() {
    const current = phases[activeIndex];
    titleEl.textContent = current.title;
    tagEl.textContent = current.tag;
    summaryEl.textContent = current.summary;
    renderCode(current.code);

    if (traceEl) {
      traceEl.hidden = current.code !== 4;
    }

    // Update ledger margin cumulatively
    ledgerEl.textContent = "";
    phases.slice(0, activeIndex + 1).forEach((item, idx) => {
      const li = document.createElement("li");
      if (idx === activeIndex) li.className = "is-current";
      li.textContent = item.ledger;
      ledgerEl.appendChild(li);
    });

    tabs.forEach((tab, idx) => {
      const locked = idx >= 2 && !gateApproved;
      tab.setAttribute("aria-current", idx === activeIndex ? "step" : "false");
      tab.classList.toggle("is-locked", locked);
      tab.classList.toggle("is-proved", !locked && idx <= activeIndex);
      const dot = tab.querySelector(".phase-dot");
      if (dot) {
        dot.textContent = locked ? "■" : idx <= activeIndex ? "✓" : "·";
      }
    });

    if (prevBtn) prevBtn.disabled = activeIndex === 0;
    const atGate = activeIndex === 1 && !gateApproved;
    if (nextBtn) {
      nextBtn.hidden = atGate;
      nextBtn.disabled = activeIndex === phases.length - 1;
    }
    if (gatePanel) {
      gatePanel.hidden = !atGate;
    }
    if (gateDoneBar) {
      gateDoneBar.hidden = !gateApproved;
    }
    if (lockMsg) {
      lockMsg.hidden = true;
    }
  }

  function centerActiveTab() {
    const activeTab = tabs[activeIndex];
    if (!activeTab || !phaseRail) return;
    if (phaseRail.scrollWidth > phaseRail.clientWidth) {
      activeTab.scrollIntoView({
        block: "nearest",
        inline: "center",
        behavior: reducedMotion ? "auto" : "smooth",
      });
    }
  }

  function selectPhase(idx) {
    if (idx >= 2 && !gateApproved) {
      activeIndex = 1;
      render();
      centerActiveTab();
      if (lockMsg) lockMsg.hidden = false;
      if (gateBtn) gateBtn.focus();
      return;
    }
    activeIndex = Math.max(0, Math.min(phases.length - 1, idx));
    render();
    centerActiveTab();
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => selectPhase(idx));
    tab.addEventListener("keydown", (e) => {
      const forward = isRtl ? "ArrowLeft" : "ArrowRight";
      const backward = isRtl ? "ArrowRight" : "ArrowLeft";
      if (e.key === forward) {
        e.preventDefault();
        selectPhase(Math.min(phases.length - 1, idx + 1));
      } else if (e.key === backward) {
        e.preventDefault();
        selectPhase(Math.max(0, idx - 1));
      }
    });
  });

  if (prevBtn) prevBtn.addEventListener("click", () => selectPhase(activeIndex - 1));
  if (nextBtn) nextBtn.addEventListener("click", () => selectPhase(activeIndex + 1));
  if (gateBtn) {
    gateBtn.addEventListener("click", () => {
      gateApproved = true;
      selectPhase(2);
    });
  }
  if (gateResetBtn) {
    gateResetBtn.addEventListener("click", () => {
      gateApproved = false;
      selectPhase(1);
    });
  }

  render();
})();
