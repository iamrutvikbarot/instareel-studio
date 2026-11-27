const urlInput = document.getElementById("urlInput");
const clearBtn = document.getElementById("clearBtn");
const pasteBtn = document.getElementById("pasteBtn");
const sampleBtn = document.getElementById("sampleBtn");
const urlHint = document.getElementById("urlHint");
const qualitySelect = document.getElementById("qualitySelect");
const inspectBtn = document.getElementById("inspectBtn");
const downloadBtn = document.getElementById("downloadBtn");
const previewDownloadBtn = document.getElementById("previewDownloadBtn");
const reelForm = document.getElementById("reelForm");
const cookiesFile = document.getElementById("cookiesFile");
const cookiesInput = document.getElementById("cookiesInput");
const proxyInput = document.getElementById("proxyInput");
const clearCookiesBtn = document.getElementById("clearCookiesBtn");
const statusBanner = document.getElementById("statusBanner");
const healthPills = document.getElementById("healthPills");

const previewCard = document.getElementById("previewCard");
const previewThumb = document.getElementById("previewThumb");
const previewDuration = document.getElementById("previewDuration");
const previewAuthor = document.getElementById("previewAuthor");
const previewResolution = document.getElementById("previewResolution");
const previewTitle = document.getElementById("previewTitle");
const previewDesc = document.getElementById("previewDesc");
const previewStats = document.getElementById("previewStats");
const openOriginalLink = document.getElementById("openOriginalLink");

const resultCard = document.getElementById("resultCard");
const resultFilename = document.getElementById("resultFilename");
const resultMeta = document.getElementById("resultMeta");
const resultSaveLink = document.getElementById("resultSaveLink");
const resultPlayerWrap = document.getElementById("resultPlayerWrap");

const filesList = document.getElementById("filesList");
const refreshFilesBtn = document.getElementById("refreshFilesBtn");

const IG_URL_RE = /^https?:\/\/(www\.|m\.)?(instagram\.com|instagr\.am)\/(?:[A-Za-z0-9._-]+\/)?(reel|reels|p|tv)\/[A-Za-z0-9_-]+/i;

function setBanner(message, type = "info") {
  if (!message) {
    statusBanner.hidden = true;
    statusBanner.textContent = "";
    return;
  }
  statusBanner.hidden = false;
  statusBanner.className = `banner banner-${type}`;
  statusBanner.textContent = message;
}

function setBusy(busy, label = "") {
  inspectBtn.disabled = busy;
  downloadBtn.disabled = busy;
  previewDownloadBtn.disabled = busy;
  if (busy && label) {
    setBanner(label, "info");
  }
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / Math.pow(1024, idx)).toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function updateUrlValidation() {
  const val = urlInput.value.trim();
  clearBtn.hidden = val.length === 0;
  if (!val) {
    urlHint.className = "hint-text";
    urlHint.innerHTML = 'Supports <code>/reel/</code>, <code>/reels/</code>, <code>/p/</code>, and <code>/tv/</code> links.';
    return false;
  }
  const normalized = /^https?:\/\//i.test(val) ? val : `https://${val}`;
  if (IG_URL_RE.test(normalized)) {
    urlHint.className = "hint-text hint-valid";
    urlHint.textContent = "Valid Instagram media URL detected.";
    return true;
  }
  urlHint.className = "hint-text hint-invalid";
  urlHint.textContent = "Enter a valid Instagram Reel or Post URL (e.g. https://www.instagram.com/reel/...).";
  return false;
}

async function apiRequest(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

async function loadHealth() {
  try {
    const data = await apiRequest("/api/health");
    healthPills.innerHTML = "";

    const ytPill = document.createElement("span");
    ytPill.className = "pill pill-ok";
    ytPill.textContent = `yt-dlp ${data.yt_dlp_version}`;
    healthPills.appendChild(ytPill);

    const ffPill = document.createElement("span");
    ffPill.className = data.ffmpeg_available ? "pill pill-ok" : "pill pill-warn";
    ffPill.textContent = data.ffmpeg_available ? "FFmpeg ready" : "FFmpeg missing";
    healthPills.appendChild(ffPill);
  } catch {
    healthPills.innerHTML = '<span class="pill pill-warn">Backend offline</span>';
  }
}

function renderMediaPlayer(container, previewUrl, mediaType) {
  container.innerHTML = "";
  const el = document.createElement(mediaType === "audio" ? "audio" : "video");
  el.controls = true;
  el.preload = "metadata";
  el.src = previewUrl;
  container.appendChild(el);
}

function renderPreview(info) {
  previewCard.hidden = false;
  previewTitle.textContent = info.title || "Instagram Reel";
  previewDesc.textContent = info.description || "No caption provided.";
  previewAuthor.textContent = info.uploader_id ? `@${info.uploader_id}` : info.uploader || "Instagram";

  if (info.width && info.height) {
    previewResolution.hidden = false;
    previewResolution.textContent = `${info.width}×${info.height}`;
  } else {
    previewResolution.hidden = true;
  }

  const durText = formatDuration(info.duration);
  if (durText) {
    previewDuration.hidden = false;
    previewDuration.textContent = durText;
  } else {
    previewDuration.hidden = true;
  }

  if (info.thumbnail) {
    previewThumb.src = `/api/thumbnail?url=${encodeURIComponent(info.thumbnail)}`;
    previewThumb.onerror = () => {
      previewThumb.removeAttribute("src");
    };
  } else {
    previewThumb.removeAttribute("src");
  }

  previewStats.innerHTML = "";
  if (Number.isFinite(info.view_count)) {
    const span = document.createElement("span");
    span.textContent = `${info.view_count.toLocaleString()} views`;
    previewStats.appendChild(span);
  }
  if (Number.isFinite(info.like_count)) {
    const span = document.createElement("span");
    span.textContent = `${info.like_count.toLocaleString()} likes`;
    previewStats.appendChild(span);
  }

  openOriginalLink.href = info.webpage_url || urlInput.value.trim();

  if (Array.isArray(info.formats) && info.formats.length > 0) {
    const previous = qualitySelect.value;
    qualitySelect.innerHTML = "";
    for (const fmt of info.formats) {
      const opt = document.createElement("option");
      opt.value = fmt.id;
      opt.textContent = fmt.label;
      qualitySelect.appendChild(opt);
    }
    if ([...qualitySelect.options].some((o) => o.value === previous)) {
      qualitySelect.value = previous;
    }
  }
}

async function handleInspect() {
  if (!updateUrlValidation()) {
    setBanner("Please enter a valid Instagram Reel URL first.", "error");
    return;
  }
  setBusy(true, "Fetching Reel metadata from Instagram…");
  try {
    const info = await apiRequest("/api/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: urlInput.value.trim(),
        cookies_text: cookiesInput.value.trim() || null,
        proxy_url: proxyInput.value.trim() || null,
      }),
    });
    renderPreview(info);
    setBanner("Reel metadata loaded. Choose a quality and click Download.", "success");
  } catch (err) {
    previewCard.hidden = true;
    setBanner(err.message, "error");
  } finally {
    setBusy(false);
  }
}

async function handleDownload() {
  if (!updateUrlValidation()) {
    setBanner("Please enter a valid Instagram Reel URL first.", "error");
    return;
  }
  setBusy(true, "Downloading Reel and preparing MP4/MP3…");
  try {
    const res = await apiRequest("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: urlInput.value.trim(),
        quality_id: qualitySelect.value,
        cookies_text: cookiesInput.value.trim() || null,
        proxy_url: proxyInput.value.trim() || null,
      }),
    });

    resultCard.hidden = false;
    resultFilename.textContent = res.filename;
    resultMeta.textContent = `${res.uploader || "Instagram"} • ${formatBytes(res.size_bytes)}`;
    resultSaveLink.href = res.download_url;
    resultSaveLink.download = res.filename;
    renderMediaPlayer(resultPlayerWrap, res.preview_url, res.media_type);

    setBanner(`Downloaded "${res.filename}" (${formatBytes(res.size_bytes)}).`, "success");
    await loadFiles();
  } catch (err) {
    setBanner(err.message, "error");
  } finally {
    setBusy(false);
  }
}

async function loadFiles() {
  try {
    const data = await apiRequest("/api/files");
    const files = data.files || [];
    if (files.length === 0) {
      filesList.innerHTML = '<p class="empty-state">No downloaded reels yet.</p>';
      return;
    }

    filesList.innerHTML = "";
    for (const file of files) {
      const row = document.createElement("div");
      row.className = "file-item";

      const left = document.createElement("div");
      const nameEl = document.createElement("div");
      nameEl.className = "file-name";
      nameEl.textContent = file.filename;
      const metaEl = document.createElement("div");
      metaEl.className = "hint-text";
      metaEl.textContent = `${file.media_type.toUpperCase()} • ${formatBytes(file.size_bytes)}`;
      left.append(nameEl, metaEl);

      const actions = document.createElement("div");
      actions.className = "file-actions";

      const previewBtn = document.createElement("button");
      previewBtn.type = "button";
      previewBtn.className = "btn btn-secondary btn-sm";
      previewBtn.textContent = "Preview";
      previewBtn.addEventListener("click", () => {
        resultCard.hidden = false;
        resultFilename.textContent = file.filename;
        resultMeta.textContent = `${file.media_type.toUpperCase()} • ${formatBytes(file.size_bytes)}`;
        resultSaveLink.href = file.download_url;
        resultSaveLink.download = file.filename;
        renderMediaPlayer(resultPlayerWrap, file.preview_url, file.media_type);
        resultCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });

      const dlLink = document.createElement("a");
      dlLink.className = "btn btn-primary btn-sm";
      dlLink.href = file.download_url;
      dlLink.download = file.filename;
      dlLink.textContent = "Save";

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-danger btn-sm";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async () => {
        try {
          await apiRequest(`/api/files/${encodeURIComponent(file.filename)}`, {
            method: "DELETE",
          });
          await loadFiles();
        } catch (err) {
          setBanner(err.message, "error");
        }
      });

      actions.append(previewBtn, dlLink, delBtn);
      row.append(left, actions);
      filesList.appendChild(row);
    }
  } catch {
    filesList.innerHTML = '<p class="empty-state">Unable to load downloaded files.</p>';
  }
}

urlInput.addEventListener("input", updateUrlValidation);

clearBtn.addEventListener("click", () => {
  urlInput.value = "";
  updateUrlValidation();
  urlInput.focus();
});

pasteBtn.addEventListener("click", async () => {
  try {
    const text = await navigator.clipboard.readText();
    if (text) {
      urlInput.value = text.trim();
      updateUrlValidation();
    }
  } catch {
    setBanner("Clipboard access was denied by browser; please paste manually (Ctrl+V).", "info");
  }
});

sampleBtn.addEventListener("click", () => {
  urlInput.value = sampleBtn.dataset.sample || "";
  updateUrlValidation();
});

cookiesFile.addEventListener("change", async () => {
  const file = cookiesFile.files?.[0];
  if (!file) return;
  cookiesInput.value = await file.text();
});

clearCookiesBtn.addEventListener("click", () => {
  cookiesInput.value = "";
  cookiesFile.value = "";
});

inspectBtn.addEventListener("click", handleInspect);
previewDownloadBtn.addEventListener("click", handleDownload);
refreshFilesBtn.addEventListener("click", loadFiles);

reelForm.addEventListener("submit", (event) => {
  event.preventDefault();
  handleDownload();
});

loadHealth();
loadFiles();
