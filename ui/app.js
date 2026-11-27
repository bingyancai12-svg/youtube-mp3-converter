(() => {
  const urlInput = document.getElementById("url-input");
  const clearBtn = document.getElementById("clear-btn");
  const pasteBtn = document.getElementById("paste-btn");
  const previewLoading = document.getElementById("preview-loading");
  const previewCard = document.getElementById("preview-card");
  const previewThumb = document.getElementById("preview-thumb");
  const previewDuration = document.getElementById("preview-duration");
  const previewTitle = document.getElementById("preview-title");
  const previewChannel = document.getElementById("preview-channel");
  const filenameInput = document.getElementById("filename-input");
  const qualitySelect = document.getElementById("quality-select");
  const folderBtn = document.getElementById("folder-btn");
  const folderDisplay = document.getElementById("folder-display");
  const convertBtn = document.getElementById("convert-btn");
  const progressBox = document.getElementById("progress-box");
  const progressStatus = document.getElementById("progress-status");
  const progressPercent = document.getElementById("progress-percent");
  const progressFill = document.getElementById("progress-fill");
  const cancelBtn = document.getElementById("cancel-btn");
  const successBox = document.getElementById("success-box");
  const successFilename = document.getElementById("success-filename");
  const openFolderBtn = document.getElementById("open-folder-btn");
  const resetBtn = document.getElementById("reset-btn");
  const errorBox = document.getElementById("error-box");
  const errorMessage = document.getElementById("error-message");
  const themeToggle = document.getElementById("theme-toggle");
  const themeIcon = document.getElementById("theme-icon");
  const themeLabel = document.getElementById("theme-label");
  const engineBadge = document.getElementById("engine-badge");
  const engineBadgeText = document.getElementById("engine-badge-text");
  const manualUpdateBtn = document.getElementById("manual-update-btn");

  let currentOutputDir = "";
  let lastSavedFile = "";
  let isConverting = false;
  let fetchDebounce = null;
  let latestFetchSeq = 0;
  let currentProgress = 0;
  let convertCreepTimer = null;

  function stopProgressCreep() {
    if (convertCreepTimer !== null) {
      clearInterval(convertCreepTimer);
      convertCreepTimer = null;
    }
  }

  function setProgress(percent, statusText) {
    const pct = Math.max(currentProgress, Math.min(100, Math.round(percent || 0)));
    currentProgress = pct;
    if (statusText) {
      progressStatus.textContent = statusText;
    }
    progressPercent.textContent = `${pct}%`;
    progressFill.style.width = `${pct}%`;
  }

  function startPostDownloadCreep() {
    if (convertCreepTimer !== null) return;
    convertCreepTimer = setInterval(() => {
      if (!isConverting || currentProgress >= 97) {
        stopProgressCreep();
        return;
      }
      setProgress(currentProgress + 1);
    }, 450);
  }

  function applyTheme(theme) {
    const mode = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", mode);
    if (mode === "dark") {
      themeIcon.textContent = "☀️";
      themeLabel.textContent = "淺色模式";
    } else {
      themeIcon.textContent = "🌙";
      themeLabel.textContent = "深色模式";
    }
  }

  function formatFolderLabel(fullPath) {
    if (!fullPath) return "下載 (Downloads)";
    const normalized = fullPath.replace(/\\/g, "/").replace(/\/+$/, "");
    const parts = normalized.split("/");
    const tail = parts[parts.length - 1] || fullPath;
    if (tail.toLowerCase() === "downloads") {
      return "下載 (Downloads)";
    }
    return tail;
  }

  function hideStatusBoxes() {
    progressBox.classList.add("hidden");
    successBox.classList.add("hidden");
    errorBox.classList.add("hidden");
  }

  function showError(msg) {
    progressBox.classList.add("hidden");
    successBox.classList.add("hidden");
    errorMessage.textContent = msg;
    errorBox.classList.remove("hidden");
  }

  function setBusyState(busy) {
    isConverting = busy;
    convertBtn.disabled = busy;
    pasteBtn.disabled = busy;
    urlInput.disabled = busy;
    qualitySelect.disabled = busy;
    folderBtn.disabled = busy;
    filenameInput.disabled = busy;
    clearBtn.disabled = busy;
  }

  function updateClearVisibility() {
    if (urlInput.value.trim().length > 0 && !isConverting) {
      clearBtn.classList.remove("hidden");
    } else {
      clearBtn.classList.add("hidden");
    }
  }

  async function loadInitialConfig() {
    try {
      const cfg = await window.pywebview.api.get_config();
      applyTheme(cfg.theme);
      qualitySelect.value = cfg.quality || "high";
      currentOutputDir = cfg.output_dir || "";
      folderDisplay.textContent = formatFolderLabel(currentOutputDir);
      folderBtn.title = currentOutputDir;
    } catch (e) {
      console.error("Failed to load config:", e);
    }
  }

  async function savePartialConfig(patch) {
    try {
      await window.pywebview.api.save_config(patch);
    } catch (e) {
      console.error("Failed to save config:", e);
    }
  }

  async function fetchPreview(url) {
    const trimmed = url.trim();
    if (!trimmed) {
      previewLoading.classList.add("hidden");
      previewCard.classList.add("hidden");
      return;
    }

    const seq = ++latestFetchSeq;
    errorBox.classList.add("hidden");
    successBox.classList.add("hidden");
    previewCard.classList.add("hidden");
    previewLoading.classList.remove("hidden");

    try {
      const res = await window.pywebview.api.fetch_video_info(trimmed);
      if (seq !== latestFetchSeq) return;
      previewLoading.classList.add("hidden");

      if (!res.ok) {
        showError(res.error || "無法讀取這個網址的影片資訊。");
        return;
      }

      const info = res.info;
      previewThumb.src = info.thumbnail_url || "";
      previewDuration.textContent = info.duration_text || "0:00";
      previewTitle.textContent = info.title || "";
      previewChannel.textContent = info.channel ? `頻道：${info.channel}` : "";
      filenameInput.value = info.suggested_filename || "youtube_audio";
      previewCard.classList.remove("hidden");
    } catch (err) {
      if (seq !== latestFetchSeq) return;
      previewLoading.classList.add("hidden");
      showError("讀取影片資訊時發生問題，請確認網址後再試一次。");
    }
  }

  function schedulePreviewFetch() {
    updateClearVisibility();
    clearTimeout(fetchDebounce);
    const val = urlInput.value.trim();
    if (!val) {
      latestFetchSeq++;
      previewLoading.classList.add("hidden");
      previewCard.classList.add("hidden");
      errorBox.classList.add("hidden");
      return;
    }
    fetchDebounce = setTimeout(() => fetchPreview(val), 350);
  }

  urlInput.addEventListener("input", schedulePreviewFetch);

  clearBtn.addEventListener("click", () => {
    urlInput.value = "";
    latestFetchSeq++;
    previewLoading.classList.add("hidden");
    previewCard.classList.add("hidden");
    hideStatusBoxes();
    updateClearVisibility();
    urlInput.focus();
  });

  pasteBtn.addEventListener("click", async () => {
    try {
      const res = await window.pywebview.api.paste_clipboard();
      if (!res.ok || !res.text) {
        showError("剪貼簿裡目前沒有文字，請先在 YouTube 複製網址後再點一次「一鍵貼上」。");
        return;
      }
      urlInput.value = res.text.trim();
      updateClearVisibility();
      await fetchPreview(urlInput.value);
    } catch (e) {
      showError("讀取剪貼簿失敗，請直接在輸入框按右鍵貼上。");
    }
  });

  qualitySelect.addEventListener("change", () => {
    savePartialConfig({ quality: qualitySelect.value });
  });

  folderBtn.addEventListener("click", async () => {
    try {
      const res = await window.pywebview.api.pick_folder();
      if (res.ok && res.path) {
        currentOutputDir = res.path;
        folderDisplay.textContent = formatFolderLabel(currentOutputDir);
        folderBtn.title = currentOutputDir;
      }
    } catch (e) {
      showError("開啟資料夾選擇視窗失敗。");
    }
  });

  themeToggle.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme") || "light";
    const next = current === "dark" ? "light" : "dark";
    applyTheme(next);
    savePartialConfig({ theme: next });
  });

  convertBtn.addEventListener("click", async () => {
    const rawUrl = urlInput.value.trim();
    if (!rawUrl) {
      showError("請先貼上 YouTube 影片網址喔！");
      urlInput.focus();
      return;
    }

    hideStatusBoxes();
    setBusyState(true);
    stopProgressCreep();
    currentProgress = 0;
    setProgress(5, "準備開始下載…");
    progressBox.classList.remove("hidden");

    try {
      const customName = filenameInput.value.trim();
      const res = await window.pywebview.api.start_convert(
        rawUrl,
        qualitySelect.value,
        customName
      );
      if (!res.ok) {
        setBusyState(false);
        showError(res.error || "無法啟動轉換，請再試一次。");
      }
    } catch (e) {
      setBusyState(false);
      showError("啟動轉換失敗，請再試一次。");
    }
  });

  cancelBtn.addEventListener("click", async () => {
    cancelBtn.disabled = true;
    progressStatus.textContent = "正在取消…";
    try {
      await window.pywebview.api.cancel_convert();
    } catch (e) {
      // Ignore
    }
  });

  openFolderBtn.addEventListener("click", async () => {
    try {
      await window.pywebview.api.open_folder(lastSavedFile || currentOutputDir);
    } catch (e) {
      // Ignore
    }
  });

  resetBtn.addEventListener("click", () => {
    urlInput.value = "";
    filenameInput.value = "";
    lastSavedFile = "";
    latestFetchSeq++;
    previewLoading.classList.add("hidden");
    previewCard.classList.add("hidden");
    hideStatusBoxes();
    updateClearVisibility();
    urlInput.focus();
  });

  manualUpdateBtn.addEventListener("click", async () => {
    manualUpdateBtn.disabled = true;
    engineBadgeText.textContent = "正在檢查核心更新…";
    engineBadge.classList.remove("hidden");
    try {
      await window.pywebview.api.trigger_update();
    } finally {
      manualUpdateBtn.disabled = false;
    }
  });

  window.__onAppEvent = (event) => {
    if (!event || !event.type) return;

    if (event.type === "progress") {
      const pct = Math.max(0, Math.min(100, Math.round(event.percent || 0)));
      setProgress(pct, event.status || "處理中…");
      if (pct >= 82 && pct < 98) {
        startPostDownloadCreep();
      }
    } else if (event.type === "done") {
      stopProgressCreep();
      setProgress(100, "轉換完成！");
      lastSavedFile = event.filepath || "";
      setTimeout(() => {
        setBusyState(false);
        cancelBtn.disabled = false;
        progressBox.classList.add("hidden");
        successFilename.textContent = `檔案名稱：${event.filename || ""}`;
        successBox.classList.remove("hidden");
      }, 320);
    } else if (event.type === "error") {
      stopProgressCreep();
      setBusyState(false);
      cancelBtn.disabled = false;
      showError(event.message || "轉換時發生錯誤，請再試一次。");
    } else if (event.type === "engine_status") {
      if (event.visible) {
        engineBadgeText.textContent = event.text || "";
        engineBadge.classList.remove("hidden");
        if (event.auto_hide_ms) {
          setTimeout(() => engineBadge.classList.add("hidden"), event.auto_hide_ms);
        }
      } else {
        engineBadge.classList.add("hidden");
      }
    }
  };

  window.addEventListener("pywebviewready", () => {
    loadInitialConfig();
    urlInput.focus();
  });
})();
