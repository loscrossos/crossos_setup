(() => {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const TOKEN = params.get("token") || sessionStorage.getItem("crossos_token") || "";
  if (TOKEN) {
    sessionStorage.setItem("crossos_token", TOKEN);
  }

  const CATEGORY_META = [
    { key: "system_settings", title: "System & OS Settings", icon: "⚙" },
    { key: "base_dev", title: "Base Developer Tools", icon: "🛠" },
    { key: "ide", title: "Code Editors / IDEs", icon: "💻" },
    { key: "day_to_day", title: "Day-to-Day Tools", icon: "📦" },
  ];

  const appState = {
    step: 1,
    data: null,
    selectedIds: new Set(),
    snapCleanup: {
      enabled: false,
      install_deb_firefox_first: true,
      backup_user_data: true,
      delete_user_data: true,
    },
    userConfigs: {}, // username -> { tasks: [...], wallpaper_path: "" }
    showCommands: false,
    planSteps: [],
    job: { running: false, steps: [] },
    logs: [],
    savedLogs: [],
    logsDir: "",
    viewingSavedLog: null, // { filename, lines }
    postAction: "none",
    powerOnlyOnSuccess: false,
    powerCountdown: null,
    sse: null,
    activePreset: "recommended",
  };

  // --- Theme ---
  const initTheme = () => {
    const saved = localStorage.getItem("crossos_theme");
    const prefersLight = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
    const theme = saved || (prefersLight ? "light" : "dark");
    document.documentElement.setAttribute("data-theme", theme);
  };

  const toggleTheme = () => {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("crossos_theme", next);
  };

  // --- Helpers ---
  const $ = (id) => document.getElementById(id);

  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const toast = (msg, kind = "ok") => {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    $("toastContainer").appendChild(el);
    setTimeout(() => el.remove(), 4200);
  };

  const api = async (path, method = "GET", body = null) => {
    const opts = {
      method,
      headers: { "X-CrossOS-Token": TOKEN },
    };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || data.message || `HTTP ${res.status}`);
    }
    return data;
  };

  const formatMB = (mb) => {
    if (!mb) return "0 MB";
    if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
    return `${mb} MB`;
  };

  const buildPayload = () => ({
    selected_ids: Array.from(appState.selectedIds),
    snap_cleanup: appState.snapCleanup,
    user_configs: appState.userConfigs,
    post_action: appState.postAction,
    power_only_on_success: appState.powerOnlyOnSuccess,
  });

  // --- Initialization & Defaults ---
  const applyPreset = (preset, silent = false) => {
    if (!appState.data) return;
    appState.activePreset = preset;
    appState.selectedIds.clear();

    for (const item of appState.data.catalog) {
      if (preset === "none") continue;
      if (preset === "recommended") {
        if (item.recommended && !item.installed) {
          appState.selectedIds.add(item.id);
        }
      } else if (preset === "ai_dev" || preset === "desktop") {
        if (item.presets.includes(preset) && !item.installed) {
          appState.selectedIds.add(item.id);
        }
      }
    }

    // Default snap cleanup ON for Linux presets when snap is present
    if (appState.data.snaps?.supported && appState.data.snaps?.snap_present) {
      appState.snapCleanup.enabled = preset !== "none";
      appState.snapCleanup.install_deb_firefox_first = Boolean(appState.data.snaps.has_firefox_snap);
      appState.snapCleanup.backup_user_data = (appState.data.snaps.user_data || []).length > 0;
    } else {
      appState.snapCleanup.enabled = false;
    }

    renderAll();
    if (!silent) {
      const names = { ai_dev: "AI / Python Dev", desktop: "Day-to-Day Desktop", recommended: "Missing Recommended", none: "Cleared" };
      toast(`Preset applied: ${names[preset] || preset}`);
    }
  };

  const syncUserConfigDefaults = (users, tasksCatalog) => {
    const recTaskIds = tasksCatalog.filter((t) => t.recommended).map((t) => t.id);
    const validNames = new Set(users.map((u) => u.username));

    for (const key of Object.keys(appState.userConfigs)) {
      if (!validNames.has(key)) delete appState.userConfigs[key];
    }

    for (const u of users) {
      if (!appState.userConfigs[u.username]) {
        // Pre-select recommended per-user tasks for non-admin standard users by default
        appState.userConfigs[u.username] = {
          tasks: u.is_admin ? [] : [...recTaskIds],
          wallpaper_path: "",
        };
      }
    }
  };

  // --- Renderers ---
  const renderSystemHeader = () => {
    const sys = appState.data.system;
    const osIcons = { windows: "🪟", linux: "🐧", macos: "🍎" };
    $("osSummary").textContent = `${osIcons[sys.os] || ""} ${sys.os_pretty} · ${sys.arch.toUpperCase()}${sys.desktop ? ` · ${sys.desktop}` : ""}`;

    const pills = [
      { label: "Package Mgr", val: `${sys.pkg_mgr.name} (${sys.pkg_mgr.available ? "ready" : "missing"})`, cls: sys.pkg_mgr.available ? "ok" : "warn" },
      { label: "GPU", val: sys.gpu, cls: sys.has_nvidia ? "ok" : "" },
      { label: "Free Disk", val: `${sys.free_gb} GB / ${sys.total_gb} GB`, cls: sys.free_gb >= 25 ? "ok" : "warn" },
      { label: "Admin", val: sys.is_admin ? `Elevated (${sys.current_user})` : "Not elevated", cls: sys.is_admin ? "ok" : "warn" },
    ];
    $("healthPills").innerHTML = pills
      .map((p) => `<span class="health-pill ${p.cls}"><span>${esc(p.label)}:</span> <strong>${esc(p.val)}</strong></span>`)
      .join("");

    const wb = $("warningsBanner");
    if (sys.warnings && sys.warnings.length > 0) {
      wb.innerHTML = sys.warnings.map((w) => `<div>⚠ ${esc(w)}</div>`).join("");
      wb.classList.remove("hidden");
    } else {
      wb.classList.add("hidden");
    }

    $("winDebloatPill").classList.toggle("hidden", sys.os !== "windows");
    if (sys.os === "windows") {
      $("createUserHint").textContent =
        "Creates a standard local Windows account, removes provisioned bloatware system-wide, and configures automatic first-login debloating.";
    }
  };

  const renderSnapSection = () => {
    const sec = $("snapSection");
    const snaps = appState.data.snaps;
    if (!snaps || !snaps.supported) {
      sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");

    if (!snaps.snap_present && snaps.nosnap_pinned) {
      sec.innerHTML = `
        <div class="snap-header">
          <div>
            <div class="snap-title">✅ Snap-Free Linux System Verified</div>
            <p class="muted">No Snap packages, snapd daemon, or ~/snap directories detected, and APT is pinned to prevent reinstallation.</p>
          </div>
          <span class="pill pill-green">Clean</span>
        </div>`;
      return;
    }

    const sc = appState.snapCleanup;
    const snapPills = (snaps.snaps || [])
      .map((s) => `<span class="pill pill-red">${esc(s.name)} <small>(${esc(s.version)})</small></span>`)
      .join("");

    const dataList = (snaps.user_data || [])
      .map((d) => `<li><code>${esc(d.path)}</code> — <strong>${esc(d.size_human)}</strong> (${d.item_count} app folders: ${esc(d.items.join(", "))})</li>`)
      .join("");

    sec.innerHTML = `
      <div class="snap-header">
        <div>
          <div class="snap-title">
            <span>🧹 Remove Snap &amp; Prevent Future Snaps (Ubuntu / Kubuntu)</span>
            <span class="pill pill-red">${(snaps.snaps || []).length} snap(s) detected</span>
          </div>
          <p class="muted">CrossOS Linux uses native .deb packages only. Enable below to cleanly purge every Snap app, snapd, and pin APT against snaps.</p>
        </div>
        <label class="toggle-inline" style="font-weight:700; color:var(--text);">
          <input type="checkbox" id="chkSnapEnable" ${sc.enabled ? "checked" : ""} />
          <span>Purge Snap before installs</span>
        </label>
      </div>
      ${snapPills ? `<div class="snap-list-pills">${snapPills}</div>` : ""}
      ${
        dataList
          ? `<div class="snap-warning-box">
              <strong>⚠ User Data Warning:</strong> Existing Snap data folders were found on disk. Removing Snap deletes app profiles stored inside <code>~/snap</code> unless backed up first:
              <ul style="margin:6px 0 0 18px; padding:0;">${dataList}</ul>
            </div>`
          : ""
      }
      ${
        snaps.has_firefox_snap
          ? `<div class="snap-warning-box" style="margin-top:8px;">
              <strong>ℹ Snap Firefox Detected:</strong> If you are viewing this page in Snap Firefox, removing Snap will close that browser window. Installing native <code>.deb</code> Firefox first keeps your browser available — and the setup server stays running in the background.
            </div>`
          : ""
      }
      <div class="snap-options ${sc.enabled ? "" : "hidden"}">
        <label class="toggle-inline">
          <input type="checkbox" id="chkSnapFirefox" ${sc.install_deb_firefox_first ? "checked" : ""} />
          <span>Install native .deb Firefox before removing Snap (recommended)</span>
        </label>
        <label class="toggle-inline">
          <input type="checkbox" id="chkSnapBackup" ${sc.backup_user_data ? "checked" : ""} />
          <span>Back up existing <code>~/snap</code> folders to <code>/shared/snap_backup_*</code> before deletion</span>
        </label>
        <label class="toggle-inline">
          <input type="checkbox" id="chkSnapDeleteUser" ${sc.delete_user_data ? "checked" : ""} />
          <span>Delete all <code>~/snap</code> and <code>/root/snap</code> folders for a completely clean system</span>
        </label>
      </div>
    `;

    $("chkSnapEnable")?.addEventListener("change", (e) => {
      appState.snapCleanup.enabled = e.target.checked;
      renderSnapSection();
      updateCounters();
    });
    $("chkSnapFirefox")?.addEventListener("change", (e) => {
      appState.snapCleanup.install_deb_firefox_first = e.target.checked;
    });
    $("chkSnapBackup")?.addEventListener("change", (e) => {
      appState.snapCleanup.backup_user_data = e.target.checked;
    });
    $("chkSnapDeleteUser")?.addEventListener("change", (e) => {
      appState.snapCleanup.delete_user_data = e.target.checked;
    });
  };

  const renderCatalog = () => {
    const query = ($("searchApps").value || "").trim().toLowerCase();
    const hideInstalled = $("chkHideInstalled").checked;
    const container = $("catalogContainer");
    const items = appState.data.catalog;

    document.querySelectorAll(".chip-preset").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.preset === appState.activePreset);
    });

    const htmlParts = [];
    for (const meta of CATEGORY_META) {
      const catItems = items.filter((i) => i.category === meta.key);
      if (!catItems.length) continue;

      const installedCount = catItems.filter((i) => i.installed).length;
      const visible = catItems.filter((i) => {
        if (hideInstalled && i.installed) return false;
        if (!query) return true;
        return (
          i.name.toLowerCase().includes(query) ||
          i.description.toLowerCase().includes(query) ||
          i.id.toLowerCase().includes(query)
        );
      });

      const cardsHtml = visible
        .map((i) => {
          const checked = appState.selectedIds.has(i.id);
          return `
            <div class="app-card ${checked ? "selected" : ""}" data-id="${esc(i.id)}">
              <input type="checkbox" ${checked ? "checked" : ""} aria-label="${esc(i.name)}" />
              <div class="app-card-body">
                <div class="app-card-top">
                  <span class="app-name">${esc(i.name)}</span>
                </div>
                <div class="app-desc">${esc(i.description)}</div>
                <div class="app-meta">
                  ${
                    i.installed
                      ? `<span class="pill pill-green">✓ ${esc(i.status_detail || "Installed")}</span>`
                      : `<span class="pill pill-muted">${esc(i.status_detail || "Not installed")}</span>`
                  }
                  ${i.recommended ? `<span class="pill pill-accent">Recommended</span>` : ""}
                  ${i.est_mb > 0 ? `<span class="pill pill-muted">~${formatMB(i.est_mb)}</span>` : ""}
                  ${i.reboot_hint ? `<span class="pill pill-amber">Reboot advised</span>` : ""}
                </div>
              </div>
            </div>`;
        })
        .join("");

      htmlParts.push(`
        <section class="cat-section">
          <div class="cat-header">
            <div class="cat-title-wrap">
              <h3 class="cat-title">${meta.icon} ${esc(meta.title)}</h3>
              <span class="cat-count">${installedCount} / ${catItems.length} detected</span>
            </div>
            <div class="cat-actions">
              <button class="btn btn-ghost btn-sm" data-cat-action="recommended" data-cat="${meta.key}">Recommended</button>
              <button class="btn btn-ghost btn-sm" data-cat-action="all" data-cat="${meta.key}">All</button>
              <button class="btn btn-ghost btn-sm" data-cat-action="none" data-cat="${meta.key}">None</button>
            </div>
          </div>
          <div class="cat-grid">
            ${cardsHtml || `<div class="muted" style="padding:8px 2px;">No matching items in this category.</div>`}
          </div>
        </section>`);
    }

    container.innerHTML = htmlParts.join("");

    container.querySelectorAll(".app-card").forEach((card) => {
      card.addEventListener("click", (e) => {
        const id = card.dataset.id;
        const cb = card.querySelector('input[type="checkbox"]');
        if (e.target !== cb) cb.checked = !cb.checked;
        if (cb.checked) appState.selectedIds.add(id);
        else appState.selectedIds.delete(id);
        card.classList.toggle("selected", cb.checked);
        appState.activePreset = "custom";
        updateCounters();
      });
    });

    container.querySelectorAll("[data-cat-action]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cat = btn.dataset.cat;
        const act = btn.dataset.catAction;
        for (const item of items) {
          if (item.category !== cat) continue;
          if (act === "all") appState.selectedIds.add(item.id);
          else if (act === "none") appState.selectedIds.delete(item.id);
          else if (act === "recommended") {
            if (item.recommended && !item.installed) appState.selectedIds.add(item.id);
            else appState.selectedIds.delete(item.id);
          }
        }
        appState.activePreset = "custom";
        renderCatalog();
        updateCounters();
      });
    });
  };

  const renderUsers = () => {
    const users = appState.data.users || [];
    const tasks = appState.data.user_tasks || [];
    const container = $("usersContainer");

    if (!users.length) {
      container.innerHTML = `<div class="card muted">No local user accounts detected. Create a standard user above.</div>`;
      return;
    }

    container.innerHTML = users
      .map((u) => {
        const cfg = appState.userConfigs[u.username] || { tasks: [], wallpaper_path: "" };
        const tasksHtml = tasks
          .map((t) => {
            const checked = cfg.tasks.includes(t.id);
            return `
              <div>
                <label class="user-task-row">
                  <input type="checkbox" data-user="${esc(u.username)}" data-task="${esc(t.id)}" ${checked ? "checked" : ""} />
                  <div>
                    <div style="font-weight:600;">${esc(t.name)}</div>
                    <div class="muted" style="font-size:12px;">${esc(t.description)}</div>
                  </div>
                </label>
                ${
                  t.requires_value && checked
                    ? `<input type="text" class="wallpaper-input" data-wallpaper-user="${esc(u.username)}" placeholder="${esc(t.placeholder || "")}" value="${esc(cfg.wallpaper_path || "")}" />`
                    : ""
                }
              </div>`;
          })
          .join("");

        return `
          <div class="user-card">
            <div class="user-card-top">
              <div class="user-identity">
                <div class="user-avatar">${esc(u.username.charAt(0).toUpperCase())}</div>
                <div>
                  <div style="font-weight:700; font-size:14.5px;">${esc(u.username)} ${u.is_current ? '<span class="pill pill-accent">Current</span>' : ""}</div>
                  <div style="display:flex; gap:6px; margin-top:3px; flex-wrap:wrap;">
                    <span class="pill ${u.is_admin ? "pill-amber" : "pill-green"}">${u.is_admin ? "Admin" : "Standard User"}</span>
                    <span class="pill pill-muted">${esc(u.execution_mode === "First Login" ? "Runs on First Login" : "Runs Immediately")}</span>
                  </div>
                </div>
              </div>
              <button class="btn btn-danger btn-sm" data-delete-user="${esc(u.username)}" ${u.protected ? "disabled title='Protected or active admin account'" : ""}>
                Delete
              </button>
            </div>
            <div class="user-tasks-list">${tasksHtml}</div>
          </div>`;
      })
      .join("");

    container.querySelectorAll('input[type="checkbox"][data-user]').forEach((cb) => {
      cb.addEventListener("change", () => {
        const uname = cb.dataset.user;
        const tid = cb.dataset.task;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { tasks: [], wallpaper_path: "" };
        const arr = appState.userConfigs[uname].tasks;
        if (cb.checked && !arr.includes(tid)) arr.push(tid);
        if (!cb.checked) appState.userConfigs[uname].tasks = arr.filter((x) => x !== tid);
        renderUsers();
        updateCounters();
      });
    });

    container.querySelectorAll("[data-wallpaper-user]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const uname = inp.dataset.wallpaperUser;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { tasks: [], wallpaper_path: "" };
        appState.userConfigs[uname].wallpaper_path = inp.value;
      });
    });

    container.querySelectorAll("[data-delete-user]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.deleteUser;
        if (!confirm(`Permanently delete user "${uname}" and their home folder/profile?`)) return;
        btn.disabled = true;
        btn.textContent = "Deleting…";
        try {
          const res = await api("/api/users/delete", "POST", { username: uname });
          appState.data.users = res.users;
          delete appState.userConfigs[uname];
          renderUsers();
          updateCounters();
          toast(`Deleted user "${uname}"`);
        } catch (err) {
          toast(`Delete failed: ${err.message}`, "err");
          btn.disabled = false;
          btn.textContent = "Delete";
        }
      });
    });
  };

  const refreshPlan = async () => {
    if (appState.job.running) {
      renderPlanAndJob();
      return;
    }
    try {
      const res = await api("/api/plan", "POST", buildPayload());
      appState.planSteps = res.steps || [];
      renderPlanAndJob();
      updateCounters();
    } catch (err) {
      toast(`Failed to build plan: ${err.message}`, "err");
    }
  };

  const renderPlanAndJob = () => {
    const running = appState.job.running;
    const hasJobSteps = appState.job.steps && appState.job.steps.length > 0;
    const list = running || hasJobSteps ? appState.job.steps : appState.planSteps;
    const isLive = running || hasJobSteps;

    $("btnStartRun").disabled = running || appState.planSteps.length === 0;
    $("btnCancelRun").classList.toggle("hidden", !running);
    $("btnDownloadLog").classList.toggle("hidden", appState.logs.length === 0);

    const failedCount = (appState.job.steps || []).filter((s) => s.status === "failed" || s.status === "cancelled").length;
    $("btnRetryFailed").classList.toggle("hidden", running || failedCount === 0);

    $("consoleDot").classList.toggle("live", running);

    if (isLive) {
      const done = list.filter((s) => s.status === "done").length;
      const finished = list.filter((s) => ["done", "failed", "cancelled"].includes(s.status)).length;
      const pct = list.length ? Math.round((finished / list.length) * 100) : 0;
      $("progressWrap").classList.remove("hidden");
      $("progressText").textContent = `${done} succeeded, ${failedCount} failed (${finished} / ${list.length} processed)`;
      $("progressPct").textContent = `${pct}%`;
      $("progressFill").style.width = `${pct}%`;
      $("runTitle").textContent = running ? "Setup Running…" : "Setup Completed";

      const needsReboot = !running && list.some((s) => s.status === "done" && s.reboot_hint);
      $("rebootBanner").classList.toggle("hidden", !needsReboot);
    } else {
      $("progressWrap").classList.add("hidden");
      $("rebootBanner").classList.add("hidden");
      $("runTitle").textContent = `Execution Plan Preview (${list.length} step${list.length === 1 ? "" : "s"})`;
    }

    const icons = {
      queued: "○",
      running: '<span class="spinning">◌</span>',
      done: "✅",
      failed: "❌",
      cancelled: "⊘",
    };

    if (!list.length) {
      $("planList").innerHTML = `<div class="card muted">Nothing selected yet. Go back to Step 1 or Step 2 to select apps, settings, or user tasks.</div>`;
      return;
    }

    $("planList").innerHTML = list
      .map((s, idx) => {
        const st = s.status || "queued";
        const dur = s.duration_s != null ? `${s.duration_s}s` : "";
        return `
          <div class="plan-item ${st}">
            <div class="plan-row">
              <div class="plan-left">
                <span class="plan-status-icon">${icons[st] || "○"}</span>
                <strong>${idx + 1}. ${esc(s.title)}</strong>
              </div>
              <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                <span class="pill pill-muted">${esc(s.target || "System")}</span>
                <span class="pill ${s.mode === "First Login" ? "pill-amber" : "pill-accent"}">${esc(s.mode || "Immediate")}</span>
                ${dur ? `<span class="pill pill-muted">${dur}</span>` : ""}
                ${s.exit_code != null && s.exit_code !== 0 ? `<span class="pill pill-red">exit ${s.exit_code}</span>` : ""}
              </div>
            </div>
            ${appState.showCommands && s.command_preview ? `<div class="plan-cmd">${esc(s.command_preview)}</div>` : ""}
          </div>`;
      })
      .join("");
  };

  const renderPowerControls = () => {
    document.querySelectorAll(".seg-btn[data-power]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.power === appState.postAction);
    });
    $("chkPowerOnlyOnSuccess").checked = Boolean(appState.powerOnlyOnSuccess);

    const banner = $("powerCountdownBanner");
    const cd = appState.powerCountdown;
    if (cd && cd.seconds_left >= 0) {
      const label = cd.action === "shutdown" ? "Shutting down computer" : "Putting computer into standby (sleep)";
      $("powerCountdownText").textContent =
        cd.seconds_left > 0 ? `⚡ ${label} in ${cd.seconds_left}s…` : `⚡ ${label} now…`;
      const logName = appState.job?.current_log_file || appState.logsDir;
      $("powerCountdownSub").textContent = logName
        ? `Complete run log saved to: ${logName}`
        : "Complete run log has been flushed to disk.";
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  };

  const renderSavedLogs = () => {
    const list = appState.savedLogs || [];
    $("badgeSavedLogs").textContent = String(list.length);
    if (appState.logsDir) {
      $("logsDirPath").textContent = appState.logsDir;
    }

    const container = $("savedLogsList");
    if (!list.length) {
      container.innerHTML = `<div class="muted">No saved run logs yet. A log file is automatically created each time you run setup.</div>`;
      return;
    }

    container.innerHTML = list
      .map((item) => {
        const isViewing = appState.viewingSavedLog?.filename === item.filename;
        return `
          <div class="saved-log-row ${isViewing ? "viewing" : ""}">
            <div class="saved-log-meta">
              <div class="saved-log-name">${esc(item.filename)}</div>
              <div class="muted" style="font-size:12px;">
                ${esc(item.modified)} · ${esc(item.size_human)} · ${esc(item.summary)}
              </div>
            </div>
            <div class="saved-log-actions">
              <button class="btn btn-ghost btn-sm" data-view-log="${esc(item.filename)}">${isViewing ? "Viewing" : "View"}</button>
              <button class="btn btn-ghost btn-sm" data-dl-log="${esc(item.filename)}">Download</button>
            </div>
          </div>`;
      })
      .join("");

    container.querySelectorAll("[data-view-log]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const fname = btn.dataset.viewLog;
        try {
          const res = await fetch(`/api/logs/${encodeURIComponent(fname)}`, {
            headers: { "X-CrossOS-Token": TOKEN },
          });
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const text = await res.text();
          appState.viewingSavedLog = { filename: fname, lines: text.split(/\r?\n/) };
          renderLogs();
          renderSavedLogs();
          $("consoleBody").scrollIntoView({ behavior: "smooth", block: "center" });
        } catch (err) {
          toast(`Failed to load log: ${err.message}`, "err");
        }
      });
    });

    container.querySelectorAll("[data-dl-log]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const fname = btn.dataset.dlLog;
        window.location.href = `/api/logs/${encodeURIComponent(fname)}?download=1&token=${encodeURIComponent(TOKEN)}`;
      });
    });
  };

  const refreshSavedLogs = async () => {
    try {
      const res = await api("/api/logs");
      appState.savedLogs = res.logs || [];
      appState.logsDir = res.logs_dir || appState.logsDir;
      renderSavedLogs();
    } catch (err) {
      toast(`Failed to refresh logs: ${err.message}`, "err");
    }
  };

  const renderLogs = () => {
    const filter = ($("logFilter").value || "").trim().toLowerCase();
    const viewing = appState.viewingSavedLog;
    const sourceLines = viewing ? viewing.lines : appState.logs;
    const lines = filter ? sourceLines.filter((l) => l.toLowerCase().includes(filter)) : sourceLines;
    const body = $("consoleBody");

    $("consoleHeading").textContent = viewing ? `Saved Log: ${viewing.filename}` : "Live Output Console";
    $("btnBackToLive").classList.toggle("hidden", !viewing);

    const logPill = $("activeLogFilePill");
    if (!viewing && appState.job?.current_log_name) {
      logPill.textContent = `Saved: ${appState.job.current_log_name}`;
      logPill.title = appState.job.current_log_file || "";
      logPill.classList.remove("hidden");
    } else {
      logPill.classList.add("hidden");
    }

    body.textContent = lines.length ? lines.join("\n") : 'Ready. Click "Start Setup" to begin.';
    $("logCount").textContent = `(${sourceLines.length} lines)`;
    if (!viewing && $("chkAutoScroll").checked) {
      body.scrollTop = body.scrollHeight;
    }
    $("btnDownloadLog").classList.toggle("hidden", appState.logs.length === 0 && !appState.job?.current_log_name);
  };

  const updateCounters = () => {
    if (!appState.data) return;
    const items = appState.data.catalog;
    const selCount = appState.selectedIds.size + (appState.snapCleanup.enabled ? 1 : 0);
    let estMb = 0;
    for (const i of items) {
      if (appState.selectedIds.has(i.id)) estMb += i.est_mb || 0;
    }
    const userTaskUsers = Object.values(appState.userConfigs).filter((c) => (c.tasks || []).length > 0).length;

    $("badgeApps").textContent = String(selCount);
    $("badgeUsers").textContent = String(userTaskUsers);
    $("badgePlan").textContent = String(selCount + userTaskUsers);

    $("bottomSummary").textContent = `${selCount} system item${selCount === 1 ? "" : "s"} · ${userTaskUsers} user config${userTaskUsers === 1 ? "" : "s"} · ~${formatMB(estMb)}`;

    $("btnPrevStep").classList.toggle("hidden", appState.step === 1);
    const nextBtn = $("btnNextStep");
    if (appState.step === 1) {
      nextBtn.textContent = "Next: Users →";
      nextBtn.classList.remove("hidden");
    } else if (appState.step === 2) {
      nextBtn.textContent = "Review & Run →";
      nextBtn.classList.remove("hidden");
    } else {
      nextBtn.classList.add("hidden");
    }
  };

  const setStep = (stepNum) => {
    appState.step = stepNum;
    document.querySelectorAll(".step-tab").forEach((t) => {
      t.classList.toggle("active", Number(t.dataset.step) === stepNum);
    });
    document.querySelectorAll(".step-panel").forEach((p, idx) => {
      p.classList.toggle("active", idx + 1 === stepNum);
    });
    if (stepNum === 3) {
      refreshPlan();
    }
    updateCounters();
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const renderAll = () => {
    renderSystemHeader();
    renderSnapSection();
    renderCatalog();
    renderUsers();
    renderPowerControls();
    renderSavedLogs();
    updateCounters();
  };

  // --- SSE Connection ---
  const connectSSE = () => {
    if (appState.sse) appState.sse.close();
    const es = new EventSource(`/api/events?token=${encodeURIComponent(TOKEN)}`);
    appState.sse = es;

    es.addEventListener("init", (e) => {
      const payload = JSON.parse(e.data);
      appState.job = payload.job || { running: false, steps: [] };
      if (appState.job.post_action) appState.postAction = appState.job.post_action;
      if (appState.job.power_only_on_success != null) appState.powerOnlyOnSuccess = Boolean(appState.job.power_only_on_success);
      appState.powerCountdown = appState.job.power_countdown || null;
      if (payload.logs && payload.logs.length) {
        appState.logs = payload.logs;
        renderLogs();
      }
      renderPowerControls();
      renderPlanAndJob();
    });

    es.addEventListener("run_started", (e) => {
      appState.job = JSON.parse(e.data);
      appState.viewingSavedLog = null;
      appState.powerCountdown = null;
      appState.logs = [];
      renderPowerControls();
      renderLogs();
      renderPlanAndJob();
      refreshSavedLogs();
    });

    es.addEventListener("step_update", (e) => {
      const { index, step } = JSON.parse(e.data);
      if (appState.job.steps && appState.job.steps[index]) {
        appState.job.steps[index] = step;
        renderPlanAndJob();
      }
    });

    es.addEventListener("log", (e) => {
      const { line } = JSON.parse(e.data);
      appState.logs.push(line);
      if (appState.logs.length > 5000) appState.logs.shift();
      if (!appState.viewingSavedLog) renderLogs();
    });

    es.addEventListener("power_config", (e) => {
      const cfg = JSON.parse(e.data);
      appState.postAction = cfg.post_action || "none";
      appState.powerOnlyOnSuccess = Boolean(cfg.power_only_on_success);
      renderPowerControls();
    });

    es.addEventListener("power_countdown", (e) => {
      appState.powerCountdown = JSON.parse(e.data);
      renderPowerControls();
    });

    es.addEventListener("power_cancelled", (e) => {
      const data = JSON.parse(e.data);
      appState.powerCountdown = null;
      renderPowerControls();
      toast(data.message || "Power action cancelled");
    });

    es.addEventListener("run_finished", async (e) => {
      appState.job = JSON.parse(e.data);
      renderPlanAndJob();
      renderLogs();
      await refreshSavedLogs();
      toast("Setup finished — log saved to disk");
      await doRescan(true);
    });
  };

  // --- Actions ---
  const doRescan = async (preserveSelections = true) => {
    $("rescanIcon").classList.add("spinning");
    $("btnRescan").disabled = true;
    try {
      const snap = await api("/api/scan", "POST", {});
      appState.data = snap;
      syncUserConfigDefaults(snap.users || [], snap.user_tasks || []);
      if (!preserveSelections) {
        applyPreset("recommended", true);
      } else {
        renderAll();
      }
      if (appState.step === 3 && !appState.job.running) {
        await refreshPlan();
      }
      toast("System scan complete");
    } catch (err) {
      toast(`Scan failed: ${err.message}`, "err");
    } finally {
      $("rescanIcon").classList.remove("spinning");
      $("btnRescan").disabled = false;
    }
  };

  const bindEvents = () => {
    $("btnTheme").addEventListener("click", toggleTheme);
    $("btnRescan").addEventListener("click", () => doRescan(true));
    $("btnPostRescan").addEventListener("click", () => doRescan(true));

    document.querySelectorAll(".step-tab").forEach((tab) => {
      tab.addEventListener("click", () => setStep(Number(tab.dataset.step)));
    });
    $("btnPrevStep").addEventListener("click", () => setStep(Math.max(1, appState.step - 1)));
    $("btnNextStep").addEventListener("click", () => setStep(Math.min(3, appState.step + 1)));

    document.querySelectorAll(".chip-preset").forEach((btn) => {
      btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
    });

    $("searchApps").addEventListener("input", renderCatalog);
    $("chkHideInstalled").addEventListener("change", renderCatalog);
    $("logFilter").addEventListener("input", renderLogs);

    $("btnToggleCommands").addEventListener("click", () => {
      appState.showCommands = !appState.showCommands;
      $("btnToggleCommands").textContent = appState.showCommands ? "Hide Commands" : "Show Commands";
      renderPlanAndJob();
    });

    $("btnStartRun").addEventListener("click", async () => {
      appState.job = { running: false, steps: [] };
      try {
        const res = await api("/api/run", "POST", buildPayload());
        appState.job = res.job;
        renderPlanAndJob();
        toast("Setup started");
      } catch (err) {
        toast(`Could not start: ${err.message}`, "err");
      }
    });

    $("btnRetryFailed").addEventListener("click", async () => {
      try {
        const res = await api("/api/retry-failed", "POST", {
          post_action: appState.postAction,
          power_only_on_success: appState.powerOnlyOnSuccess,
        });
        appState.job = res.job;
        renderPlanAndJob();
        toast("Retrying failed steps");
      } catch (err) {
        toast(`Retry failed: ${err.message}`, "err");
      }
    });

    // Post-run power action controls (sync immediately even while running)
    const syncPowerConfig = async () => {
      try {
        await api("/api/power/config", "POST", {
          post_action: appState.postAction,
          power_only_on_success: appState.powerOnlyOnSuccess,
        });
      } catch (err) {
        toast(`Failed to update power action: ${err.message}`, "err");
      }
    };

    document.querySelectorAll(".seg-btn[data-power]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        appState.postAction = btn.dataset.power;
        renderPowerControls();
        await syncPowerConfig();
      });
    });

    $("chkPowerOnlyOnSuccess").addEventListener("change", async (e) => {
      appState.powerOnlyOnSuccess = e.target.checked;
      await syncPowerConfig();
    });

    $("btnCancelPower").addEventListener("click", async () => {
      await api("/api/power/cancel", "POST", {});
    });

    $("btnBackToLive").addEventListener("click", () => {
      appState.viewingSavedLog = null;
      renderLogs();
      renderSavedLogs();
    });

    $("btnRefreshLogs").addEventListener("click", refreshSavedLogs);

    $("btnOpenLogs").addEventListener("click", () => {
      setStep(3);
      setTimeout(() => $("savedLogsSection")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
    });

    $("btnCancelRun").addEventListener("click", async () => {
      await api("/api/cancel", "POST", {});
      toast("Cancellation requested", "err");
    });

    $("btnDownloadLog").addEventListener("click", () => {
      window.location.href = `/api/log?token=${encodeURIComponent(TOKEN)}`;
    });

    // Export / Import JSON profile
    $("btnExportJson").addEventListener("click", () => {
      const profile = {
        crossos_profile_version: 1,
        os: appState.data?.system?.os,
        exported_at: new Date().toISOString(),
        selected_ids: Array.from(appState.selectedIds),
        snap_cleanup: appState.snapCleanup,
        user_configs: appState.userConfigs,
        post_action: appState.postAction,
        power_only_on_success: appState.powerOnlyOnSuccess,
      };
      const blob = new Blob([JSON.stringify(profile, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `crossos-profile-${profile.os || "setup"}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
      toast("Exported setup profile JSON");
    });

    $("btnImportJson").addEventListener("click", () => $("fileImportJson").click());
    $("fileImportJson").addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        const validIds = new Set((appState.data?.catalog || []).map((i) => i.id));
        appState.selectedIds = new Set((parsed.selected_ids || []).filter((id) => validIds.has(id)));
        if (parsed.snap_cleanup) Object.assign(appState.snapCleanup, parsed.snap_cleanup);
        if (parsed.user_configs) Object.assign(appState.userConfigs, parsed.user_configs);
        if (["none", "standby", "shutdown"].includes(parsed.post_action)) appState.postAction = parsed.post_action;
        if (typeof parsed.power_only_on_success === "boolean") appState.powerOnlyOnSuccess = parsed.power_only_on_success;
        appState.activePreset = "custom";
        renderAll();
        toast("Imported setup profile JSON");
      } catch (err) {
        toast(`Invalid profile JSON: ${err.message}`, "err");
      } finally {
        e.target.value = "";
      }
    });

    // Create User Form
    $("createUserForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const uname = $("newUsername").value.trim();
      const pass = $("newPassword").value;
      const conf = $("newPasswordConfirm").value;
      const msgEl = $("createUserMsg");

      if (pass !== conf) {
        msgEl.className = "form-msg err";
        msgEl.textContent = "Passwords do not match.";
        return;
      }

      const btn = $("btnCreateUser");
      btn.disabled = true;
      btn.textContent = "Creating…";
      msgEl.className = "form-msg hidden";

      try {
        const res = await api("/api/users/create", "POST", { username: uname, password: pass });
        appState.data.users = res.users;
        syncUserConfigDefaults(res.users, appState.data.user_tasks || []);
        renderUsers();
        updateCounters();
        $("newUsername").value = "";
        $("newPassword").value = "";
        $("newPasswordConfirm").value = "";
        msgEl.className = "form-msg ok";
        msgEl.textContent = `User "${uname}" created successfully.`;
        toast(`Created user "${uname}"`);
      } catch (err) {
        msgEl.className = "form-msg err";
        msgEl.textContent = err.message;
        toast(`Create user failed: ${err.message}`, "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "+ Create User";
      }
    });
  };

  // --- Boot ---
  const boot = async () => {
    initTheme();
    bindEvents();
    try {
      const snap = await api("/api/state");
      appState.data = snap;
      appState.job = snap.job || { running: false, steps: [] };
      appState.savedLogs = snap.saved_logs || [];
      appState.logsDir = snap.logs_dir || "";
      if (appState.job.post_action) appState.postAction = appState.job.post_action;
      if (appState.job.power_only_on_success != null) appState.powerOnlyOnSuccess = Boolean(appState.job.power_only_on_success);
      appState.powerCountdown = appState.job.power_countdown || null;
      syncUserConfigDefaults(snap.users || [], snap.user_tasks || []);
      applyPreset("recommended", true);
      connectSSE();
    } catch (err) {
      $("osSummary").textContent = "Failed to connect to local server";
      toast(`Connection error: ${err.message}. Open the tokenized URL printed in your terminal.`, "err");
    }
  };

  boot();
})();
