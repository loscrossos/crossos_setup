(() => {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const TOKEN = params.get("token") || sessionStorage.getItem("crossos_token") || "";
  if (TOKEN) {
    sessionStorage.setItem("crossos_token", TOKEN);
  }

  // Masked secret inputs (type="text" + -webkit-text-security / Firefox JS mask)
  // prevents Chrome, Safari, Edge, Firefox & password-manager extensions from ever offering to save OS passwords.
  const NATIVE_TEXT_SECURITY = Boolean(
    typeof window !== "undefined" && window.CSS && CSS.supports && CSS.supports("-webkit-text-security", "disc")
  );

  const getSecretValue = (el) => {
    if (!el) return "";
    return NATIVE_TEXT_SECURITY ? (el.value || "") : (el._secretVal ?? "");
  };

  const clearSecretValue = (el) => {
    if (!el) return;
    el.value = "";
    el._secretVal = "";
  };

  const initSecretInputs = (root = document) => {
    root.querySelectorAll("input.secret-input").forEach((el) => {
      if (el._secretInit) return;
      el._secretInit = true;
      el._secretVal = "";
      el.addEventListener("copy", (e) => e.preventDefault());
      el.addEventListener("cut", (e) => e.preventDefault());
      if (NATIVE_TEXT_SECURITY) return;

      const applyEdit = (start, end, inserted) => {
        const cur = el._secretVal || "";
        const s = Math.max(0, Math.min(start, cur.length));
        const e = Math.max(s, Math.min(end, cur.length));
        el._secretVal = cur.slice(0, s) + inserted + cur.slice(e);
        el.value = "•".repeat(el._secretVal.length);
        const pos = s + inserted.length;
        try { el.setSelectionRange(pos, pos); } catch {}
      };

      el.addEventListener("paste", (e) => {
        e.preventDefault();
        const text = (e.clipboardData || window.clipboardData)?.getData("text") || "";
        applyEdit(el.selectionStart ?? el._secretVal.length, el.selectionEnd ?? el._secretVal.length, text);
      });

      el.addEventListener("beforeinput", (e) => {
        const s = el.selectionStart ?? el._secretVal.length;
        const end = el.selectionEnd ?? el._secretVal.length;
        if (e.inputType === "insertText" || e.inputType === "insertReplacementText") {
          e.preventDefault();
          applyEdit(s, end, e.data || "");
        } else if (e.inputType === "deleteContentBackward") {
          e.preventDefault();
          if (s !== end) applyEdit(s, end, "");
          else if (s > 0) applyEdit(s - 1, s, "");
        } else if (e.inputType === "deleteContentForward") {
          e.preventDefault();
          if (s !== end) applyEdit(s, end, "");
          else if (s < el._secretVal.length) applyEdit(s, s + 1, "");
        } else if (e.inputType === "deleteContent" || e.inputType === "deleteByCut" || e.inputType === "deleteByDrag") {
          e.preventDefault();
          applyEdit(s, end, "");
        } else if (e.inputType === "insertFromPaste") {
          e.preventDefault();
        }
      });

      el.addEventListener("input", () => {
        const shown = el.value || "";
        if (shown === "•".repeat(el._secretVal.length)) return;
        const nonBullets = shown.replace(/•/g, "");
        if (shown.length === 0) {
          el._secretVal = "";
        } else if (nonBullets.length) {
          el._secretVal += nonBullets;
        } else if (shown.length < el._secretVal.length) {
          el._secretVal = el._secretVal.slice(0, shown.length);
        }
        el.value = "•".repeat(el._secretVal.length);
      });
    });
  };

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
    pinnedIds: new Set(),
    dockConfig: {
      enabled: false,
      add_terminal: true,
      remove_items: new Set(),
      add_paths: new Set(),
      replace_defaults: false,
      search: "",
    },
    terminalDefaultDir: "",
    sharedWritableDir: "",
    sharedWritableDirEnabled: false,
    snapCleanup: {
      enabled: false,
      install_deb_firefox_first: true,
      backup_user_data: true,
      delete_user_data: true,
    },
    applySystemTweaks: true,
    systemTweaks: {}, // tweak_id -> bool
    userConfigs: {}, // username -> { display_name, tasks: [...], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} }
    importedMissingUsers: [], // blueprints from imported JSON for accounts not created on this PC yet
    expandedUsers: new Set(), // user cards expanded (all collapsed by default)
    openUserDrawer: {}, // username -> "rename" | "password" | null
    sshKeyCache: {}, // username -> { exists, public_key, profile_missing }
    wpPickerTargetUser: null,
    wpPickerMode: "wallpaper", // "wallpaper" | "avatar"
    showCommands: false,
    planSteps: [],
    job: { running: false, steps: [] },
    logs: [],
    savedLogs: [],
    logsDir: "",
    updateInfo: { checked: false, available: false },
    viewingSavedLog: null, // { filename, lines }
    postAction: "none",
    powerOnlyOnSuccess: false,
    powerCountdown: null,
    completionDismissed: false,
    completionTimerId: null,
    immediateFeedback: null, // { kind: "ok" | "err", text: string }
    lastQueueCount: null,
    viewingFinishedRun: false,
    profileName: "Default Profile",
    cartIds: new Set(), // step IDs queued in the Shopping Cart (distinct from saved desired profile!)
    profileDiff: null, // live diff between saved profile and actual machine state
    diffBannerDismissed: false,
    diffDetailsOpen: false,
    profileSaveTimer: null,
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

  const hasActiveDockOps = () => {
    const dc = appState.dockConfig;
    const anyOp =
      dc.add_terminal ||
      appState.pinnedIds.size > 0 ||
      dc.remove_items.size > 0 ||
      dc.add_paths.size > 0 ||
      dc.replace_defaults;
    return Boolean(dc.enabled && anyOp);
  };

  const osStepPrefix = () => {
    const osKey = appState.data?.system?.os || "linux";
    return osKey === "windows" ? "win" : (osKey === "macos" ? "mac" : "lin");
  };

  const userStepId = (uname, suffix) => `user_${osStepPrefix()}_${uname}_${suffix}`;

  const buildProfilePayload = () => {
    const usersDict = {};
    for (const u of appState.data?.users || []) {
      const cfg = appState.userConfigs[u.username] || {};
      usersDict[u.username] = {
        username: u.username,
        display_name: u.display_name || cfg.display_name || u.username,
        is_admin: Boolean(u.is_admin),
        tasks: Array.isArray(cfg.tasks) ? [...cfg.tasks] : [],
        privacy_options: Array.isArray(cfg.privacy_options) ? [...cfg.privacy_options] : [],
        avatar_path: (cfg.avatar_path || "").trim(),
        wallpaper_path: (cfg.wallpaper_path || "").trim(),
        git_name: (cfg.git_name || "").trim(),
        git_email: (cfg.git_email || "").trim(),
        tweak_overrides: { ...(cfg.tweak_overrides || {}) },
      };
    }
    for (const bp of appState.importedMissingUsers || []) {
      if (bp && bp.username && !usersDict[bp.username]) {
        usersDict[bp.username] = {
          username: bp.username,
          display_name: bp.display_name || bp.username,
          is_admin: Boolean(bp.is_admin),
          tasks: Array.isArray(bp.tasks) ? [...bp.tasks] : [],
          privacy_options: Array.isArray(bp.privacy_options) ? [...bp.privacy_options] : [],
          avatar_path: (bp.avatar_path || "").trim(),
          wallpaper_path: (bp.wallpaper_path || "").trim(),
          git_name: (bp.git_name || "").trim(),
          git_email: (bp.git_email || "").trim(),
          tweak_overrides: { ...(bp.tweak_overrides || {}) },
        };
      }
    }
    return {
      crossos_profile_version: 4,
      name: (appState.profileName || "Default Profile").trim() || "Default Profile",
      os: appState.data?.system?.os,
      selected_ids: Array.from(appState.selectedIds),
      pinned_ids: Array.from(appState.pinnedIds),
      dock_config: {
        enabled: Boolean(appState.dockConfig.enabled),
        add_terminal: Boolean(appState.dockConfig.add_terminal),
        remove_items: Array.from(appState.dockConfig.remove_items),
        add_catalog_ids: Array.from(appState.pinnedIds),
        add_paths: Array.from(appState.dockConfig.add_paths),
        replace_defaults: Boolean(appState.dockConfig.replace_defaults),
      },
      terminal_default_dir: (appState.terminalDefaultDir || "").trim(),
      shared_writable_dir: appState.sharedWritableDirEnabled ? (appState.sharedWritableDir || "").trim() : "",
      snap_cleanup: { ...appState.snapCleanup },
      apply_system_tweaks: Boolean(appState.applySystemTweaks),
      system_tweaks: { ...appState.systemTweaks },
      users: usersDict,
      post_action: appState.postAction,
      power_only_on_success: Boolean(appState.powerOnlyOnSuccess),
    };
  };

  const buildPayload = () => ({
    ...buildProfilePayload(),
    user_configs: appState.userConfigs,
    cart_step_ids: Array.from(appState.cartIds),
  });

  const pruneCartAgainstDiff = (diff, removeApplied = false) => {
    if (!diff || !diff.step_statuses) return;
    const validStatuses = diff.step_statuses;
    for (const cid of Array.from(appState.cartIds)) {
      const st = validStatuses[cid];
      if (!st || (removeApplied && st.status === "applied")) {
        appState.cartIds.delete(cid);
      }
    }
  };

  const saveProfileNow = async () => {
    if (!appState.data) return null;
    if (appState.profileSaveTimer) {
      clearTimeout(appState.profileSaveTimer);
      appState.profileSaveTimer = null;
    }
    const pill = $("profileSavePill");
    if (pill) {
      pill.textContent = "Saving…";
      pill.classList.remove("hidden", "pill-green");
      pill.classList.add("pill-muted");
    }
    try {
      const res = await api("/api/profile", "POST", buildProfilePayload());
      if (res.profile) appState.data.profile = res.profile;
      appState.data.profile_exists = true;
      if (res.profile_diff) {
        appState.profileDiff = res.profile_diff;
        pruneCartAgainstDiff(res.profile_diff);
      }
      if (pill) {
        pill.textContent = "✓ Saved";
        pill.classList.remove("hidden", "pill-muted");
        pill.classList.add("pill-green");
      }
      renderProfileDiffBanner();
      renderSystemTweaks();
      renderDockConfig();
      renderCatalog();
      updateCounters();
      if (appState.step === 3 && !appState.job.running && !appState.viewingFinishedRun) {
        refreshPlan();
      }
      return res;
    } catch (err) {
      if (pill) {
        pill.textContent = "Save failed";
        pill.classList.remove("hidden", "pill-green");
        pill.classList.add("pill-red");
      }
      return null;
    }
  };

  const scheduleProfileSave = () => {
    if (!appState.data) return;
    if (appState.profileSaveTimer) clearTimeout(appState.profileSaveTimer);
    appState.profileSaveTimer = setTimeout(() => {
      appState.profileSaveTimer = null;
      saveProfileNow();
    }, 240);
  };

  const markProfileChanged = (queueStepIds = [], unqueueStepIds = []) => {
    for (const id of queueStepIds || []) {
      if (id) appState.cartIds.add(id);
    }
    for (const id of unqueueStepIds || []) {
      if (id) appState.cartIds.delete(id);
    }
    updateCounters();
    scheduleProfileSave();
  };

  const hydrateFromProfile = (prof) => {
    if (!prof || typeof prof !== "object" || !appState.data) return;
    if (typeof prof.name === "string" && prof.name.trim()) {
      appState.profileName = prof.name.trim().slice(0, 64);
    } else {
      appState.profileName = "Default Profile";
    }
    const osKey = appState.data.system?.os || "linux";
    const osPrefix = osKey === "windows" ? "win_" : (osKey === "macos" ? "mac_" : "lin_");
    const validIds = new Set((appState.data.catalog || []).map((i) => i.id));
    const mapId = (raw) => {
      const s = String(raw || "").trim();
      if (!s) return null;
      if (validIds.has(s)) return s;
      const mapped = osPrefix + s.replace(/^(win|lin|mac)_/, "");
      return validIds.has(mapped) ? mapped : null;
    };

    const rawSel = Array.isArray(prof.selected_apps) ? prof.selected_apps : (prof.selected_ids || []);
    appState.selectedIds = new Set(rawSel.map(mapId).filter(Boolean));

    const dc = prof.dock_config && typeof prof.dock_config === "object" ? prof.dock_config : {};
    const rawPins = [
      ...(Array.isArray(prof.pinned_apps) ? prof.pinned_apps : []),
      ...(Array.isArray(prof.pinned_ids) ? prof.pinned_ids : []),
      ...(Array.isArray(dc.add_catalog_ids) ? dc.add_catalog_ids : []),
    ];
    appState.pinnedIds = new Set(rawPins.map(mapId).filter(Boolean));

    const remByOs = dc.remove_items_by_os && typeof dc.remove_items_by_os === "object" ? dc.remove_items_by_os[osKey] : null;
    const addByOs = dc.add_paths_by_os && typeof dc.add_paths_by_os === "object" ? dc.add_paths_by_os[osKey] : null;
    appState.dockConfig.enabled = Boolean(dc.enabled);
    appState.dockConfig.add_terminal = dc.add_terminal != null ? Boolean(dc.add_terminal) : true;
    appState.dockConfig.replace_defaults = Boolean(dc.replace_defaults);
    appState.dockConfig.remove_items = new Set((Array.isArray(remByOs) ? remByOs : (Array.isArray(dc.remove_items) ? dc.remove_items : [])).map(String));
    appState.dockConfig.add_paths = new Set((Array.isArray(addByOs) ? addByOs : (Array.isArray(dc.add_paths) ? dc.add_paths : [])).map(String));

    appState.terminalDefaultDir = typeof prof.terminal_default_dir === "string" ? prof.terminal_default_dir : "";
    const defShared = appState.data?.system?.default_shared_dir || (osKey === "macos" ? "/Users/Shared" : (osKey === "windows" ? "C:\\shared" : "/shared"));
    const profSharedByOs = prof.shared_writable_dir_by_os && typeof prof.shared_writable_dir_by_os === "object" ? prof.shared_writable_dir_by_os[osKey] : "";
    const savedShared = (typeof profSharedByOs === "string" && profSharedByOs.trim())
      ? profSharedByOs.trim()
      : (typeof prof.shared_writable_dir === "string" && prof.shared_writable_dir.trim() ? prof.shared_writable_dir.trim() : "");
    appState.sharedWritableDir = savedShared || defShared;
    appState.sharedWritableDirEnabled = Boolean(savedShared);
    if (prof.snap_cleanup && typeof prof.snap_cleanup === "object") {
      Object.assign(appState.snapCleanup, prof.snap_cleanup);
    }
    if (typeof prof.apply_system_tweaks === "boolean") {
      appState.applySystemTweaks = prof.apply_system_tweaks;
    }
    if (prof.system_tweaks && typeof prof.system_tweaks === "object") {
      const validTweaks = new Set((appState.data.os_tweaks || []).map((t) => t.id));
      for (const [k, v] of Object.entries(prof.system_tweaks)) {
        if (validTweaks.has(k)) appState.systemTweaks[k] = Boolean(v);
      }
    }

    const existingUsers = new Set((appState.data.users || []).map((u) => u.username));
    appState.importedMissingUsers = [];
    const profUsers = prof.users && typeof prof.users === "object" ? prof.users : {};
    for (const [uname, ucfg] of Object.entries(profUsers)) {
      if (!ucfg || typeof ucfg !== "object") continue;
      const norm = {
        username: uname,
        display_name: ucfg.display_name || uname,
        is_admin: Boolean(ucfg.is_admin),
        tasks: Array.isArray(ucfg.tasks) ? [...ucfg.tasks] : [],
        privacy_options: Array.isArray(ucfg.privacy_options) ? [...ucfg.privacy_options] : [],
        avatar_path: ucfg.avatar_path || ucfg.avatar_asset || "",
        wallpaper_path: ucfg.wallpaper_path || ucfg.wallpaper_asset || "",
        git_name: ucfg.git_name || "",
        git_email: ucfg.git_email || "",
        tweak_overrides: { ...(ucfg.tweak_overrides || {}) },
      };
      if (existingUsers.has(uname)) {
        appState.userConfigs[uname] = norm;
      } else {
        appState.importedMissingUsers.push(norm);
      }
    }
    syncUserConfigDefaults(appState.data.users || [], appState.data.user_tasks || []);

    if (["none", "standby", "shutdown"].includes(prof.post_action)) appState.postAction = prof.post_action;
    if (typeof prof.power_only_on_success === "boolean") appState.powerOnlyOnSuccess = prof.power_only_on_success;
    appState.activePreset = "custom";
  };

  const renderProfileDiffBanner = () => {
    const banner = $("profileDiffBanner");
    if (!banner) return;
    const diff = appState.profileDiff;
    const pending = (diff && Array.isArray(diff.pending_items)) ? diff.pending_items : [];
    const unQueued = pending.filter((item) => !appState.cartIds.has(item.id));
    const missingUsers = (diff && Array.isArray(diff.missing_users)) ? diff.missing_users : [];

    if ((!unQueued.length && !missingUsers.length) || appState.diffBannerDismissed) {
      banner.classList.add("hidden");
      return;
    }

    banner.classList.remove("hidden");
    const parts = [];
    if (unQueued.length) parts.push(`${unQueued.length} setting${unQueued.length === 1 ? "" : "s"} not yet applied`);
    if (missingUsers.length) parts.push(`${missingUsers.length} profile user${missingUsers.length === 1 ? "" : "s"} not created yet`);
    $("profileDiffTitle").textContent = `⚡ Profile Diff: ${parts.join(" · ")}`;

    const preview = unQueued
      .slice(0, 4)
      .map((d) => `${d.title}${d.detail ? ` (${d.detail})` : ""}`)
      .join(" · ");
    const more = unQueued.length > 4 ? ` · +${unQueued.length - 4} more` : "";
    $("profileDiffSummary").textContent = unQueued.length
      ? `${preview}${more}`
      : `Go to Step 2 to create missing account(s) from your saved profile: ${missingUsers.map((u) => u.username).join(", ")}.`;

    const addAllBtn = $("btnAddAllDiffs");
    if (addAllBtn) {
      addAllBtn.classList.toggle("hidden", unQueued.length === 0);
      addAllBtn.textContent = `+ Add All ${unQueued.length} Diff${unQueued.length === 1 ? "" : "s"} to Queue`;
    }
    const togBtn = $("btnToggleDiffDetails");
    if (togBtn) {
      togBtn.classList.toggle("hidden", unQueued.length === 0);
      togBtn.textContent = appState.diffDetailsOpen ? "Hide Diffs" : "Show Diffs";
    }

    const listEl = $("profileDiffList");
    if (listEl) {
      listEl.classList.toggle("hidden", !appState.diffDetailsOpen || unQueued.length === 0);
      if (appState.diffDetailsOpen && unQueued.length) {
        listEl.innerHTML = unQueued
          .map(
            (d) => `
            <div class="profile-diff-row">
              <div class="profile-diff-row-info">
                <strong>${esc(d.title)}</strong>
                <span class="pill pill-muted">${esc(d.target || "System")}</span>
                ${d.detail ? `<span class="muted">${esc(d.detail)}</span>` : ""}
              </div>
              <button type="button" class="btn btn-primary btn-sm" data-diff-add="${esc(d.id)}">+ Add to Queue</button>
            </div>`
          )
          .join("");
        listEl.querySelectorAll("[data-diff-add]").forEach((btn) => {
          btn.addEventListener("click", () => {
            appState.cartIds.add(btn.dataset.diffAdd);
            renderProfileDiffBanner();
            renderSystemTweaks();
            renderDockConfig();
            renderCatalog();
            updateCounters();
            if (appState.step === 3 && !appState.job.running) refreshPlan();
          });
        });
      }
    }
  };

  const initSystemTweaksDefaults = (tweaks) => {
    for (const tw of tweaks || []) {
      if (typeof appState.systemTweaks[tw.id] !== "boolean") {
        appState.systemTweaks[tw.id] = Boolean(tw.default_enabled);
      }
    }
  };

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

    // Sync system tweaks preset defaults — only auto-enable if at least one recommended tweak is not yet applied
    if (appState.data.os_tweaks) {
      for (const tw of appState.data.os_tweaks) {
        appState.systemTweaks[tw.id] = Boolean(tw.default_enabled);
      }
      const hasPendingTweak = appState.data.os_tweaks.some(
        (tw) => Boolean(tw.default_enabled) && !Boolean(tw.current_state)
      );
      appState.applySystemTweaks = preset !== "none" && hasPendingTweak;
    }

    renderAll();
    if (!silent) {
      const names = { ai_dev: "AI / Python Dev", desktop: "Day-to-Day Desktop", recommended: "Missing Recommended", none: "Cleared" };
      toast(`Preset applied: ${names[preset] || preset}`);
      const q = Array.from(appState.selectedIds);
      if (appState.applySystemTweaks) q.push("apply_system_tweaks");
      if (appState.snapCleanup.enabled) {
        q.push("snap_purge_all");
        if (appState.snapCleanup.install_deb_firefox_first) q.push("snap_pre_firefox");
        if (appState.snapCleanup.backup_user_data) q.push("snap_backup");
      }
      if (preset === "none") appState.cartIds.clear();
      markProfileChanged(q);
    }
  };

  const syncUserConfigDefaults = (users, tasksCatalog) => {
    const recTaskIds = tasksCatalog.filter((t) => t.recommended).map((t) => t.id);
    const defaultPrivIds = (appState.data?.user_privacy_options || []).filter((p) => p.default_disabled).map((p) => p.id);
    const validNames = new Set(users.map((u) => u.username));

    for (const key of Object.keys(appState.userConfigs)) {
      if (!validNames.has(key)) delete appState.userConfigs[key];
    }

    for (const u of users) {
      if (!appState.userConfigs[u.username]) {
        // Pre-select recommended per-user tasks & privacy hardening for non-admin standard users by default
        appState.userConfigs[u.username] = {
          display_name: u.display_name || u.username,
          tasks: u.is_admin ? [] : [...recTaskIds],
          privacy_options: u.is_admin ? [] : [...defaultPrivIds],
          avatar_path: "",
          wallpaper_path: "",
          git_name: "",
          git_email: "",
          tweak_overrides: {},
        };
      } else {
        appState.userConfigs[u.username].display_name = u.display_name || u.username;
        if (!appState.userConfigs[u.username].tweak_overrides) {
          appState.userConfigs[u.username].tweak_overrides = {};
        }
        if (!Array.isArray(appState.userConfigs[u.username].privacy_options)) {
          appState.userConfigs[u.username].privacy_options = [];
        }
        if (appState.userConfigs[u.username].avatar_path == null) appState.userConfigs[u.username].avatar_path = "";
        if (appState.userConfigs[u.username].git_name == null) appState.userConfigs[u.username].git_name = "";
        if (appState.userConfigs[u.username].git_email == null) appState.userConfigs[u.username].git_email = "";
      }
    }

    // Remove any imported-missing blueprint whose username now exists
    appState.importedMissingUsers = (appState.importedMissingUsers || []).filter((bp) => !validNames.has(bp.username));
  };

  const isAdminLocked = () => {
    const sys = appState.data?.system;
    if (!sys) return false;
    if (typeof sys.needs_gui_admin_unlock === "boolean") return sys.needs_gui_admin_unlock;
    return (sys.os === "macos" && !sys.macos_sudo_cached) || (sys.os === "linux" && !sys.is_admin);
  };

  const focusAdminUnlock = () => {
    const banner = $("macosAuthBanner");
    const inp = $("macosAdminPass");
    if (banner) {
      banner.scrollIntoView({ behavior: "smooth", block: "center" });
      banner.classList.remove("pulse-focus");
      void banner.offsetWidth;
      banner.classList.add("pulse-focus");
    }
    if (inp) setTimeout(() => inp.focus(), 220);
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
        "Creates the local Windows account immediately, removes provisioned bloatware, and configures first-login debloating. Per-user scripts, wallpaper, and tweaks run in Step 3.";
      $("inputTerminalDefaultDir").placeholder = "e.g. C:\\dev (leave blank for Windows default)";
    } else if (sys.os === "macos") {
      $("createUserHint").textContent =
        "Creates the macOS account immediately and skips the first-login Setup Assistant. Per-user scripts, wallpaper, and tweaks are applied when you run Step 3.";
      $("inputTerminalDefaultDir").placeholder = "e.g. ~/dev (leave blank for macOS default)";
    } else {
      $("createUserHint").textContent =
        "Creates the Linux account immediately so it appears below. Per-user scripts, wallpaper, and tweaks are applied when you run Step 3.";
      $("inputTerminalDefaultDir").placeholder = "e.g. ~/dev or /shared/dev (leave blank for Linux default)";
    }

    // Show unified GUI admin unlock bar on macOS & Linux when not yet unlocked/elevated
    const macAuth = $("macosAuthBanner");
    const needsUnlock = isAdminLocked();
    if (needsUnlock) {
      const osLabel = sys.os === "macos" ? "macOS" : "Linux";
      if ($("adminAuthTitle")) $("adminAuthTitle").textContent = `🔐 Enter ${osLabel} Admin Password Once`;
      if ($("adminAuthDesc")) {
        $("adminAuthDesc").textContent =
          sys.os === "macos"
            ? "Enter your macOS admin password once here (held in memory only) for user management, wallpaper/Dock/system tweaks, and unattended .pkg installs."
            : "Enter your Linux sudo password once here to elevate the Control Center in place for apt installs, user management, and system tweaks.";
      }
      if ($("macosAdminPass")) $("macosAdminPass").placeholder = `${osLabel} admin password`;
      macAuth.classList.remove("hidden");
    } else {
      macAuth.classList.add("hidden");
    }

    // Lock immediate admin controls in topbar & Step 2 create-user form until unlocked
    const upgBtn = $("btnUpgradeApps");
    if (upgBtn) {
      upgBtn.disabled = needsUnlock;
      upgBtn.title = needsUnlock
        ? "Unlock admin privileges at the top first to upgrade apps"
        : "Upgrade all currently installed apps (winget / brew / apt)";
    }
    const createBtn = $("btnCreateUser");
    if (createBtn) {
      createBtn.disabled = needsUnlock;
      createBtn.textContent = needsUnlock ? "🔒 Unlock Admin to Create" : "+ Create User Now";
      createBtn.title = needsUnlock ? "Enter your admin password at the top first" : "Create standard user account now";
    }
    const shareBtn = $("btnSanitizeSharedDir");
    if (shareBtn && shareBtn.dataset.busy !== "1") {
      shareBtn.disabled = needsUnlock;
      shareBtn.textContent = needsUnlock ? "🔒 Unlock Admin to Sanitize" : "🧹 Sanitize & Apply Now";
      shareBtn.title = needsUnlock
        ? "Enter your admin password at the top first"
        : "Apply inheritable all-user write permissions and sanitize existing files & Git repos in this folder";
    }

    // Admin Desktop shortcut button
    const deskBtn = $("btnDesktopIcon");
    if (sys.is_admin) {
      deskBtn.classList.remove("hidden");
      deskBtn.textContent = sys.desktop_icon_exists ? "✓ Desktop Icon" : "🖥 Desktop Icon";
      deskBtn.title = sys.desktop_icon_exists
        ? `Desktop launcher present at ${sys.desktop_icon_path} (click to recreate)`
        : `Add CrossOS Setup launcher to ${sys.desktop_icon_path}`;
    } else {
      deskBtn.classList.add("hidden");
    }

    renderUpdateButton();
  };

  const renderUpdateButton = () => {
    const btn = $("btnSelfUpdate");
    const u = appState.updateInfo || {};
    if (u.available) {
      btn.classList.remove("btn-ghost");
      btn.classList.add("btn-update-lit");
      btn.textContent = `⬆ Update (${u.remote_sha || "new"})`;
      btn.title = `Update available: ${u.local_sha || "local"} → ${u.remote_sha}${u.remote_message ? ` — ${u.remote_message}` : ""}. Click to self-update & restart.`;
    } else {
      btn.classList.remove("btn-update-lit");
      btn.classList.add("btn-ghost");
      btn.textContent = u.checked && !u.error ? "✓ Up to date" : "⬆ Check Update";
      btn.title = u.error
        ? `Could not check GitHub (${u.error}). Click to retry.`
        : `Local commit: ${u.local_sha || "unknown"}. Click to check GitHub for updates.`;
    }
  };

  const formatDuration = (secs) => {
    const s = Math.max(0, Math.round(secs || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (h > 0) return `${h}h ${m}m ${rem}s`;
    if (m > 0) return `${m}m ${rem}s`;
    return `${rem}s`;
  };

  const setImmediateStatus = (kind, text) => {
    appState.immediateFeedback = { kind: kind === "err" ? "err" : "ok", text: String(text || "") };
    renderCompletionBanner();
    updateCounters();
  };

  const clearImmediateStatus = () => {
    appState.immediateFeedback = null;
    renderCompletionBanner();
    updateCounters();
  };

  const renderCompletionBanner = () => {
    const banner = $("completionBanner");
    const bottomBar = $("bottomBar") || document.querySelector(".bottom-bar");
    const job = appState.job;
    const finished = job && !job.running && job.finished_at && (job.steps || []).length > 0;
    const showJobDone = Boolean(finished && !appState.completionDismissed);
    const imm = appState.immediateFeedback;

    if (!showJobDone) {
      banner.classList.add("hidden");
      if (appState.completionTimerId) {
        clearInterval(appState.completionTimerId);
        appState.completionTimerId = null;
      }
      bottomBar?.classList.remove("done-ok", "done-warn", "done-err");
      if (imm) {
        bottomBar?.classList.add(imm.kind === "err" ? "done-err" : "done-ok");
        $("btnBottomConfirmBanner")?.classList.remove("hidden");
        $("bottomSummary").textContent =
          imm.kind === "err" ? `❌ Failed: ${imm.text}` : `✅ Finished: ${imm.text}`;
      } else {
        $("btnBottomConfirmBanner")?.classList.add("hidden");
      }
      return;
    }

    const steps = job.steps || [];
    const okN = steps.filter((s) => s.status === "done").length;
    const failN = steps.filter((s) => s.status === "failed").length;
    const cancN = steps.filter((s) => s.status === "cancelled").length;
    const agoSec = Math.max(0, Math.floor((Date.now() - job.finished_at) / 1000));
    const tookStr = formatDuration(job.total_duration_s || 0);
    const agoStr = formatDuration(agoSec);

    banner.classList.remove("hidden", "status-ok", "status-warn", "status-fail");
    bottomBar?.classList.remove("done-ok", "done-warn", "done-err");

    if (cancN > 0 && okN === 0) {
      banner.classList.add("status-fail");
      bottomBar?.classList.add("done-warn");
      $("completionIcon").textContent = "⊘";
      $("completionTitle").textContent = `Setup Cancelled (${cancN} step${cancN === 1 ? "" : "s"} skipped)`;
    } else if (failN > 0 || cancN > 0) {
      banner.classList.add("status-warn");
      bottomBar?.classList.add("done-warn");
      $("completionIcon").textContent = "⚠️";
      $("completionTitle").textContent = `Setup Finished — ${okN}/${steps.length} succeeded, ${failN} failed`;
    } else {
      banner.classList.add("status-ok");
      bottomBar?.classList.add("done-ok");
      $("completionIcon").textContent = "🎉";
      $("completionTitle").textContent = `Setup Complete — All ${okN} step${okN === 1 ? "" : "s"} succeeded!`;
    }

    const logNote = job.current_log_name ? ` · Log: ${job.current_log_name}` : "";
    $("completionMeta").textContent = `Finished ${agoStr} ago · Total time: ${tookStr}${logNote}`;
    $("btnBannerRetry").classList.toggle("hidden", failN + cancN === 0);

    // Highlight bottom bar with live completion status + confirm button
    $("btnBottomConfirmBanner")?.classList.remove("hidden");
    $("bottomSummary").textContent =
      failN === 0 && cancN === 0
        ? `✅ Setup complete (${okN}/${steps.length} ok) · Took ${tookStr} · Finished ${agoStr} ago`
        : `⚠ Setup finished (${okN} ok, ${failN} failed) · Took ${tookStr} · Finished ${agoStr} ago`;

    if (!appState.completionTimerId) {
      appState.completionTimerId = setInterval(() => {
        if (!appState.job || appState.job.running || !appState.job.finished_at || appState.completionDismissed) {
          clearInterval(appState.completionTimerId);
          appState.completionTimerId = null;
          return;
        }
        renderCompletionBanner();
      }, 1000);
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
      if (e.target.checked) {
        const ids = ["snap_purge_all"];
        if (appState.snapCleanup.install_deb_firefox_first) ids.push("snap_pre_firefox");
        if (appState.snapCleanup.backup_user_data) ids.push("snap_backup");
        markProfileChanged(ids);
      } else {
        markProfileChanged([], ["snap_purge_all", "snap_pre_firefox", "snap_backup"]);
      }
    });
    $("chkSnapFirefox")?.addEventListener("change", (e) => {
      appState.snapCleanup.install_deb_firefox_first = e.target.checked;
      markProfileChanged(e.target.checked && appState.snapCleanup.enabled ? ["snap_pre_firefox"] : [], e.target.checked ? [] : ["snap_pre_firefox"]);
    });
    $("chkSnapBackup")?.addEventListener("change", (e) => {
      appState.snapCleanup.backup_user_data = e.target.checked;
      markProfileChanged(e.target.checked && appState.snapCleanup.enabled ? ["snap_backup"] : [], e.target.checked ? [] : ["snap_backup"]);
    });
    $("chkSnapDeleteUser")?.addEventListener("change", (e) => {
      appState.snapCleanup.delete_user_data = e.target.checked;
      markProfileChanged(appState.snapCleanup.enabled ? ["snap_purge_all"] : []);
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

      const dockWord = appState.data.system?.os === "macos" ? "Dock" : "Taskbar";
      const cardsHtml = visible
        .map((i) => {
          const checked = appState.selectedIds.has(i.id);
          const pinned = appState.pinnedIds.has(i.id);
          return `
            <div class="app-card ${checked ? "selected" : ""}" data-id="${esc(i.id)}">
              <input type="checkbox" ${checked ? "checked" : ""} aria-label="${esc(i.name)}" />
              <div class="app-card-body">
                <div class="app-card-top">
                  <span class="app-name">${esc(i.name)}</span>
                  ${
                    i.pinnable
                      ? `<button type="button" class="pin-btn ${pinned ? "pinned" : ""}" data-pin-id="${esc(i.id)}" title="Pin ${esc(i.name)} to ${dockWord}">${pinned ? `📌 ${dockWord}` : `📌 Pin`}</button>`
                      : ""
                  }
                </div>
                <div class="app-desc">${esc(i.description)}</div>
                <div class="app-meta">
                  ${
                    i.installed
                      ? `<span class="pill pill-green">✓ ${esc(i.status_detail || "Installed")}</span>`
                      : `<span class="pill pill-muted">${esc(i.status_detail || "Not installed")}</span>`
                  }
                  ${
                    checked && appState.cartIds.has(i.id)
                      ? `<span class="pill pill-accent">🛒 Queued</span>`
                      : checked && !i.installed
                      ? `<span class="pill pill-amber">⚡ In Profile</span>`
                      : checked && i.installed
                      ? `<span class="pill pill-green">In Profile</span>`
                      : ""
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

    container.querySelectorAll("[data-pin-id]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const pid = btn.dataset.pinId;
        if (appState.pinnedIds.has(pid)) {
          appState.pinnedIds.delete(pid);
        } else {
          appState.pinnedIds.add(pid);
          appState.dockConfig.enabled = true;
        }
        renderCatalog();
        renderDockConfig();
        markProfileChanged(hasActiveDockOps() ? ["pin_apps_dock"] : [], hasActiveDockOps() ? [] : ["pin_apps_dock"]);
      });
    });

    container.querySelectorAll(".app-card").forEach((card) => {
      card.addEventListener("click", (e) => {
        if (e.target.closest("[data-pin-id]")) return;
        const id = card.dataset.id;
        const cb = card.querySelector('input[type="checkbox"]');
        if (e.target !== cb) cb.checked = !cb.checked;
        if (cb.checked) appState.selectedIds.add(id);
        else appState.selectedIds.delete(id);
        appState.activePreset = "custom";
        markProfileChanged(cb.checked ? [id] : [], cb.checked ? [] : [id]);
        renderCatalog();
        renderDockConfig();
      });
    });

    container.querySelectorAll("[data-cat-action]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cat = btn.dataset.cat;
        const act = btn.dataset.catAction;
        const added = [];
        const removed = [];
        for (const item of items) {
          if (item.category !== cat) continue;
          if (act === "all") {
            appState.selectedIds.add(item.id);
            if (!item.installed) added.push(item.id);
          } else if (act === "none") {
            appState.selectedIds.delete(item.id);
            removed.push(item.id);
          } else if (act === "recommended") {
            if (item.recommended && !item.installed) {
              appState.selectedIds.add(item.id);
              added.push(item.id);
            } else {
              appState.selectedIds.delete(item.id);
              removed.push(item.id);
            }
          }
        }
        appState.activePreset = "custom";
        renderCatalog();
        renderDockConfig();
        markProfileChanged(added, removed);
      });
    });
  };

  const renderSystemTweaks = () => {
    const sec = $("systemTweaksSection");
    const tweaks = appState.data?.os_tweaks || [];
    if (!tweaks.length) {
      sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");

    const activeCount = tweaks.filter((tw) => Boolean(tw.current_state)).length;
    const twStatus = appState.profileDiff?.step_statuses?.apply_system_tweaks;
    const ffStatus = appState.profileDiff?.step_statuses?.set_default_browser_firefox;
    const twQueued = appState.cartIds.has("apply_system_tweaks");
    const ffQueued = appState.cartIds.has("set_default_browser_firefox");

    const cardsHtml = tweaks
      .map((tw) => {
        const checked = Boolean(appState.applySystemTweaks) && Boolean(appState.systemTweaks[tw.id]);
        const detail = tw.status_detail || "";
        const isPartial = !tw.current_state && detail && /missing|partial|needs/i.test(detail);
        const stateCls = tw.current_state ? "pill-green" : isPartial ? "pill-amber" : "pill-muted";
        const stateTxt = tw.current_state
          ? `✓ ${detail || "Active"}`
          : isPartial
          ? detail
          : "Not active";
        const isQueued = tw.id === "default_browser_firefox" ? ffQueued : twQueued;
        const profBadge = checked
          ? isQueued
            ? `<span class="pill pill-accent">🛒 Queued</span>`
            : tw.current_state
            ? `<span class="pill pill-green">In Profile</span>`
            : `<span class="pill pill-amber">⚡ In Profile</span>`
          : "";
        return `
          <div class="app-card ${checked ? "selected" : ""}" data-tweak-id="${esc(tw.id)}">
            <input type="checkbox" ${checked ? "checked" : ""} aria-label="${esc(tw.name)}" />
            <div class="app-card-body">
              <div class="app-card-top">
                <span class="app-name">${esc(tw.name)}</span>
                ${tw.supports_user_override ? `<span class="pill pill-muted" style="font-size:10.5px;">Per-user override</span>` : ""}
              </div>
              <div class="app-desc">${esc(tw.description)}</div>
              <div class="app-meta">
                <span class="pill ${stateCls}">${esc(stateTxt)}</span>
                ${profBadge}
                ${tw.default_enabled ? `<span class="pill pill-accent">Recommended</span>` : ""}
              </div>
            </div>
          </div>`;
      })
      .join("");

    const anyPending = (twStatus && twStatus.status !== "applied") || (ffStatus && ffStatus.status !== "applied");
    const anyQueued = twQueued || ffQueued;
    const twBadgeHtml = appState.applySystemTweaks
      ? !anyPending && twStatus
        ? `<span class="pill pill-green">✓ In Sync</span>`
        : anyQueued
        ? `<span class="pill pill-accent">🛒 Queued</span>`
        : anyPending
        ? `<button type="button" class="btn btn-ghost btn-sm" id="btnQueueSysTweaks" title="${esc(twStatus?.detail || "Pending diff")}">⚡ + Queue</button>`
        : ""
      : "";

    sec.innerHTML = `
      <div class="cat-header">
        <div class="cat-title-wrap">
          <h3 class="cat-title">🎛 System-Wide Tweaks</h3>
          <span class="cat-count">${activeCount} / ${tweaks.length} active</span>
          ${twBadgeHtml}
        </div>
        <div class="cat-actions">
          <button type="button" class="btn btn-ghost btn-sm" data-tweak-action="recommended">Recommended</button>
          <button type="button" class="btn btn-ghost btn-sm" data-tweak-action="all">All</button>
          <button type="button" class="btn btn-ghost btn-sm" data-tweak-action="none">None</button>
        </div>
      </div>
      <div class="cat-grid">${cardsHtml}</div>
    `;

    $("btnQueueSysTweaks")?.addEventListener("click", () => {
      if (twStatus && twStatus.status !== "applied") appState.cartIds.add("apply_system_tweaks");
      if (appState.systemTweaks.default_browser_firefox && (!ffStatus || ffStatus.status !== "applied")) {
        appState.cartIds.add("set_default_browser_firefox");
      }
      renderSystemTweaks();
      renderProfileDiffBanner();
      updateCounters();
    });

    sec.querySelectorAll(".app-card[data-tweak-id]").forEach((card) => {
      card.addEventListener("click", (e) => {
        const tid = card.dataset.tweakId;
        const cb = card.querySelector('input[type="checkbox"]');
        if (e.target !== cb) cb.checked = !cb.checked;
        const on = cb.checked;
        appState.systemTweaks[tid] = on;
        if (on) appState.applySystemTweaks = true;
        else if (!Object.values(appState.systemTweaks).some(Boolean)) {
          appState.applySystemTweaks = false;
        }
        if (tid === "default_browser_firefox") {
          markProfileChanged(on ? ["set_default_browser_firefox"] : [], on ? [] : ["set_default_browser_firefox"]);
        } else {
          markProfileChanged(appState.applySystemTweaks ? ["apply_system_tweaks"] : [], appState.applySystemTweaks ? [] : ["apply_system_tweaks"]);
        }
        renderSystemTweaks();
        renderUsers();
      });
    });

    sec.querySelectorAll("[data-tweak-action]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const act = btn.dataset.tweakAction;
        for (const tw of tweaks) {
          if (act === "all") appState.systemTweaks[tw.id] = true;
          else if (act === "none") appState.systemTweaks[tw.id] = false;
          else if (act === "recommended") appState.systemTweaks[tw.id] = Boolean(tw.default_enabled);
        }
        appState.applySystemTweaks = act !== "none";
        const q = [];
        const uq = [];
        if (act === "none") {
          uq.push("apply_system_tweaks", "set_default_browser_firefox");
        } else {
          q.push("apply_system_tweaks");
          if (appState.systemTweaks.default_browser_firefox) q.push("set_default_browser_firefox");
          else uq.push("set_default_browser_firefox");
        }
        markProfileChanged(q, uq);
        renderSystemTweaks();
        renderUsers();
      });
    });
  };

  const renderDockConfig = () => {
    const sec = $("dockConfigSection");
    const dock = appState.data?.dock_state;
    if (!sec || !dock || !dock.supported) {
      if (sec) sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");

    const dc = appState.dockConfig;
    const dockLabel = dock.label || "Dock";
    const removable = dock.removable_items || [];
    const addable = dock.addable_items || [];
    const filterTxt = (dc.search || "").trim().toLowerCase();

    const remCount = dc.remove_items.size;
    const addCount = (dc.add_terminal ? 1 : 0) + appState.pinnedIds.size + dc.add_paths.size;

    let removePanelHtml = "";
    if (dock.supports_replace_defaults) {
      removePanelHtml = `
        <div class="dock-panel">
          <div class="dock-panel-head">
            <div class="dock-panel-title">🗑 Remove Default ${esc(dockLabel)} Pins</div>
          </div>
          <p class="muted" style="margin:0; font-size:12.5px;">On Windows 11, taskbar defaults (Edge, Microsoft Store, etc.) are cleared by setting <code>PinListPlacement="Replace"</code> for new user profiles.</p>
          <label class="toggle-inline" style="font-weight:600; color:var(--text); margin-top:4px;">
            <input type="checkbox" id="chkDockReplaceDefaults" ${dc.replace_defaults ? "checked" : ""} />
            <span>Replace default Windows Taskbar pins with the list on the right</span>
          </label>
        </div>`;
    } else {
      const remChips = removable.length
        ? removable
            .map((item) => {
              const selected = dc.remove_items.has(item.id);
              const tag = item.in_current_dock ? "In Dock" : "New User Default";
              return `
                <button type="button" class="dock-chip ${selected ? "remove-selected" : ""}" data-dock-rem="${esc(item.id)}" title="${esc(item.path || item.id)}">
                  <span>${selected ? "✕" : "•"} ${esc(item.name)}</span>
                  <span class="dock-chip-tag">${esc(tag)}</span>
                </button>`;
            })
            .join("")
        : `<div class="muted" style="font-size:12.5px;">No existing or default ${esc(dockLabel)} items detected.</div>`;

      removePanelHtml = `
        <div class="dock-panel">
          <div class="dock-panel-head">
            <div class="dock-panel-title">🗑 Remove from ${esc(dockLabel)} ${remCount ? `<span class="pill pill-red" style="margin-left:4px;">${remCount} marked</span>` : ""}</div>
            <div class="dock-quick-actions">
              <button type="button" class="btn btn-ghost btn-sm" id="btnDockRemBloat" title="Select default bloat/media/social apps (Messages, Mail, TV, Music, Maps, etc.)">Select Bloat</button>
              <button type="button" class="btn btn-ghost btn-sm" id="btnDockRemAll">All</button>
              <button type="button" class="btn btn-ghost btn-sm" id="btnDockRemClear">Clear</button>
            </div>
          </div>
          <div class="dock-chip-grid">${remChips}</div>
        </div>`;
    }

    const filteredAddable = addable.filter((item) => {
      if (!filterTxt) return true;
      return (item.name || "").toLowerCase().includes(filterTxt) || (item.path || "").toLowerCase().includes(filterTxt);
    });

    const addChips = filteredAddable.length
      ? filteredAddable
          .map((item) => {
            let isPinned = false;
            if (item.kind === "terminal") isPinned = Boolean(dc.add_terminal);
            else if (item.kind === "catalog") isPinned = appState.pinnedIds.has(item.id);
            else isPinned = dc.add_paths.has(item.path);

            let tagTxt = "";
            if (item.kind === "terminal") tagTxt = item.in_current_dock ? "System · In Dock" : "System Tool";
            else if (item.installed) tagTxt = item.in_current_dock ? "Installed · In Dock" : "Installed";
            else if (item.kind === "catalog" && appState.selectedIds.has(item.id)) tagTxt = "Will Install";
            else tagTxt = "Not Installed";

            return `
              <button type="button" class="dock-chip ${isPinned ? "pin-selected" : ""}" data-dock-add-kind="${esc(item.kind)}" data-dock-add-id="${esc(item.id)}" data-dock-add-path="${esc(item.path || "")}" title="${esc(item.path || item.name)}">
                <span>${isPinned ? "📌" : "+"} ${esc(item.name)}</span>
                <span class="dock-chip-tag">${esc(tagTxt)}</span>
              </button>`;
          })
          .join("")
      : `<div class="muted" style="font-size:12.5px;">No apps match "${esc(dc.search)}".</div>`;

    const dockStatus = appState.profileDiff?.step_statuses?.pin_apps_dock;
    const dockBadgeHtml = hasActiveDockOps() && dockStatus
      ? dockStatus.status === "applied"
        ? `<span class="pill pill-green" style="margin-left:6px;">✓ In Sync</span>`
        : appState.cartIds.has("pin_apps_dock")
        ? `<span class="pill pill-accent" style="margin-left:6px;">🛒 Queued</span>`
        : `<button type="button" class="btn btn-ghost btn-sm" id="btnQueueDockNow" style="margin-left:6px;" title="${esc(dockStatus.detail || "Pending diff")}">⚡ + Queue</button>`
      : "";

    sec.innerHTML = `
      <div class="card-header" style="margin-bottom:4px;">
        <div>
          <h2>📌 ${esc(dockLabel)} Configuration <span class="pill pill-accent" style="margin-left:6px;">All Users</span> ${dockBadgeHtml}</h2>
          <p class="muted">Remove unwanted default ${esc(dockLabel)} items and pin Terminal or installed/selected apps (Firefox, VS Code, etc.) for all existing and newly created users. Auto-saved to your profile folder.</p>
        </div>
        <label class="toggle-inline" style="font-weight:700; color:var(--text);">
          <input type="checkbox" id="chkApplyDockConfig" ${dc.enabled ? "checked" : ""} />
          <span>Manage ${esc(dockLabel)} in profile</span>
        </label>
      </div>
      <div class="dock-panels">
        ${removePanelHtml}
        <div class="dock-panel">
          <div class="dock-panel-head">
            <div class="dock-panel-title">📌 Add / Pin to ${esc(dockLabel)} ${addCount ? `<span class="pill pill-accent" style="margin-left:4px;">${addCount} pinned</span>` : ""}</div>
            <div class="dock-quick-actions">
              <button type="button" class="btn btn-ghost btn-sm" id="btnDockAddClear">Clear Pins</button>
            </div>
          </div>
          <input type="search" id="inputDockAddSearch" class="dock-search" placeholder="Filter Terminal, Firefox, installed apps…" value="${esc(dc.search || "")}" />
          <div class="dock-chip-grid">${addChips}</div>
        </div>
      </div>
    `;

    const syncDockChanged = () => {
      renderDockConfig();
      markProfileChanged(hasActiveDockOps() ? ["pin_apps_dock"] : [], hasActiveDockOps() ? [] : ["pin_apps_dock"]);
    };

    $("btnQueueDockNow")?.addEventListener("click", () => {
      appState.cartIds.add("pin_apps_dock");
      renderDockConfig();
      renderProfileDiffBanner();
      updateCounters();
    });

    $("chkApplyDockConfig")?.addEventListener("change", (e) => {
      appState.dockConfig.enabled = e.target.checked;
      syncDockChanged();
    });

    $("chkDockReplaceDefaults")?.addEventListener("change", (e) => {
      appState.dockConfig.replace_defaults = e.target.checked;
      syncDockChanged();
    });

    $("btnDockRemBloat")?.addEventListener("click", () => {
      for (const item of removable) {
        if (item.is_bloat) appState.dockConfig.remove_items.add(item.id);
      }
      appState.dockConfig.enabled = true;
      syncDockChanged();
    });

    $("btnDockRemAll")?.addEventListener("click", () => {
      for (const item of removable) appState.dockConfig.remove_items.add(item.id);
      appState.dockConfig.enabled = true;
      syncDockChanged();
    });

    $("btnDockRemClear")?.addEventListener("click", () => {
      appState.dockConfig.remove_items.clear();
      syncDockChanged();
    });

    $("btnDockAddClear")?.addEventListener("click", () => {
      appState.dockConfig.add_terminal = false;
      appState.dockConfig.add_paths.clear();
      appState.pinnedIds.clear();
      renderCatalog();
      syncDockChanged();
    });

    $("inputDockAddSearch")?.addEventListener("input", (e) => {
      const pos = e.target.selectionStart;
      appState.dockConfig.search = e.target.value;
      renderDockConfig();
      const inp = $("inputDockAddSearch");
      if (inp) {
        inp.focus();
        try { inp.setSelectionRange(pos, pos); } catch {}
      }
    });

    sec.querySelectorAll("[data-dock-rem]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.dockRem;
        if (appState.dockConfig.remove_items.has(id)) appState.dockConfig.remove_items.delete(id);
        else {
          appState.dockConfig.remove_items.add(id);
          appState.dockConfig.enabled = true;
        }
        syncDockChanged();
      });
    });

    sec.querySelectorAll("[data-dock-add-kind]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const kind = btn.dataset.dockAddKind;
        const id = btn.dataset.dockAddId;
        const path = btn.dataset.dockAddPath;
        if (kind === "terminal") {
          appState.dockConfig.add_terminal = !appState.dockConfig.add_terminal;
          if (appState.dockConfig.add_terminal) appState.dockConfig.enabled = true;
        } else if (kind === "catalog") {
          if (appState.pinnedIds.has(id)) appState.pinnedIds.delete(id);
          else {
            appState.pinnedIds.add(id);
            appState.dockConfig.enabled = true;
          }
          renderCatalog();
        } else if (path) {
          if (appState.dockConfig.add_paths.has(path)) appState.dockConfig.add_paths.delete(path);
          else {
            appState.dockConfig.add_paths.add(path);
            appState.dockConfig.enabled = true;
          }
        }
        syncDockChanged();
      });
    });
  };

  const renderImportedMissingUsers = () => {
    const sec = $("importedUsersSection");
    const list = appState.importedMissingUsers || [];
    if (!list.length) {
      sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");
    sec.innerHTML = `
      <div class="card-header" style="margin-bottom:6px;">
        <div>
          <h2>Imported PC Profile — Users Not Yet Created on This Machine</h2>
          <p class="muted">Passwords are never stored in exported JSON files. Enter a password below to create each account and restore its shown name, scripts, wallpaper, and tweak overrides.</p>
        </div>
      </div>
      ${list
        .map((bp, idx) => {
          const ovCount = Object.values(bp.tweak_overrides || {}).filter((v) => v === "enable" || v === "disable").length;
          return `
            <div class="imported-user-row">
              <div>
                <strong>${esc(bp.display_name || bp.username)}</strong> <span class="muted">(@${esc(bp.username)})</span>
                <div class="muted" style="font-size:12px;">
                  ${(bp.tasks || []).length} script(s)${bp.wallpaper_path ? ` · Wallpaper: ${esc(bp.wallpaper_path)}` : ""}${ovCount ? ` · ${ovCount} tweak override(s)` : ""}
                </div>
              </div>
              <div class="imported-user-actions">
                <input type="text" class="secret-input" placeholder="Password for ${esc(bp.username)}" data-imp-pass="${idx}" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" />
                <button type="button" class="btn btn-primary btn-sm" data-imp-create="${idx}" ${isAdminLocked() ? 'disabled title="Unlock admin privileges at the top first"' : ""}>${isAdminLocked() ? "🔒 Unlock Admin" : "Create &amp; Restore"}</button>
                <button type="button" class="btn btn-ghost btn-sm" data-imp-dismiss="${idx}">Dismiss</button>
              </div>
            </div>`;
        })
        .join("")}
    `;

    initSecretInputs(sec);

    sec.querySelectorAll("[data-imp-create]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = Number(btn.dataset.impCreate);
        const bp = appState.importedMissingUsers[idx];
        const passInput = sec.querySelector(`[data-imp-pass="${idx}"]`);
        const password = getSecretValue(passInput);
        if (!password) {
          toast(`Please enter a password for "${bp.username}"`, "err");
          return;
        }
        btn.disabled = true;
        btn.textContent = "Creating…";
        try {
          const res = await api("/api/users/create", "POST", {
            username: bp.username,
            display_name: bp.display_name || bp.username,
            password,
          });
          appState.data.users = res.users;
          appState.userConfigs[bp.username] = {
            display_name: bp.display_name || bp.username,
            tasks: Array.isArray(bp.tasks) ? [...bp.tasks] : [],
            privacy_options: Array.isArray(bp.privacy_options) ? [...bp.privacy_options] : [],
            avatar_path: bp.avatar_path || "",
            wallpaper_path: bp.wallpaper_path || "",
            git_name: bp.git_name || "",
            git_email: bp.git_email || "",
            tweak_overrides: { ...(bp.tweak_overrides || {}) },
          };
          appState.importedMissingUsers.splice(idx, 1);
          const restoredIds = [];
          for (const tid of appState.userConfigs[bp.username].tasks) restoredIds.push(userStepId(bp.username, tid));
          if (appState.userConfigs[bp.username].privacy_options.length) restoredIds.push(userStepId(bp.username, "privacy"));
          if ((appState.userConfigs[bp.username].avatar_path || "").trim()) restoredIds.push(userStepId(bp.username, "avatar"));
          if ((appState.userConfigs[bp.username].wallpaper_path || "").trim()) restoredIds.push(userStepId(bp.username, "wallpaper"));
          if ((appState.userConfigs[bp.username].git_name || "").trim() || (appState.userConfigs[bp.username].git_email || "").trim()) restoredIds.push(userStepId(bp.username, "git"));
          if (Object.values(appState.userConfigs[bp.username].tweak_overrides || {}).some((v) => v === "enable" || v === "disable")) restoredIds.push(userStepId(bp.username, "overrides"));
          for (const sid of restoredIds) appState.cartIds.add(sid);
          if (res.profile_diff) {
            appState.profileDiff = res.profile_diff;
            appState.diffBannerDismissed = false;
          }
          syncUserConfigDefaults(res.users, appState.data.user_tasks || []);
          renderUsers();
          renderProfileDiffBanner();
          updateCounters();
          saveProfileNow();
          toast(`Created and restored settings for "${bp.username}"`);
          setImmediateStatus("ok", `Created user "${bp.username}" & queued saved settings`);
        } catch (err) {
          toast(`Failed to create "${bp.username}": ${err.message}`, "err");
          setImmediateStatus("err", `Create user "${bp.username}": ${err.message}`);
          btn.disabled = false;
          btn.textContent = "Create & Restore";
        }
      });
    });

    sec.querySelectorAll("[data-imp-dismiss]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.impDismiss);
        appState.importedMissingUsers.splice(idx, 1);
        renderImportedMissingUsers();
        scheduleProfileSave();
      });
    });
  };

  const renderUsers = () => {
    renderImportedMissingUsers();
    const users = appState.data.users || [];
    const tasks = appState.data.user_tasks || [];
    const privacyOpts = appState.data.user_privacy_options || [];
    const osTweaks = appState.data.os_tweaks || [];
    const osKey = appState.data.system?.os || "linux";
    const wpPlaceholder = osKey === "windows" ? "C:\\shared\\wallpaper.jpg" : (osKey === "macos" ? "/Users/Shared/wallpaper.jpg" : "/shared/wallpaper.jpg");
    const avPlaceholder = osKey === "windows" ? "C:\\shared\\avatar.jpg" : (osKey === "macos" ? "/Library/User Pictures/..." : "/shared/avatar.png");
    const container = $("usersContainer");

    const toggleAllBtn = $("btnToggleAllUsers");
    if (toggleAllBtn) {
      const allOpen = users.length > 0 && users.every((u) => appState.expandedUsers.has(u.username));
      toggleAllBtn.textContent = allOpen ? "Collapse All" : "Expand All";
      toggleAllBtn.classList.toggle("hidden", users.length === 0);
    }

    if (!users.length) {
      container.innerHTML = `<div class="card muted">No local user accounts detected. Create a standard user above.</div>`;
      return;
    }

    container.innerHTML = users
      .map((u) => {
        const cfg = appState.userConfigs[u.username] || { display_name: u.display_name || u.username, tasks: [], privacy_options: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        const isExpanded = appState.expandedUsers.has(u.username);
        const drawer = appState.openUserDrawer[u.username] || null;
        const shownName = u.display_name || u.username;
        const sshInfo = appState.sshKeyCache[u.username] || null;
        const privCount = (cfg.privacy_options || []).length;
        const customOvCount = Object.values(cfg.tweak_overrides || {}).filter((v) => v === "enable" || v === "disable").length;
        const gitConfigured = Boolean((cfg.git_name || "").trim() || (cfg.git_email || "").trim());
        const avPath = (cfg.avatar_path || "").trim();
        const headerAvPath = avPath || (u.avatar_path || "").trim();
        const headerAvatarHtml = headerAvPath
          ? `<img src="/api/files/image?path=${encodeURIComponent(headerAvPath)}&token=${encodeURIComponent(TOKEN)}" alt="" onerror="this.remove()" />`
          : esc(shownName.charAt(0).toUpperCase());
        const avThumbHtml = avPath
          ? `<img class="avatar-thumb" src="/api/files/image?path=${encodeURIComponent(avPath)}&token=${encodeURIComponent(TOKEN)}" alt="" onerror="this.style.display='none'" />`
          : headerAvPath
          ? `<img class="avatar-thumb" src="/api/files/image?path=${encodeURIComponent(headerAvPath)}&token=${encodeURIComponent(TOKEN)}" alt="" onerror="this.style.display='none'" />`
          : "";
        const wpPath = (cfg.wallpaper_path || "").trim();
        const wpThumbHtml = wpPath
          ? `<img class="wp-thumb" src="/api/files/image?path=${encodeURIComponent(wpPath)}&token=${encodeURIComponent(TOKEN)}" alt="" onerror="this.style.display='none'" />`
          : "";

        const summaryBits = [];
        if ((cfg.tasks || []).length) summaryBits.push(`${cfg.tasks.length} script${cfg.tasks.length === 1 ? "" : "s"}`);
        if (privCount) summaryBits.push(`${privCount} privacy`);
        if (avPath) summaryBits.push("Picture");
        if (wpPath) summaryBits.push("Wallpaper");
        if (gitConfigured) summaryBits.push("Git");
        if (customOvCount) summaryBits.push(`${customOvCount} override${customOvCount === 1 ? "" : "s"}`);

        const privacyHtml = privacyOpts
          .map((p) => {
            const checked = (cfg.privacy_options || []).includes(p.id);
            return `
              <label class="user-task-row">
                <input type="checkbox" data-priv-user="${esc(u.username)}" data-priv-id="${esc(p.id)}" ${checked ? "checked" : ""} />
                <div>
                  <div style="font-weight:600;">${esc(p.name)}</div>
                  <div class="muted" style="font-size:12px;">${esc(p.description)}</div>
                </div>
              </label>`;
          })
          .join("");

        const tasksHtml = tasks
          .map((t) => {
            const checked = (cfg.tasks || []).includes(t.id);
            return `
              <label class="user-task-row">
                <input type="checkbox" data-user="${esc(u.username)}" data-task="${esc(t.id)}" ${checked ? "checked" : ""} />
                <div>
                  <div style="font-weight:600;">${esc(t.name)}</div>
                  <div class="muted" style="font-size:12px;">${esc(t.description)}</div>
                </div>
              </label>`;
          })
          .join("");

        const overridesHtml = osTweaks
          .filter((tw) => tw.supports_user_override)
          .map((tw) => {
            const sysOn = Boolean(appState.systemTweaks[tw.id]);
            const cur = (cfg.tweak_overrides && cfg.tweak_overrides[tw.id]) || "inherit";
            return `
              <div class="override-row">
                <span>${esc(tw.name)}</span>
                <div class="tri-seg">
                  <button type="button" class="tri-btn ${cur === "inherit" ? "active" : ""}" data-ov-user="${esc(u.username)}" data-ov-id="${esc(tw.id)}" data-val="inherit">Inherit (${sysOn ? "On" : "Off"})</button>
                  <button type="button" class="tri-btn ${cur === "enable" ? "active" : ""}" data-ov-user="${esc(u.username)}" data-ov-id="${esc(tw.id)}" data-val="enable">On</button>
                  <button type="button" class="tri-btn ${cur === "disable" ? "active" : ""}" data-ov-user="${esc(u.username)}" data-ov-id="${esc(tw.id)}" data-val="disable">Off</button>
                </div>
              </div>`;
          })
          .join("");

        const drawerHtml =
          drawer === "rename"
            ? `<div class="user-inline-drawer">
                 <input type="text" data-rename-input="${esc(u.username)}" value="${esc(shownName)}" placeholder="Shown name" />
                 <button type="button" class="btn btn-primary btn-sm" data-rename-save="${esc(u.username)}">Save Name</button>
                 <button type="button" class="btn btn-ghost btn-sm" data-drawer-close="${esc(u.username)}">Cancel</button>
               </div>`
            : drawer === "password"
            ? `<div class="user-inline-drawer">
                 <input type="text" class="secret-input" data-pw1-input="${esc(u.username)}" placeholder="New password" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" />
                 <input type="text" class="secret-input" data-pw2-input="${esc(u.username)}" placeholder="Confirm password" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" />
                 <button type="button" class="btn btn-primary btn-sm" data-pw-save="${esc(u.username)}">Set Password</button>
                 <button type="button" class="btn btn-ghost btn-sm" data-drawer-close="${esc(u.username)}">Cancel</button>
               </div>`
            : "";

        const sshBlockHtml = sshInfo
          ? sshInfo.exists
            ? `<div class="ssh-box">
                 <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                   <span class="pill pill-green">✓ SSH Public Key Ready</span>
                   <button type="button" class="btn btn-ghost btn-sm" data-copy-ssh="${esc(u.username)}">Copy Public Key</button>
                 </div>
                 <div class="ssh-pub-preview">${esc(sshInfo.public_key)}</div>
               </div>`
            : `<div class="ssh-box" style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                 <span class="muted" style="font-size:12px;">${sshInfo.profile_missing ? "Profile not initialized yet (log in once first)." : "No Ed25519 SSH key found for this user."}</span>
                 <button type="button" class="btn btn-primary btn-sm" data-gen-ssh="${esc(u.username)}" ${sshInfo.profile_missing ? "disabled" : ""}>Generate Ed25519 Key</button>
               </div>`
          : `<div class="ssh-box" style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
               <span class="muted" style="font-size:12px;">Ed25519 SSH Key (for GitHub / GitLab)</span>
               <button type="button" class="btn btn-ghost btn-sm" data-check-ssh="${esc(u.username)}">Check / Generate Key</button>
             </div>`;

        const adminLocked = isAdminLocked();
        const lockAttr = adminLocked ? 'disabled title="Enter your admin password at the top first"' : "";
        const bodyHtml = isExpanded
          ? `
            <div class="user-card-body">
              <div class="user-card-actions" style="margin-bottom:4px;">
                <button type="button" class="btn btn-ghost btn-sm" data-drawer-open="rename" data-drawer-user="${esc(u.username)}" ${lockAttr}>Name</button>
                <button type="button" class="btn btn-ghost btn-sm" data-drawer-open="password" data-drawer-user="${esc(u.username)}" ${lockAttr}>Password</button>
                <button type="button" class="btn btn-ghost btn-sm" data-toggle-role="${esc(u.username)}" data-target-admin="${u.is_admin ? "0" : "1"}" ${u.protected ? "disabled title='Cannot change role of protected/active admin'" : lockAttr}>${u.is_admin ? "Make Standard" : "Make Admin"}</button>
                <button type="button" class="btn btn-danger btn-sm" data-delete-user="${esc(u.username)}" ${u.protected ? "disabled title='Protected or active admin account'" : lockAttr}>Delete</button>
              </div>

              ${drawerHtml}

              <div class="user-sub-section">
                <div class="user-sub-title">User Picture (Avatar)</div>
                <div class="wallpaper-row">
                  ${avThumbHtml}
                  <input type="text" class="wallpaper-input" data-avatar-user="${esc(u.username)}" placeholder="${esc(avPlaceholder)}" value="${esc(cfg.avatar_path || "")}" />
                  <button type="button" class="btn btn-ghost btn-sm" data-browse-av="${esc(u.username)}">Browse…</button>
                  <button type="button" class="btn btn-ghost btn-sm" data-apply-av="${esc(u.username)}" ${adminLocked ? 'disabled title="Enter your admin password at the top first (or queue for Step 3)"' : 'title="Apply user picture immediately"'}>${adminLocked ? "🔒 Apply" : "Apply"}</button>
                </div>
              </div>

              <div class="user-sub-section">
                <div class="user-sub-title">Wallpaper</div>
                <div class="wallpaper-row">
                  ${wpThumbHtml}
                  <input type="text" class="wallpaper-input" data-wallpaper-user="${esc(u.username)}" placeholder="${esc(wpPlaceholder)}" value="${esc(cfg.wallpaper_path || "")}" />
                  <button type="button" class="btn btn-ghost btn-sm" data-browse-wp="${esc(u.username)}">Browse…</button>
                  <button type="button" class="btn btn-ghost btn-sm" data-apply-wp="${esc(u.username)}" ${adminLocked ? 'disabled title="Enter your admin password at the top first (or queue for Step 3)"' : 'title="Apply wallpaper immediately for this user"'}>${adminLocked ? "🔒 Apply" : "Apply"}</button>
                </div>
              </div>

              <div class="user-sub-section">
                <div class="user-sub-title">User Setup Scripts</div>
                <div class="user-tasks-list" style="margin-top:0;">${tasksHtml}</div>
              </div>

              ${
                privacyHtml
                  ? `<details class="user-details">
                       <summary>
                         <span>Privacy &amp; First-Login Onboarding ${privCount > 0 ? `<span class="pill pill-green" style="margin-left:6px;">${privCount}/${privacyOpts.length} hardened</span>` : '<span class="pill pill-muted" style="margin-left:6px;">OS default</span>'}</span>
                       </summary>
                       <div class="user-details-body">
                         <div class="privacy-toolbar">
                           <span class="muted" style="font-size:12px;">Skip first-login wizards &amp; disable tracking options:</span>
                           <div class="privacy-toolbar-btns">
                             <button type="button" class="btn btn-ghost btn-sm" data-priv-all="${esc(u.username)}">Disable All</button>
                             <button type="button" class="btn btn-primary btn-sm" data-priv-apply="${esc(u.username)}" ${adminLocked ? 'disabled title="Enter your admin password at the top first (or queue for Step 3)"' : 'title="Apply checked privacy options immediately for this user"'}>${adminLocked ? "🔒 Apply Now" : "Apply Now"}</button>
                           </div>
                         </div>
                         <div class="user-tasks-list" style="margin-top:0;">${privacyHtml}</div>
                       </div>
                     </details>`
                  : ""
              }

              <details class="user-details" ${gitConfigured || sshInfo ? "open" : ""}>
                <summary>
                  <span>Git Identity &amp; SSH Key ${gitConfigured ? '<span class="pill pill-accent" style="margin-left:6px;">Configured</span>' : ""}</span>
                </summary>
                <div class="user-details-body">
                  <div class="git-id-grid">
                    <input type="text" class="wallpaper-input" style="margin-top:0;" data-git-name="${esc(u.username)}" placeholder="git user.name (e.g. Alex)" value="${esc(cfg.git_name || "")}" />
                    <input type="email" class="wallpaper-input" style="margin-top:0;" data-git-email="${esc(u.username)}" placeholder="git user.email" value="${esc(cfg.git_email || "")}" />
                  </div>
                  ${sshBlockHtml}
                </div>
              </details>

              ${
                overridesHtml
                  ? `<details class="user-details" ${customOvCount > 0 ? "open" : ""}>
                       <summary>
                         <span>OS Tweak Overrides ${customOvCount > 0 ? `<span class="pill pill-accent" style="margin-left:6px;">${customOvCount} customized</span>` : '<span class="pill pill-muted" style="margin-left:6px;">Inheriting system</span>'}</span>
                       </summary>
                       <div class="user-details-body">${overridesHtml}</div>
                     </details>`
                  : ""
              }
            </div>`
          : "";

        return `
          <div class="user-card ${isExpanded ? "" : "collapsed"}">
            <div class="user-card-header" data-toggle-user-card="${esc(u.username)}" role="button" tabindex="0" aria-expanded="${isExpanded ? "true" : "false"}">
              <div class="user-identity">
                <div class="user-avatar">${headerAvatarHtml}</div>
                <div>
                  <div style="font-weight:700; font-size:14.5px;">
                    ${esc(shownName)}
                    ${shownName !== u.username ? `<span class="muted" style="font-weight:400;">(@${esc(u.username)})</span>` : ""}
                    ${u.is_current ? '<span class="pill pill-accent">Current</span>' : ""}
                  </div>
                  <div style="display:flex; gap:6px; margin-top:3px; flex-wrap:wrap; align-items:center;">
                    <span class="pill ${u.is_admin ? "pill-amber" : "pill-green"}">${u.is_admin ? "Admin" : "Standard User"}</span>
                    ${summaryBits.length ? `<span class="pill pill-muted">${esc(summaryBits.join(" · "))}</span>` : `<span class="muted" style="font-size:11.5px;">Click to configure</span>`}
                  </div>
                </div>
              </div>
              <span class="user-card-chevron" aria-hidden="true">▸</span>
            </div>
            ${bodyHtml}
          </div>`;
      })
      .join("");

    // Bind card collapse/expand header toggle
    container.querySelectorAll("[data-toggle-user-card]").forEach((hdr) => {
      const toggle = () => {
        const u = hdr.dataset.toggleUserCard;
        if (appState.expandedUsers.has(u)) appState.expandedUsers.delete(u);
        else appState.expandedUsers.add(u);
        renderUsers();
      };
      hdr.addEventListener("click", toggle);
      hdr.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggle();
        }
      });
    });

    // Bind inline account management drawers (Rename / Reset Password)
    container.querySelectorAll("[data-drawer-open]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const u = btn.dataset.drawerUser;
        const kind = btn.dataset.drawerOpen;
        appState.openUserDrawer[u] = appState.openUserDrawer[u] === kind ? null : kind;
        renderUsers();
      });
    });

    container.querySelectorAll("[data-drawer-close]").forEach((btn) => {
      btn.addEventListener("click", () => {
        appState.openUserDrawer[btn.dataset.drawerClose] = null;
        renderUsers();
      });
    });

    container.querySelectorAll("[data-rename-save]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const u = btn.dataset.renameSave;
        const val = container.querySelector(`[data-rename-input="${CSS.escape(u)}"]`)?.value.trim() || "";
        if (!val) {
          toast("Shown name cannot be empty", "err");
          return;
        }
        btn.disabled = true;
        try {
          const res = await api("/api/users/set-display-name", "POST", { username: u, display_name: val });
          appState.data.users = res.users;
          if (appState.userConfigs[u]) appState.userConfigs[u].display_name = val;
          appState.openUserDrawer[u] = null;
          renderUsers();
          toast(`Updated shown name for "${u}"`);
          setImmediateStatus("ok", `Updated shown name for "${u}" to "${val}"`);
        } catch (err) {
          toast(`Rename failed: ${err.message}`, "err");
          setImmediateStatus("err", `Rename "${u}": ${err.message}`);
          btn.disabled = false;
        }
      });
    });

    initSecretInputs(container);

    container.querySelectorAll("[data-pw-save]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const u = btn.dataset.pwSave;
        const p1 = getSecretValue(container.querySelector(`[data-pw1-input="${CSS.escape(u)}"]`));
        const p2 = getSecretValue(container.querySelector(`[data-pw2-input="${CSS.escape(u)}"]`));
        if (!p1) {
          toast("Password cannot be empty", "err");
          return;
        }
        if (p1 !== p2) {
          toast("Passwords do not match", "err");
          return;
        }
        btn.disabled = true;
        try {
          await api("/api/users/set-password", "POST", { username: u, password: p1 });
          appState.openUserDrawer[u] = null;
          renderUsers();
          toast(`Password updated for "${u}"`);
          setImmediateStatus("ok", `Password updated for "${u}"`);
        } catch (err) {
          toast(`Password update failed: ${err.message}`, "err");
          setImmediateStatus("err", `Password update for "${u}": ${err.message}`);
          btn.disabled = false;
        }
      });
    });

    // Bind per-user tasks
    container.querySelectorAll('input[type="checkbox"][data-user]').forEach((cb) => {
      cb.addEventListener("change", () => {
        const uname = cb.dataset.user;
        const tid = cb.dataset.task;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], privacy_options: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        const arr = appState.userConfigs[uname].tasks;
        if (cb.checked && !arr.includes(tid)) arr.push(tid);
        if (!cb.checked) appState.userConfigs[uname].tasks = arr.filter((x) => x !== tid);
        const sid = userStepId(uname, tid);
        markProfileChanged(cb.checked ? [sid] : [], cb.checked ? [] : [sid]);
      });
    });

    // Bind per-user privacy options (checkboxes, Disable All, Apply Now)
    container.querySelectorAll('input[type="checkbox"][data-priv-user]').forEach((cb) => {
      cb.addEventListener("change", () => {
        const uname = cb.dataset.privUser;
        const pid = cb.dataset.privId;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], privacy_options: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        if (!Array.isArray(appState.userConfigs[uname].privacy_options)) appState.userConfigs[uname].privacy_options = [];
        const arr = appState.userConfigs[uname].privacy_options;
        if (cb.checked && !arr.includes(pid)) arr.push(pid);
        if (!cb.checked) appState.userConfigs[uname].privacy_options = arr.filter((x) => x !== pid);
        const hasPriv = appState.userConfigs[uname].privacy_options.length > 0;
        const sid = userStepId(uname, "privacy");
        markProfileChanged(hasPriv ? [sid] : [], hasPriv ? [] : [sid]);
      });
    });

    container.querySelectorAll("[data-priv-all]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const uname = btn.dataset.privAll;
        const allIds = (appState.data?.user_privacy_options || []).map((p) => p.id);
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], privacy_options: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        appState.userConfigs[uname].privacy_options = [...allIds];
        renderUsers();
        const sid = userStepId(uname, "privacy");
        markProfileChanged(allIds.length ? [sid] : [], allIds.length ? [] : [sid]);
        toast(`Selected all ${allIds.length} privacy-hardening options for "${uname}"`);
      });
    });

    container.querySelectorAll("[data-priv-apply]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.privApply;
        let opts = appState.userConfigs[uname]?.privacy_options || [];
        if (!opts.length) {
          // If none checked yet, select all and apply for convenience
          opts = (appState.data?.user_privacy_options || []).map((p) => p.id);
          if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], privacy_options: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
          appState.userConfigs[uname].privacy_options = [...opts];
        }
        btn.disabled = true;
        btn.textContent = "Applying…";
        try {
          const res = await api("/api/users/apply-privacy", "POST", { username: uname, privacy_options: opts });
          appState.cartIds.delete(userStepId(uname, "privacy"));
          if (res.profile_diff) appState.profileDiff = res.profile_diff;
          renderUsers();
          renderProfileDiffBanner();
          updateCounters();
          scheduleProfileSave();
          toast(res.message || `Privacy options applied for "${uname}"`);
          setImmediateStatus("ok", res.message || `Privacy options applied for "${uname}"`);
        } catch (err) {
          toast(`Privacy update failed: ${err.message}`, "err");
          setImmediateStatus("err", `Privacy update for "${uname}": ${err.message}`);
          btn.disabled = false;
          btn.textContent = "Apply Now";
        }
      });
    });

    // Bind per-user wallpaper path + Apply Now
    container.querySelectorAll("[data-wallpaper-user]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const uname = inp.dataset.wallpaperUser;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], wallpaper_path: "", tweak_overrides: {} };
        appState.userConfigs[uname].wallpaper_path = inp.value;
        const sid = userStepId(uname, "wallpaper");
        const hasVal = Boolean(inp.value.trim());
        markProfileChanged(hasVal ? [sid] : [], hasVal ? [] : [sid]);
      });
      inp.addEventListener("change", async () => {
        const uname = inp.dataset.wallpaperUser;
        const val = (inp.value || "").trim();
        if (!val || val.startsWith("assets/")) return;
        try {
          const res = await api("/api/profile/import-asset", "POST", { kind: "wallpaper", username: uname, source_path: val });
          if (res && res.asset_rel && appState.userConfigs[uname]) {
            appState.userConfigs[uname].wallpaper_path = res.asset_rel;
            renderUsers();
            scheduleProfileSave();
            toast(`Copied wallpaper into profile folder (${res.asset_rel})`);
          }
        } catch {}
      });
    });

    container.querySelectorAll("[data-apply-wp]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.applyWp;
        let wpath = (appState.userConfigs[uname]?.wallpaper_path || "").trim();
        if (!wpath) {
          toast("Enter a local image file path first", "err");
          return;
        }
        btn.disabled = true;
        btn.textContent = "Applying…";
        try {
          if (!wpath.startsWith("assets/")) {
            try {
              const imp = await api("/api/profile/import-asset", "POST", { kind: "wallpaper", username: uname, source_path: wpath });
              if (imp && imp.asset_rel) {
                wpath = imp.asset_rel;
                if (appState.userConfigs[uname]) appState.userConfigs[uname].wallpaper_path = wpath;
              }
            } catch {}
          }
          const res = await api("/api/users/set-wallpaper", "POST", { username: uname, wallpaper_path: wpath });
          appState.cartIds.delete(userStepId(uname, "wallpaper"));
          if (res.profile_diff) appState.profileDiff = res.profile_diff;
          renderUsers();
          renderProfileDiffBanner();
          updateCounters();
          scheduleProfileSave();
          toast(res.message || `Wallpaper applied for "${uname}"`);
          setImmediateStatus("ok", res.message || `Wallpaper applied for "${uname}"`);
        } catch (err) {
          toast(`Wallpaper failed: ${err.message}`, "err");
          setImmediateStatus("err", `Wallpaper for "${uname}": ${err.message}`);
        } finally {
          btn.disabled = false;
          btn.textContent = "Apply";
        }
      });
    });

    // Bind per-user OS tweak overrides
    container.querySelectorAll("[data-ov-user]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const uname = btn.dataset.ovUser;
        const ovId = btn.dataset.ovId;
        const val = btn.dataset.val;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], wallpaper_path: "", tweak_overrides: {} };
        if (!appState.userConfigs[uname].tweak_overrides) appState.userConfigs[uname].tweak_overrides = {};
        if (val === "inherit") delete appState.userConfigs[uname].tweak_overrides[ovId];
        else appState.userConfigs[uname].tweak_overrides[ovId] = val;
        renderUsers();
        const hasOv = Object.values(appState.userConfigs[uname].tweak_overrides || {}).some((v) => v === "enable" || v === "disable");
        const sid = userStepId(uname, "overrides");
        markProfileChanged(hasOv ? [sid] : [], hasOv ? [] : [sid]);
      });
    });

    // Bind Admin <-> Standard Role Toggle
    container.querySelectorAll("[data-toggle-role]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.toggleRole;
        const makeAdmin = btn.dataset.targetAdmin === "1";
        if (!confirm(`Change "${uname}" to ${makeAdmin ? "Administrator" : "Standard User"}?`)) return;
        btn.disabled = true;
        try {
          const res = await api("/api/users/set-role", "POST", { username: uname, is_admin: makeAdmin });
          appState.data.users = res.users;
          renderUsers();
          toast(res.message || `Updated role for "${uname}"`);
          setImmediateStatus("ok", res.message || `Updated role for "${uname}"`);
        } catch (err) {
          toast(`Role change failed: ${err.message}`, "err");
          setImmediateStatus("err", `Role change for "${uname}": ${err.message}`);
          btn.disabled = false;
        }
      });
    });

    // Bind Git Identity inputs
    const syncGitChanged = (uname) => {
      const c = appState.userConfigs[uname] || {};
      const hasGit = Boolean((c.git_name || "").trim() || (c.git_email || "").trim());
      const sid = userStepId(uname, "git");
      markProfileChanged(hasGit ? [sid] : [], hasGit ? [] : [sid]);
    };
    container.querySelectorAll("[data-git-name]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const uname = inp.dataset.gitName;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        appState.userConfigs[uname].git_name = inp.value;
        syncGitChanged(uname);
      });
    });
    container.querySelectorAll("[data-git-email]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const uname = inp.dataset.gitEmail;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        appState.userConfigs[uname].git_email = inp.value;
        syncGitChanged(uname);
      });
    });

    // Bind SSH Key Check / Generate / Copy
    container.querySelectorAll("[data-check-ssh]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.checkSsh;
        btn.disabled = true;
        try {
          appState.sshKeyCache[uname] = await api(`/api/users/ssh-key?username=${encodeURIComponent(uname)}`);
          renderUsers();
        } catch (err) {
          toast(`SSH check failed: ${err.message}`, "err");
          btn.disabled = false;
        }
      });
    });
    container.querySelectorAll("[data-gen-ssh]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.genSsh;
        const email = (appState.userConfigs[uname]?.git_email || "").trim();
        btn.disabled = true;
        btn.textContent = "Generating…";
        try {
          appState.sshKeyCache[uname] = await api("/api/users/ssh-key/generate", "POST", { username: uname, email });
          renderUsers();
          toast(`Generated Ed25519 SSH key for "${uname}"`);
          setImmediateStatus("ok", `Generated Ed25519 SSH key for "${uname}"`);
        } catch (err) {
          toast(`SSH generation failed: ${err.message}`, "err");
          setImmediateStatus("err", `SSH key for "${uname}": ${err.message}`);
          btn.disabled = false;
          btn.textContent = "Generate Ed25519 Key";
        }
      });
    });
    container.querySelectorAll("[data-copy-ssh]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.copySsh;
        const pub = appState.sshKeyCache[uname]?.public_key || "";
        if (!pub) return;
        try {
          await navigator.clipboard.writeText(pub);
          toast(`Copied SSH public key for "${uname}" to clipboard`);
        } catch {
          toast("Clipboard copy blocked by browser — select text manually", "err");
        }
      });
    });

    // Bind per-user avatar path + Apply Now
    container.querySelectorAll("[data-avatar-user]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const uname = inp.dataset.avatarUser;
        if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
        appState.userConfigs[uname].avatar_path = inp.value;
        const sid = userStepId(uname, "avatar");
        const hasVal = Boolean(inp.value.trim());
        markProfileChanged(hasVal ? [sid] : [], hasVal ? [] : [sid]);
      });
      inp.addEventListener("change", async () => {
        const uname = inp.dataset.avatarUser;
        const val = (inp.value || "").trim();
        if (!val || val.startsWith("assets/")) return;
        try {
          const res = await api("/api/profile/import-asset", "POST", { kind: "avatar", username: uname, source_path: val });
          if (res && res.asset_rel && appState.userConfigs[uname]) {
            appState.userConfigs[uname].avatar_path = res.asset_rel;
            renderUsers();
            scheduleProfileSave();
            toast(`Copied user picture into profile folder (${res.asset_rel})`);
          }
        } catch {}
      });
    });

    container.querySelectorAll("[data-apply-av]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const uname = btn.dataset.applyAv;
        let apath = (appState.userConfigs[uname]?.avatar_path || "").trim();
        if (!apath) {
          toast("Select or enter a local image file path first", "err");
          return;
        }
        btn.disabled = true;
        btn.textContent = "Applying…";
        try {
          if (!apath.startsWith("assets/")) {
            try {
              const imp = await api("/api/profile/import-asset", "POST", { kind: "avatar", username: uname, source_path: apath });
              if (imp && imp.asset_rel) {
                apath = imp.asset_rel;
                if (appState.userConfigs[uname]) appState.userConfigs[uname].avatar_path = apath;
              }
            } catch {}
          }
          const res = await api("/api/users/set-avatar", "POST", { username: uname, avatar_path: apath });
          if (res.users) appState.data.users = res.users;
          appState.cartIds.delete(userStepId(uname, "avatar"));
          if (res.profile_diff) appState.profileDiff = res.profile_diff;
          renderUsers();
          renderProfileDiffBanner();
          updateCounters();
          scheduleProfileSave();
          toast(res.message || `User picture updated for "${uname}"`);
          setImmediateStatus("ok", res.message || `User picture updated for "${uname}"`);
        } catch (err) {
          toast(`User picture failed: ${err.message}`, "err");
          setImmediateStatus("err", `User picture for "${uname}": ${err.message}`);
          btn.disabled = false;
          btn.textContent = "Apply";
        }
      });
    });

    // Bind Browse Wallpaper / Avatar modal buttons
    container.querySelectorAll("[data-browse-av]").forEach((btn) => {
      btn.addEventListener("click", () => openWallpaperPicker(btn.dataset.browseAv, "", "avatar"));
    });
    container.querySelectorAll("[data-browse-wp]").forEach((btn) => {
      btn.addEventListener("click", () => openWallpaperPicker(btn.dataset.browseWp, "", "wallpaper"));
    });

    // Bind Delete User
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
          const prefix = `user_${osStepPrefix()}_${uname}_`;
          for (const cid of Array.from(appState.cartIds)) {
            if (cid.startsWith(prefix)) appState.cartIds.delete(cid);
          }
          renderUsers();
          updateCounters();
          saveProfileNow();
          toast(`Deleted user "${uname}"`);
          setImmediateStatus("ok", `Deleted user "${uname}"`);
        } catch (err) {
          toast(`Delete failed: ${err.message}`, "err");
          setImmediateStatus("err", `Delete user "${uname}": ${err.message}`);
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

  const clearCompletedStepsFromQueue = (steps) => {
    let cleared = 0;
    for (const s of steps || []) {
      if (s && s.status === "done" && s.id) {
        if (appState.cartIds.delete(s.id)) cleared += 1;
      }
    }
    return cleared;
  };

  const removePlanStep = (step) => {
    if (!step || !step.id) return;
    // Remove ONLY from this run's To-Do Queue (cart), keeping the setting saved in the profile
    appState.cartIds.delete(step.id);
    renderProfileDiffBanner();
    renderSystemTweaks();
    renderDockConfig();
    renderCatalog();
    updateCounters();
    refreshPlan();
    toast(`Removed "${step.title}" from queue (still saved in profile)`);
  };

  const renderPlanAndJob = () => {
    const running = appState.job.running;
    const hasJobSteps = appState.job.steps && appState.job.steps.length > 0;
    const showJobView = running || (hasJobSteps && appState.viewingFinishedRun);
    const list = showJobView ? appState.job.steps : appState.planSteps;
    const isLive = showJobView;

    const adminLocked = isAdminLocked();
    const adminStepsInPlan = appState.planSteps.filter((s) => s.needs_admin !== false).length;
    const lockedForPlan = !running && !showJobView && adminLocked && adminStepsInPlan > 0;

    const startBtn = $("btnStartRun");
    startBtn.disabled = running || appState.planSteps.length === 0 || lockedForPlan;
    startBtn.textContent = lockedForPlan ? "🔒 Unlock Admin to Start" : "Start Setup";
    startBtn.title = lockedForPlan
      ? `${adminStepsInPlan} queued job(s) need administrator privileges — enter your admin password at the top first`
      : "Start executing queued jobs";

    const lockBanner = $("planAdminLockBanner");
    if (lockBanner) {
      lockBanner.classList.toggle("hidden", !lockedForPlan);
      if (lockedForPlan && $("planAdminLockText")) {
        $("planAdminLockText").textContent =
          `${adminStepsInPlan} queued job${adminStepsInPlan === 1 ? "" : "s"} require administrator privileges. Enter your admin password in the unlock bar at the top before starting (or remove admin jobs below).`;
      }
    }

    $("btnCancelRun").classList.toggle("hidden", !running);
    $("btnDownloadLog").classList.toggle("hidden", appState.logs.length === 0);

    const backToQueueBtn = $("btnBackToQueue");
    if (backToQueueBtn) {
      const canEditQueue = !running && showJobView;
      backToQueueBtn.classList.toggle("hidden", !canEditQueue);
      if (canEditQueue) {
        const qCount = computeQueueCounts().totalJobs;
        backToQueueBtn.textContent = `🛒 Edit Queue (${qCount})`;
      }
    }

    const failedSteps = (appState.job.steps || []).filter((s) => s.status === "failed" || s.status === "cancelled");
    const failedCount = failedSteps.length;
    const retryBtn = $("btnRetryFailed");
    retryBtn.classList.toggle("hidden", running || !showJobView || failedCount === 0);
    const failedNeedsAdmin = failedSteps.some((s) => s.needs_admin !== false);
    retryBtn.disabled = adminLocked && failedNeedsAdmin;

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
      $("runTitle").textContent = `To-Do Queue & Execution Plan (${list.length} job${list.length === 1 ? "" : "s"})`;
    }

    const icons = {
      queued: "○",
      running: '<span class="spinning">◌</span>',
      done: "✅",
      failed: "❌",
      cancelled: "⊘",
    };

    if (!list.length) {
      $("planList").innerHTML = `<div class="card muted">Your queue is empty. Go back to Step 1 or Step 2 to add apps, settings, Dock changes, or user tasks.</div>`;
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
                ${!isLive && adminLocked && s.needs_admin !== false ? `<span class="pill pill-amber" title="Requires admin password unlock">🔒 Admin</span>` : ""}
                <span class="pill pill-muted">${esc(s.target || "System")}</span>
                <span class="pill ${s.mode === "First Login" ? "pill-amber" : "pill-accent"}">${esc(s.mode || "Immediate")}</span>
                ${dur ? `<span class="pill pill-muted">${dur}</span>` : ""}
                ${s.exit_code != null && s.exit_code !== 0 ? `<span class="pill pill-red">exit ${s.exit_code}</span>` : ""}
                ${!isLive ? `<button type="button" class="btn-plan-remove" data-remove-plan-idx="${idx}" title="Remove this job from queue">✕ Remove</button>` : ""}
              </div>
            </div>
            ${appState.showCommands && s.command_preview ? `<div class="plan-cmd">${esc(s.command_preview)}</div>` : ""}
          </div>`;
      })
      .join("");

    if (!isLive) {
      $("planList").querySelectorAll("[data-remove-plan-idx]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const idx = Number(btn.dataset.removePlanIdx);
          removePlanStep(appState.planSteps[idx]);
        });
      });
    }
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

  const computeQueueCounts = () => {
    const data = appState.data;
    if (!data) return { sysSteps: 0, userSteps: 0, userConfigsActive: 0, totalJobs: 0, estMb: 0 };
    const items = data.catalog || [];
    const cart = appState.cartIds;

    let userSteps = 0;
    const activeUserSet = new Set();
    const userPrefixRe = /^user_(?:win|lin|mac)_([^_]+)_/;
    for (const sid of cart) {
      if (String(sid).startsWith("user_")) {
        userSteps += 1;
        const m = userPrefixRe.exec(String(sid));
        if (m) activeUserSet.add(m[1]);
      }
    }
    const totalJobs = cart.size;
    const sysSteps = Math.max(0, totalJobs - userSteps);

    let estMb = 0;
    for (const i of items) {
      if (cart.has(i.id)) estMb += i.est_mb || 0;
    }

    return { sysSteps, userSteps, userConfigsActive: activeUserSet.size, totalJobs, estMb };
  };

  const updateCounters = () => {
    if (!appState.data) return;
    const { sysSteps, userSteps, userConfigsActive, totalJobs, estMb } = computeQueueCounts();

    $("badgeApps").textContent = String(sysSteps);
    $("badgeUsers").textContent = String(userSteps);
    $("badgePlan").textContent = String(totalJobs);

    // Update bottom-right shopping-cart style Queue button
    const cartBtn = $("btnQueueCart");
    const cartCountEl = $("queueCartCount");
    if (cartBtn && cartCountEl) {
      cartCountEl.textContent = String(totalJobs);
      cartBtn.classList.toggle("has-items", totalJobs > 0);
      cartBtn.title = totalJobs
        ? `${totalJobs} queued To-Do job${totalJobs === 1 ? "" : "s"} — click to review, remove items, or run`
        : "No queued To-Do jobs yet — click to view Review & Run";
      if (appState.lastQueueCount !== null && appState.lastQueueCount !== totalJobs) {
        cartBtn.classList.remove("cart-bump");
        void cartBtn.offsetWidth;
        cartBtn.classList.add("cart-bump");
      }
      appState.lastQueueCount = totalJobs;
    }

    const finished = appState.job && !appState.job.running && appState.job.finished_at && !appState.completionDismissed;
    if (!finished && !appState.immediateFeedback) {
      const diff = appState.profileDiff;
      if (totalJobs === 0 && diff && diff.total_desired > 0 && diff.pending_count === 0) {
        $("bottomSummary").textContent = `All ${diff.total_desired} profile setting${diff.total_desired === 1 ? "" : "s"} in sync ✓`;
      } else if (totalJobs === 0 && diff && diff.pending_count > 0) {
        $("bottomSummary").textContent = `0 queued jobs · ${diff.pending_count} profile diff${diff.pending_count === 1 ? "" : "s"} not yet applied (see banner above)`;
      } else {
        const dockPins = (appState.dockConfig.enabled && appState.dockConfig.add_terminal ? 1 : 0) + appState.pinnedIds.size + appState.dockConfig.add_paths.size;
        const dockRems = appState.dockConfig.enabled ? appState.dockConfig.remove_items.size : 0;
        const dockTxt = appState.dockConfig.enabled && (dockPins || dockRems)
          ? ` · 📌 ${dockPins} pin / ${dockRems} rm`
          : "";
        $("bottomSummary").textContent =
          `${totalJobs} queued job${totalJobs === 1 ? "" : "s"} (${sysSteps} system · ${userSteps} user across ${userConfigsActive} account${userConfigsActive === 1 ? "" : "s"})${dockTxt} · ~${formatMB(estMb)}`;
      }
    }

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
    const pNameEl = $("profileNameInput");
    if (pNameEl && document.activeElement !== pNameEl) {
      pNameEl.value = appState.profileName || "Default Profile";
    }
    renderProfileDiffBanner();
    renderSnapSection();
    renderSystemTweaks();
    renderDockConfig();
    $("inputTerminalDefaultDir").value = appState.terminalDefaultDir || "";
    const defSharedDir = appState.data?.system?.default_shared_dir || "/shared";
    if (!appState.sharedWritableDir) appState.sharedWritableDir = defSharedDir;
    const sharedInp = $("inputSharedWritableDir");
    if (sharedInp) {
      sharedInp.placeholder = defSharedDir;
      if (document.activeElement !== sharedInp) sharedInp.value = appState.sharedWritableDir;
    }
    const sharedChk = $("chkQueueSharedWritableDir");
    if (sharedChk) sharedChk.checked = Boolean(appState.sharedWritableDirEnabled);
    renderCatalog();
    renderUsers();
    renderPowerControls();
    renderSavedLogs();
    renderCompletionBanner();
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
      renderCompletionBanner();
    });

    es.addEventListener("run_started", (e) => {
      appState.job = JSON.parse(e.data);
      appState.viewingSavedLog = null;
      appState.powerCountdown = null;
      appState.completionDismissed = false;
      appState.immediateFeedback = null;
      appState.viewingFinishedRun = true;
      appState.logs = [];
      renderPowerControls();
      renderLogs();
      renderPlanAndJob();
      renderCompletionBanner();
      refreshSavedLogs();
    });

    es.addEventListener("step_update", (e) => {
      const { index, step } = JSON.parse(e.data);
      if (appState.job.steps && appState.job.steps[index]) {
        appState.job.steps[index] = step;
        if (step && step.status === "done" && step.id) {
          appState.cartIds.delete(step.id);
          updateCounters();
        }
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

    es.addEventListener("update_status", (e) => {
      appState.updateInfo = JSON.parse(e.data);
      renderUpdateButton();
    });

    es.addEventListener("run_finished", async (e) => {
      appState.job = JSON.parse(e.data);
      clearCompletedStepsFromQueue(appState.job.steps || []);
      appState.completionDismissed = false;
      appState.viewingFinishedRun = true;
      renderAll();
      renderPlanAndJob();
      renderLogs();
      renderCompletionBanner();
      await refreshSavedLogs();
      toast("Setup finished — completed jobs cleared from queue");
      await doRescan(true, true);
    });
  };

  // --- Visual Image File Picker Modal (Wallpaper & User Picture) ---
  const openWallpaperPicker = async (username, dir = "", mode = "wallpaper") => {
    appState.wpPickerTargetUser = username;
    appState.wpPickerMode = mode === "avatar" ? "avatar" : "wallpaper";
    $("wpModalTitle").textContent = appState.wpPickerMode === "avatar" ? "Select User Picture (Avatar)" : "Select Wallpaper Image";
    $("wpModal").classList.remove("hidden");
    await loadWallpaperDir(dir);
  };

  const loadWallpaperDir = async (dir = "") => {
    try {
      const data = await api(`/api/files/browse?dir=${encodeURIComponent(dir)}`);
      $("wpModalPath").textContent = data.cwd || "";

      const rootsHtml = (data.roots || [])
        .map((r) => `<button type="button" class="chip" data-wp-nav="${esc(r.path)}">${esc(r.label)}</button>`)
        .join("");
      const upBtn = data.parent ? `<button type="button" class="chip" data-wp-nav="${esc(data.parent)}">↑ Up</button>` : "";
      $("wpModalRoots").innerHTML = upBtn + rootsHtml;

      $("wpModalDirs").innerHTML = (data.dirs || [])
        .map((d) => `<button type="button" class="btn btn-ghost btn-sm" data-wp-nav="${esc(d.path)}">📁 ${esc(d.name)}</button>`)
        .join("");

      const imgs = data.images || [];
      $("wpModalImages").innerHTML = imgs.length
        ? imgs
            .map(
              (img) => `
              <div class="wp-pick-tile" data-wp-pick="${esc(img.path)}" title="${esc(img.name)} (${esc(img.size_human)})">
                <img src="/api/files/image?path=${encodeURIComponent(img.path)}&token=${encodeURIComponent(TOKEN)}" loading="lazy" alt="${esc(img.name)}" />
                <div class="wp-pick-caption">${esc(img.name)}</div>
              </div>`
            )
            .join("")
        : `<div class="muted" style="grid-column:1/-1; padding:24px 4px;">No images (.jpg, .png, .webp, .bmp) in this folder. Pick a folder above.</div>`;

      $("wpModal").querySelectorAll("[data-wp-nav]").forEach((b) => {
        b.addEventListener("click", () => loadWallpaperDir(b.dataset.wpNav));
      });
      $("wpModal").querySelectorAll("[data-wp-pick]").forEach((tile) => {
        tile.addEventListener("click", async () => {
          const uname = appState.wpPickerTargetUser;
          const srcPath = tile.dataset.wpPick;
          if (uname && srcPath) {
            if (!appState.userConfigs[uname]) appState.userConfigs[uname] = { display_name: uname, tasks: [], avatar_path: "", wallpaper_path: "", git_name: "", git_email: "", tweak_overrides: {} };
            let finalPath = srcPath;
            try {
              const imp = await api("/api/profile/import-asset", "POST", {
                kind: appState.wpPickerMode,
                username: uname,
                source_path: srcPath,
              });
              if (imp && imp.asset_rel) finalPath = imp.asset_rel;
            } catch {}
            if (appState.wpPickerMode === "avatar") {
              appState.userConfigs[uname].avatar_path = finalPath;
            } else {
              appState.userConfigs[uname].wallpaper_path = finalPath;
            }
            markProfileChanged([userStepId(uname, appState.wpPickerMode)]);
            renderUsers();
            if (finalPath.startsWith("assets/")) {
              toast(`Imported image into profile folder (${finalPath})`);
            }
          }
          $("wpModal").classList.add("hidden");
        });
      });
    } catch (err) {
      toast(`Failed to browse folder: ${err.message}`, "err");
    }
  };

  // --- Actions ---
  const doRescan = async (preserveSelections = true, silentStatus = false) => {
    $("rescanIcon").classList.add("spinning");
    $("btnRescan").disabled = true;
    try {
      const snap = await api("/api/scan", "POST", {});
      appState.data = snap;
      appState.savedLogs = snap.saved_logs || [];
      appState.logsDir = snap.logs_dir || appState.logsDir;
      appState.profileDiff = snap.profile_diff || null;
      pruneCartAgainstDiff(appState.profileDiff, true);
      initSystemTweaksDefaults(snap.os_tweaks || []);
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
      if (!silentStatus) setImmediateStatus("ok", "System re-scan complete");
    } catch (err) {
      toast(`Scan failed: ${err.message}`, "err");
      if (!silentStatus) setImmediateStatus("err", `System scan: ${err.message}`);
    } finally {
      $("rescanIcon").classList.remove("spinning");
      $("btnRescan").disabled = false;
    }
  };

  const bindEvents = () => {
    $("btnTheme").addEventListener("click", toggleTheme);
    $("btnRescan").addEventListener("click", () => doRescan(true));
    $("btnPostRescan").addEventListener("click", () => doRescan(true));

    $("profileNameInput")?.addEventListener("input", (e) => {
      appState.profileName = e.target.value.slice(0, 64);
      scheduleProfileSave();
    });
    $("profileNameInput")?.addEventListener("blur", (e) => {
      const cleaned = (e.target.value || "").trim().slice(0, 64) || "Default Profile";
      appState.profileName = cleaned;
      e.target.value = cleaned;
      scheduleProfileSave();
    });
    $("profileNameInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        e.target.blur();
      }
    });

    $("btnWpModalClose").addEventListener("click", () => $("wpModal").classList.add("hidden"));
    $("wpModal").addEventListener("click", (e) => {
      if (e.target === $("wpModal")) $("wpModal").classList.add("hidden");
    });

    $("btnToggleAllUsers").addEventListener("click", () => {
      const users = appState.data?.users || [];
      const allOpen = users.length > 0 && users.every((u) => appState.expandedUsers.has(u.username));
      appState.expandedUsers.clear();
      if (!allOpen) {
        for (const u of users) appState.expandedUsers.add(u.username);
      }
      renderUsers();
    });

    $("btnUpgradeApps").addEventListener("click", async () => {
      if (appState.job.running) {
        toast("A setup job is already running", "err");
        return;
      }
      if (!confirm("Upgrade all currently installed apps on this machine now?")) return;
      try {
        const res = await api("/api/upgrade-all", "POST", {
          post_action: appState.postAction,
          power_only_on_success: appState.powerOnlyOnSuccess,
        });
        appState.job = res.job;
        appState.viewingFinishedRun = true;
        appState.immediateFeedback = null;
        setStep(3);
        renderPlanAndJob();
        toast("Upgrading all installed apps…");
      } catch (err) {
        toast(`Upgrade failed: ${err.message}`, "err");
      }
    });

    $("btnDesktopIcon").addEventListener("click", async () => {
      const btn = $("btnDesktopIcon");
      btn.disabled = true;
      try {
        const res = await api("/api/app/create-desktop-icon", "POST", {});
        if (appState.data?.system) appState.data.system.desktop_icon_exists = Boolean(res.desktop_icon_exists);
        renderSystemHeader();
        toast(res.message || "Desktop icon created");
        setImmediateStatus("ok", res.message || "Desktop launcher icon created");
      } catch (err) {
        toast(`Desktop icon failed: ${err.message}`, "err");
        setImmediateStatus("err", `Desktop icon: ${err.message}`);
      } finally {
        btn.disabled = false;
      }
    });

    $("btnSelfUpdate").addEventListener("click", async () => {
      const btn = $("btnSelfUpdate");
      const u = appState.updateInfo || {};
      if (!u.available) {
        btn.disabled = true;
        btn.textContent = "Checking…";
        try {
          appState.updateInfo = await api("/api/update/check", "POST", {});
          renderUpdateButton();
          toast(
            appState.updateInfo.available
              ? `Update available (${appState.updateInfo.remote_sha}): click again to install!`
              : "CrossOS Setup is already up to date"
          );
        } catch (err) {
          toast(`Update check failed: ${err.message}`, "err");
          renderUpdateButton();
        } finally {
          btn.disabled = false;
        }
        return;
      }

      if (!confirm(`Update CrossOS Setup to ${u.remote_sha}${u.remote_message ? ` ("${u.remote_message}")` : ""} and restart the web app?`)) {
        return;
      }
      btn.disabled = true;
      btn.textContent = "Updating…";
      try {
        const res = await api("/api/update/apply", "POST", {});
        toast(res.message || "Updated! Restarting Control Center…");
        setTimeout(() => window.location.reload(), 2400);
      } catch (err) {
        toast(`Self-update failed: ${err.message}`, "err");
        btn.disabled = false;
        renderUpdateButton();
      }
    });

    document.querySelectorAll(".step-tab").forEach((tab) => {
      tab.addEventListener("click", () => setStep(Number(tab.dataset.step)));
    });
    $("btnPrevStep").addEventListener("click", () => setStep(Math.max(1, appState.step - 1)));
    $("btnNextStep").addEventListener("click", () => setStep(Math.min(3, appState.step + 1)));

    // Online-shop cart Queue button (bottom-right) -> jump straight to editable Step 3 queue
    $("btnQueueCart")?.addEventListener("click", () => {
      if (!appState.job.running) appState.viewingFinishedRun = false;
      setStep(3);
    });

    $("btnBackToQueue")?.addEventListener("click", () => {
      if (!appState.job.running) {
        appState.viewingFinishedRun = false;
        refreshPlan();
      }
    });

    $("btnJumpToAdminUnlock")?.addEventListener("click", focusAdminUnlock);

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

    $("inputTerminalDefaultDir").addEventListener("input", (e) => {
      appState.terminalDefaultDir = e.target.value;
      const hasVal = Boolean(e.target.value.trim());
      markProfileChanged(hasVal ? ["apply_terminal_default_dir"] : [], hasVal ? [] : ["apply_terminal_default_dir"]);
    });

    $("inputSharedWritableDir")?.addEventListener("input", (e) => {
      appState.sharedWritableDir = e.target.value;
      const hasVal = Boolean(e.target.value.trim());
      if (appState.sharedWritableDirEnabled) {
        markProfileChanged(hasVal ? ["apply_shared_writable_dir"] : [], hasVal ? [] : ["apply_shared_writable_dir"]);
      }
    });

    $("chkQueueSharedWritableDir")?.addEventListener("change", (e) => {
      appState.sharedWritableDirEnabled = Boolean(e.target.checked);
      const hasVal = Boolean((appState.sharedWritableDir || "").trim());
      const shouldQueue = appState.sharedWritableDirEnabled && hasVal;
      markProfileChanged(shouldQueue ? ["apply_shared_writable_dir"] : [], shouldQueue ? [] : ["apply_shared_writable_dir"]);
    });

    $("btnSanitizeSharedDir")?.addEventListener("click", async () => {
      if (isAdminLocked()) {
        focusAdminUnlock();
        return;
      }
      const dirVal = ($("inputSharedWritableDir")?.value || appState.sharedWritableDir || appState.data?.system?.default_shared_dir || "").trim();
      const msgEl = $("sharedDirStatusMsg");
      if (!dirVal) {
        if (msgEl) {
          msgEl.className = "form-msg err";
          msgEl.textContent = "Please enter a directory path first.";
        }
        return;
      }
      const btn = $("btnSanitizeSharedDir");
      btn.dataset.busy = "1";
      btn.disabled = true;
      btn.textContent = "Sanitizing…";
      if (msgEl) msgEl.className = "form-msg hidden";
      try {
        const res = await api("/api/system/sanitize-shared-folder", "POST", { directory: dirVal });
        appState.sharedWritableDir = res.directory || dirVal;
        appState.sharedWritableDirEnabled = true;
        appState.cartIds.delete("apply_shared_writable_dir");
        if (res.profile_diff) appState.profileDiff = res.profile_diff;
        renderAll();
        saveProfileNow();
        if (msgEl) {
          msgEl.className = "form-msg ok";
          msgEl.textContent = res.message || `Sanitized "${dirVal}" for all logged-in users.`;
        }
        toast(res.message || `Sanitized "${dirVal}"`);
        setImmediateStatus("ok", res.message || `Sanitized shared folder "${dirVal}"`);
      } catch (err) {
        if (msgEl) {
          msgEl.className = "form-msg err";
          msgEl.textContent = err.message;
        }
        toast(`Sanitize failed: ${err.message}`, "err");
        setImmediateStatus("err", `Shared folder sanitize failed: ${err.message}`);
      } finally {
        delete btn.dataset.busy;
        renderSystemHeader();
      }
    });

    $("btnAddAllDiffs")?.addEventListener("click", () => {
      const pending = appState.profileDiff?.pending_items || [];
      let added = 0;
      for (const item of pending) {
        if (item && item.id && !appState.cartIds.has(item.id)) {
          appState.cartIds.add(item.id);
          added += 1;
        }
      }
      renderProfileDiffBanner();
      renderSystemTweaks();
      renderDockConfig();
      renderCatalog();
      updateCounters();
      if (appState.step === 3 && !appState.job.running) refreshPlan();
      if (added > 0) {
        toast(`Added ${added} profile diff${added === 1 ? "" : "s"} to To-Do Queue`);
      }
    });

    $("btnToggleDiffDetails")?.addEventListener("click", () => {
      appState.diffDetailsOpen = !appState.diffDetailsOpen;
      renderProfileDiffBanner();
    });

    $("btnDismissDiffBanner")?.addEventListener("click", () => {
      appState.diffBannerDismissed = true;
      renderProfileDiffBanner();
    });

    const submitAdminUnlock = async () => {
      const passEl = $("macosAdminPass");
      const pw = getSecretValue(passEl);
      if (!pw) {
        toast("Please enter your administrator password", "err");
        passEl?.focus();
        return;
      }
      const btn = $("btnMacosAuth");
      if (btn.disabled) return;
      const osLabel = appState.data?.system?.os === "macos" ? "macOS" : "Linux";
      btn.disabled = true;
      btn.textContent = "Verifying…";
      try {
        const res = await api("/api/admin/unlock", "POST", { password: pw });
        clearSecretValue(passEl);
        if (res.restarting) {
          btn.textContent = "Elevating…";
          // Wait briefly for Linux server to re-launch elevated on the exact same port & token
          let fresh = null;
          for (let i = 0; i < 24; i++) {
            await new Promise((r) => setTimeout(r, 350));
            try {
              const snap = await api("/api/state");
              if (snap && snap.system && !snap.system.needs_gui_admin_unlock) {
                fresh = snap;
                break;
              }
            } catch {}
          }
          if (fresh) {
            appState.data = fresh;
            initSystemTweaksDefaults(fresh.os_tweaks || []);
            syncUserConfigDefaults(fresh.users || [], fresh.user_tasks || []);
            connectSSE();
            renderAll();
          } else if (appState.data?.system) {
            appState.data.system.needs_gui_admin_unlock = false;
            appState.data.system.is_admin = true;
            renderSystemHeader();
          }
          toast(`${osLabel} admin privileges unlocked for this session!`);
          setImmediateStatus("ok", `${osLabel} admin privileges unlocked for this session`);
        } else {
          if (appState.data?.system) {
            appState.data.system.macos_sudo_cached = Boolean(res.macos_sudo_cached);
            appState.data.system.needs_gui_admin_unlock = Boolean(res.needs_gui_admin_unlock);
          }
          if (Array.isArray(res.os_tweaks) && appState.data) {
            appState.data.os_tweaks = res.os_tweaks;
          }
          renderAll();
          renderPlanAndJob();
          toast(`${osLabel} admin privileges unlocked for this session!`);
          setImmediateStatus("ok", `${osLabel} admin privileges unlocked for this session`);
        }
      } catch (err) {
        toast(`Auth failed: ${err.message}`, "err");
        setImmediateStatus("err", `Admin unlock: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = "Unlock Admin";
      }
    };
    $("btnMacosAuth").addEventListener("click", submitAdminUnlock);
    $("macosAdminPass").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitAdminUnlock();
      }
    });

    $("btnBannerViewLog").addEventListener("click", () => {
      setStep(3);
      setTimeout(() => $("consoleBody")?.scrollIntoView({ behavior: "smooth", block: "center" }), 80);
    });
    $("btnBannerRescan").addEventListener("click", () => doRescan(true));
    $("btnBannerRetry").addEventListener("click", () => $("btnRetryFailed").click());
    const dismissCompletion = () => {
      appState.completionDismissed = true;
      appState.immediateFeedback = null;
      if (!appState.job.running) appState.viewingFinishedRun = false;
      renderCompletionBanner();
      if (appState.step === 3 && !appState.job.running) refreshPlan();
      updateCounters();
    };
    $("btnBannerDismiss").addEventListener("click", dismissCompletion);
    $("btnBottomConfirmBanner").addEventListener("click", dismissCompletion);

    $("btnStartRun").addEventListener("click", async () => {
      appState.job = { running: false, steps: [] };
      appState.immediateFeedback = null;
      appState.viewingFinishedRun = true;
      try {
        const res = await api("/api/run", "POST", buildPayload());
        appState.job = res.job;
        renderPlanAndJob();
        toast("Setup started");
      } catch (err) {
        appState.viewingFinishedRun = false;
        toast(`Could not start: ${err.message}`, "err");
        setImmediateStatus("err", `Start setup: ${err.message}`);
      }
    });

    $("btnRetryFailed").addEventListener("click", async () => {
      appState.immediateFeedback = null;
      appState.viewingFinishedRun = true;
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
        setImmediateStatus("err", `Retry failed: ${err.message}`);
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
        scheduleProfileSave();
        await syncPowerConfig();
      });
    });

    $("chkPowerOnlyOnSuccess").addEventListener("change", async (e) => {
      appState.powerOnlyOnSuccess = e.target.checked;
      scheduleProfileSave();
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

    // Export / Import portable Profile Archive (.zip with images, or legacy .json — never includes passwords)
    $("btnExportJson").addEventListener("click", async () => {
      await saveProfileNow();
      window.location.href = `/api/profile/export-zip?token=${encodeURIComponent(TOKEN)}`;
      toast("Exported portable profile archive (.zip with images)");
    });

    $("btnImportJson").addEventListener("click", () => $("fileImportJson").click());
    $("fileImportJson").addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const buf = await file.arrayBuffer();
        const res = await fetch("/api/profile/import", {
          method: "POST",
          headers: {
            "X-CrossOS-Token": TOKEN,
            "X-Filename": file.name || "profile.zip",
            "Content-Type": "application/octet-stream",
          },
          body: buf,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        if (data.profile) {
          appState.data.profile = data.profile;
          appState.data.profile_exists = true;
          hydrateFromProfile(data.profile);
        }
        appState.profileDiff = data.profile_diff || null;
        appState.cartIds.clear();
        appState.diffBannerDismissed = false;
        const pill = $("profileSavePill");
        if (pill) {
          pill.textContent = "✓ Imported";
          pill.classList.remove("hidden", "pill-muted", "pill-red");
          pill.classList.add("pill-green");
        }
        renderAll();
        if (appState.step === 3 && !appState.job.running) refreshPlan();
        const pendingN = appState.profileDiff?.pending_count || 0;
        const missingMsg = appState.importedMissingUsers.length
          ? ` · ${appState.importedMissingUsers.length} user(s) ready to create in Step 2`
          : "";
        const assetMsg = data.imported_assets ? ` · ${data.imported_assets} image(s) imported` : "";
        const msg = `Imported profile (${pendingN} diff${pendingN === 1 ? "" : "s"} vs this machine${assetMsg}${missingMsg})`;
        toast(msg);
        setImmediateStatus("ok", msg);
      } catch (err) {
        toast(`Profile import failed: ${err.message}`, "err");
        setImmediateStatus("err", `Profile import: ${err.message}`);
      } finally {
        e.target.value = "";
      }
    });

    // Create User Action (no <form> submit so browsers never offer to save OS account passwords)
    const submitCreateUser = async () => {
      const uname = $("newUsername").value.trim();
      const displayName = $("newDisplayName").value.trim();
      const passEl = $("newPassword");
      const confEl = $("newPasswordConfirm");
      const pass = getSecretValue(passEl);
      const conf = getSecretValue(confEl);
      const msgEl = $("createUserMsg");

      if (!uname) {
        msgEl.className = "form-msg err";
        msgEl.textContent = "Please enter a username.";
        $("newUsername").focus();
        return;
      }
      if (!pass) {
        msgEl.className = "form-msg err";
        msgEl.textContent = "Please enter a password.";
        passEl?.focus();
        return;
      }
      if (pass !== conf) {
        msgEl.className = "form-msg err";
        msgEl.textContent = "Passwords do not match.";
        return;
      }

      const btn = $("btnCreateUser");
      if (btn.disabled) return;
      btn.disabled = true;
      btn.textContent = "Creating…";
      msgEl.className = "form-msg hidden";

      try {
        const res = await api("/api/users/create", "POST", {
          username: uname,
          display_name: displayName || uname,
          password: pass,
        });
        appState.data.users = res.users;
        syncUserConfigDefaults(res.users, appState.data.user_tasks || []);
        const newCfg = appState.userConfigs[uname];
        if (newCfg) {
          for (const tid of (newCfg.tasks || [])) appState.cartIds.add(userStepId(uname, tid));
          if ((newCfg.privacy_options || []).length) appState.cartIds.add(userStepId(uname, "privacy"));
        }
        if (res.profile_diff) {
          appState.profileDiff = res.profile_diff;
          appState.diffBannerDismissed = false;
        }
        // Re-check OS tweaks & profile diff so Step 1 / Banner detects the new user needs system-wide tweaks/Dock applied
        try {
          const fresh = await api("/api/state");
          if (fresh.os_tweaks) {
            appState.data.os_tweaks = fresh.os_tweaks;
            if (fresh.os_tweaks.some((tw) => Boolean(tw.default_enabled) && !Boolean(tw.current_state))) {
              appState.applySystemTweaks = true;
            }
          }
          if (fresh.profile_diff) {
            appState.profileDiff = fresh.profile_diff;
            appState.diffBannerDismissed = false;
          }
        } catch {}
        renderAll();
        saveProfileNow();
        $("newUsername").value = "";
        $("newDisplayName").value = "";
        clearSecretValue(passEl);
        clearSecretValue(confEl);
        msgEl.className = "form-msg ok";
        msgEl.textContent = `User "${uname}" created immediately and default setup tasks queued for Step 3. Adjust tasks/tweaks below if needed, then run Step 3.`;
        toast(`Created user "${uname}"`);
        setImmediateStatus("ok", `Created user "${uname}"`);
      } catch (err) {
        msgEl.className = "form-msg err";
        msgEl.textContent = err.message;
        toast(`Create user failed: ${err.message}`, "err");
        setImmediateStatus("err", `Create user "${uname}": ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = "+ Create User Now";
      }
    };
    $("btnCreateUser").addEventListener("click", submitCreateUser);
    ["newUsername", "newDisplayName", "newPassword", "newPasswordConfirm"].forEach((id) => {
      $(id)?.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          submitCreateUser();
        }
      });
    });

    initSecretInputs(document);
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
      appState.updateInfo = snap.update || { checked: false, available: false };
      appState.profileDiff = snap.profile_diff || null;
      if (appState.job.post_action) appState.postAction = appState.job.post_action;
      if (appState.job.power_only_on_success != null) appState.powerOnlyOnSuccess = Boolean(appState.job.power_only_on_success);
      appState.powerCountdown = appState.job.power_countdown || null;
      initSystemTweaksDefaults(snap.os_tweaks || []);
      syncUserConfigDefaults(snap.users || [], snap.user_tasks || []);

      if (snap.profile_exists && snap.profile) {
        hydrateFromProfile(snap.profile);
        appState.cartIds.clear();
        const pill = $("profileSavePill");
        if (pill) {
          pill.textContent = "✓ Loaded";
          pill.classList.remove("hidden", "pill-muted", "pill-red");
          pill.classList.add("pill-green");
        }
        renderAll();
      } else {
        // Brand-new setup with no saved profile yet: seed defaults & create profile/profile.json
        applyPreset("recommended", true);
        const initQueue = Array.from(appState.selectedIds);
        if (appState.applySystemTweaks) initQueue.push("apply_system_tweaks");
        if (appState.snapCleanup.enabled) {
          initQueue.push("snap_purge_all");
          if (appState.snapCleanup.install_deb_firefox_first) initQueue.push("snap_pre_firefox");
          if (appState.snapCleanup.backup_user_data) initQueue.push("snap_backup");
        }
        for (const sid of initQueue) appState.cartIds.add(sid);
        renderAll();
        saveProfileNow();
      }
      connectSSE();
    } catch (err) {
      $("osSummary").textContent = "Failed to connect to local server";
      toast(`Connection error: ${err.message}. Open the tokenized URL printed in your terminal.`, "err");
    }
  };

  boot();
})();
