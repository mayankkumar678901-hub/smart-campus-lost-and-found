document.addEventListener("DOMContentLoaded", () => {
  // 1. Live photo preview on the Report Lost/Found page
  const imageInput = document.getElementById("itemImageInput");
  const previewBox = document.getElementById("itemImagePreview");
  if (imageInput && previewBox) {
    imageInput.addEventListener("change", () => {
      const file = imageInput.files && imageInput.files[0];
      if (!file) {
        previewBox.innerHTML =
          '<span class="text-muted small"><i class="bi bi-image me-1"></i>Photo preview will appear here</span>';
        return;
      }
      const reader = new FileReader();
      reader.onload = (ev) => {
        previewBox.innerHTML = `<img src="${ev.target.result}" alt="Selected item preview" class="img-fluid">`;
      };
      reader.readAsDataURL(file);
    });
  }

  // 2. Demo quick-login buttons on Login page
  document.querySelectorAll("[data-demo-email]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const form = document.getElementById("loginForm");
      const idInput = document.getElementById("loginIdentifier");
      const pwInput = document.getElementById("loginPassword");
      if (form && idInput && pwInput) {
        idInput.value = btn.dataset.demoEmail;
        pwInput.value = btn.dataset.demoPassword;
        form.submit();
      }
    });
  });

  // 3. Interactive Live API Explorer on /api-docs
  const tryButtons = document.querySelectorAll("[data-api-try]");
  const apiOutput = document.getElementById("apiTryOutput");
  const apiUrlLabel = document.getElementById("apiTryUrl");
  if (tryButtons.length && apiOutput) {
    tryButtons.forEach((btn) => {
      btn.addEventListener("click", async () => {
        const endpoint = btn.dataset.apiTry;
        if (apiUrlLabel) apiUrlLabel.textContent = `GET ${endpoint}`;
        apiOutput.textContent = "Loading live SQLite JSON response...";
        try {
          const resp = await fetch(endpoint);
          const data = await resp.json();
          apiOutput.textContent = JSON.stringify(data, null, 2);
        } catch (err) {
          apiOutput.textContent = `Request failed: ${err.message}`;
        }
      });
    });
  }

  // 4. Refresh Smart Matches asynchronously via REST API on Item Detail page
  const refreshBtn = document.getElementById("refreshMatchesApiBtn");
  const matchContainer = document.getElementById("smartMatchesContainer");
  if (refreshBtn && matchContainer) {
    refreshBtn.addEventListener("click", async () => {
      const itemId = refreshBtn.dataset.itemId;
      const daysWindow = document.getElementById("daysWindowSelect")?.value || "30";
      const catId = document.getElementById("matchCategorySelect")?.value || "";
      const locId = document.getElementById("matchLocationSelect")?.value || "";

      const params = new URLSearchParams({ days_window: daysWindow });
      if (catId) params.set("category_id", catId);
      if (locId) params.set("location_id", locId);

      refreshBtn.disabled = true;
      refreshBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Ranking...';

      try {
        const resp = await fetch(`/api/items/${itemId}/matches?${params.toString()}`);
        const data = await resp.json();
        renderSmartMatches(matchContainer, data.matches || []);
      } catch (err) {
        console.error(err);
      } finally {
        refreshBtn.disabled = false;
        refreshBtn.innerHTML = '<i class="bi bi-magic me-1"></i>Run Smart Match';
      }
    });
  }

  // 5. Dynamic Campus Lookup & Mode Toggle on /register
  const campusSelect = document.getElementById("registerCampusSelect");
  const campusPreview = document.getElementById("campusLivePreview");
  const modeExistingRadio = document.getElementById("campusModeExisting");
  const modeNewRadio = document.getElementById("campusModeNew");
  const existingPanel = document.getElementById("existingCampusPanel");
  const newPanel = document.getElementById("newCampusPanel");
  const newCampusNameInput = document.getElementById("newCampusNameInput");

  async function loadCampusPreview(campusId) {
    if (!campusPreview || !campusId) return;
    campusPreview.innerHTML = '<div class="small text-muted">Loading campus details...</div>';
    try {
      const resp = await fetch(`/api/campuses/${campusId}`);
      const data = await resp.json();
      const c = data.campus;
      if (!c) return;
      const locBadges = (c.locations || [])
        .slice(0, 6)
        .map((l) => `<span class="badge bg-white text-dark border me-1 mb-1">${escapeHtml(l.name)}</span>`)
        .join("");
      const moreCount = Math.max(0, (c.locations || []).length - 6);

      campusPreview.innerHTML = `
        <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
          <div>
            <span class="badge bg-primary me-1">${escapeHtml(c.short_code)}</span>
            <strong class="small">${escapeHtml(c.name)}</strong>
            <div class="small text-muted">${escapeHtml(c.city)}${c.state ? ", " + escapeHtml(c.state) : ""} &bull; ${escapeHtml(c.campus_type)}</div>
          </div>
          <span class="badge bg-success-subtle text-success border border-success-subtle">${c.stats?.total_items ?? 0} reports</span>
        </div>
        <div class="small text-secondary mb-2">
          <div><i class="bi bi-shield-check text-primary me-1"></i><strong>Security Desk:</strong> ${escapeHtml(c.security_desk_location)}</div>
          ${c.helpdesk_phone || c.helpdesk_email ? `<div><i class="bi bi-telephone text-primary me-1"></i>${escapeHtml(c.helpdesk_phone)} ${c.helpdesk_email ? "&bull; " + escapeHtml(c.helpdesk_email) : ""}</div>` : ""}
        </div>
        <div>${locBadges}${moreCount > 0 ? `<span class="badge bg-light text-muted border">+${moreCount} more</span>` : ""}</div>
      `;
    } catch (err) {
      campusPreview.innerHTML = '<div class="small text-danger">Unable to load campus details.</div>';
    }
  }

  function syncCampusMode() {
    if (!modeExistingRadio || !modeNewRadio) return;
    const isNew = modeNewRadio.checked;
    if (existingPanel) existingPanel.classList.toggle("d-none", isNew);
    if (newPanel) newPanel.classList.toggle("d-none", !isNew);
    if (campusSelect) campusSelect.required = !isNew;
    if (newCampusNameInput) newCampusNameInput.required = isNew;
  }

  if (campusSelect) {
    campusSelect.addEventListener("change", () => loadCampusPreview(campusSelect.value));
    if (campusSelect.value) loadCampusPreview(campusSelect.value);
  }
  if (modeExistingRadio && modeNewRadio) {
    modeExistingRadio.addEventListener("change", syncCampusMode);
    modeNewRadio.addEventListener("change", syncCampusMode);
    syncCampusMode();
  }
});

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function renderSmartMatches(container, matches) {
  if (!matches.length) {
    container.innerHTML = `
      <div class="alert alert-light border text-muted mb-0">
        <i class="bi bi-info-circle me-1"></i>
        No opposite-type items met the match threshold for the selected category/date/location window.
      </div>`;
    return;
  }

  container.innerHTML = matches
    .map((m) => {
      const score = Number(m.match_score || 0);
      const barClass = score >= 70 ? "bg-success" : score >= 45 ? "bg-primary" : "bg-warning";
      const reasons = (m.match_reasons || [])
        .map((r) => `<span class="badge bg-light text-dark border me-1 mb-1">${escapeHtml(r)}</span>`)
        .join("");

      return `
        <div class="match-card p-3 mb-3">
          <div class="d-flex justify-content-between align-items-start gap-2 flex-wrap">
            <div>
              <span class="badge ${m.report_type === "lost" ? "badge-lost" : "badge-found"} me-1 text-uppercase">
                ${escapeHtml(m.report_type)}
              </span>
              <span class="text-muted small fw-semibold">${escapeHtml(m.reference_code)}</span>
              <h6 class="mt-1 mb-1">
                <a href="/items/${m.id}" class="text-decoration-none text-dark fw-semibold">
                  ${escapeHtml(m.title)}
                </a>
              </h6>
            </div>
            <div class="text-end">
              <span class="badge ${barClass} fs-6">${score}%</span>
              <div class="small text-muted">${escapeHtml(m.match_level)}</div>
            </div>
          </div>
          <div class="progress my-2" style="height: 6px;">
            <div class="progress-bar ${barClass}" style="width: ${score}%"></div>
          </div>
          <div class="small text-muted mb-2">
            <i class="bi bi-geo-alt me-1"></i>${escapeHtml(m.location_name)}
            <span class="mx-2">&bull;</span>
            <i class="bi bi-calendar3 me-1"></i>${escapeHtml(m.incident_date)}
            <span class="mx-2">&bull;</span>
            <i class="bi bi-tag me-1"></i>${escapeHtml(m.category_name)}
          </div>
          <div>${reasons}</div>
        </div>`;
    })
    .join("");
}
