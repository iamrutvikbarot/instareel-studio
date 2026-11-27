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
const installBtn = document.getElementById("installBtn");

const batchCard = document.getElementById("batchCard");
const batchSummary = document.getElementById("batchSummary");
const batchList = document.getElementById("batchList");
const batchZipBtn = document.getElementById("batchZipBtn");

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
const resultAudioWarning = document.getElementById("resultAudioWarning");
const resultAudioReason = document.getElementById("resultAudioReason");

const filesList = document.getElementById("filesList");
const refreshFilesBtn = document.getElementById("refreshFilesBtn");
const deleteAllBtn = document.getElementById("deleteAllBtn");
const libraryZipLink = document.getElementById("libraryZipLink");

const IG_URL_EXTRACT_RE =
  /(?:https?:\/\/)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am)\/(?:[A-Za-z0-9._-]+\/)?(?:reel|reels|p|tv)\/[A-Za-z0-9_-]+[^\s,;"'<>]*/gi;

let deferredInstallPrompt = null;
let lastBatchFilenames = [];
let currentResultFilename = null;

function extractInstagramUrls(rawText) {
  if (!rawText) return [];
  const matches = rawText.match(IG_URL_EXTRACT_RE) || [];
  const seen = new Set();
  const urls = [];
  for (const raw of matches) {
    const cleaned = raw.replace(/[).,;]+$/, "");
    const normalized = /^https?:\/\//i.test(cleaned) ? cleaned : `https://${cleaned}`;
    if (!seen.has(normalized)) {
      seen.add(normalized);
      urls.push(normalized);
    }
  }
  return urls;
}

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
    urlHint.innerHTML =
      "Supports <code>/reel/</code>, <code>/reels/</code>, <code>/p/</code>, and <code>/tv/</code> links.";
    downloadBtn.textContent = "Download Reel";
    return [];
  }
  const urls = extractInstagramUrls(val);
  if (urls.length === 1) {
    urlHint.className = "hint-text hint-valid";
    urlHint.textContent = "1 valid Instagram Reel URL detected.";
    downloadBtn.textContent = "Download Reel";
    return urls;
  }
  if (urls.length > 1) {
    urlHint.className = "hint-text hint-valid";
    urlHint.textContent = `${urls.length} Instagram URLs detected — ready for batch download.`;
    downloadBtn.textContent = `Download All (${urls.length})`;
    return urls;
  }
  urlHint.className = "hint-text hint-invalid";
  urlHint.textContent =
    "Enter one or more valid Instagram Reel/Post URLs (e.g. https://www.instagram.com/reel/...).";
  downloadBtn.textContent = "Download Reel";
  return [];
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

function showResultPlayer(res) {
  currentResultFilename = res.filename;
  resultCard.hidden = false;
  resultFilename.textContent = res.filename;
  resultMeta.textContent = `${res.uploader || res.media_type.toUpperCase()} • ${formatBytes(res.size_bytes)}`;
  resultSaveLink.href = res.download_url;
  resultSaveLink.download = res.filename;
  if (res.has_audio === false) {
    resultAudioWarning.hidden = false;
    resultAudioReason.hidden = false;
    const reason = res.audio_muted_reason || "Instagram did not provide an audio stream for this Reel.";
    resultAudioReason.textContent = `${reason} Try providing logged-in Instagram cookies in Advanced Options.`;
  } else {
    resultAudioWarning.hidden = true;
    resultAudioReason.hidden = true;
    resultAudioReason.textContent = "";
  }
  renderMediaPlayer(resultPlayerWrap, res.preview_url, res.media_type);
}

function clearAllTransientUi() {
  batchCard.hidden = true;
  batchList.innerHTML = "";
  batchSummary.textContent = "";
  batchZipBtn.hidden = true;
  lastBatchFilenames = [];
  resultCard.hidden = true;
  resultPlayerWrap.innerHTML = "";
  currentResultFilename = null;
  previewCard.hidden = true;
}

function removeFilenameFromUi(filename) {
  lastBatchFilenames = lastBatchFilenames.filter((name) => name !== filename);
  for (const row of [...batchList.children]) {
    if (row.dataset.filename === filename) {
      row.remove();
    }
  }
  if (batchList.children.length === 0) {
    batchCard.hidden = true;
    batchSummary.textContent = "";
    batchZipBtn.hidden = true;
  } else {
    batchSummary.textContent = `${lastBatchFilenames.length} ready`;
    batchZipBtn.hidden = lastBatchFilenames.length === 0;
  }
  if (currentResultFilename === filename) {
    resultCard.hidden = true;
    resultPlayerWrap.innerHTML = "";
    currentResultFilename = null;
  }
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

  openOriginalLink.href = info.webpage_url || extractInstagramUrls(urlInput.value)[0] || "#";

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
  const urls = updateUrlValidation();
  if (urls.length === 0) {
    setBanner("Please enter a valid Instagram Reel URL first.", "error");
    return;
  }
  const targetUrl = urls[0];
  setBusy(
    true,
    urls.length > 1
      ? `Inspecting first of ${urls.length} Reel URLs…`
      : "Fetching Reel metadata from Instagram…"
  );
  try {
    const info = await apiRequest("/api/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: targetUrl,
        cookies_text: cookiesInput.value.trim() || null,
        proxy_url: proxyInput.value.trim() || null,
      }),
    });
    renderPreview(info);
    if (info.has_audio === false) {
      const reason = info.audio_muted_reason || "Instagram omitted the audio stream for this request.";
      setBanner(
        `Reel metadata loaded, but Instagram muted the audio (${reason}). Try adding logged-in Instagram cookies in Advanced Options.`,
        "info"
      );
    } else {
      setBanner("Reel metadata loaded. Choose a quality and click Download.", "success");
    }
  } catch (err) {
    previewCard.hidden = true;
    setBanner(err.message, "error");
  } finally {
    setBusy(false);
  }
}

async function runSingleDownload(targetUrl) {
  batchCard.hidden = true;
  setBusy(true, "Downloading Reel and preparing MP4/MP3…");
  try {
    const res = await apiRequest("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: targetUrl,
        quality_id: qualitySelect.value,
        cookies_text: cookiesInput.value.trim() || null,
        proxy_url: proxyInput.value.trim() || null,
      }),
    });
    showResultPlayer(res);
    if (res.has_audio === false) {
      const reason = res.audio_muted_reason || "Instagram did not provide an audio stream.";
      setBanner(
        `Downloaded "${res.filename}" (${formatBytes(res.size_bytes)}) without audio — ${reason} Try adding logged-in Instagram cookies in Advanced Options.`,
        "info"
      );
    } else {
      setBanner(`Downloaded "${res.filename}" (${formatBytes(res.size_bytes)}).`, "success");
    }
    await loadFiles();
  } catch (err) {
    setBanner(err.message, "error");
  } finally {
    setBusy(false);
  }
}

async function runBatchDownload(urls) {
  batchCard.hidden = false;
  batchZipBtn.hidden = true;
  batchList.innerHTML = "";
  lastBatchFilenames = [];

  let completed = 0;
  let failed = 0;

  const updateSummary = () => {
    batchSummary.textContent = `${completed} of ${urls.length} ready${failed ? ` • ${failed} failed` : ""}`;
  };
  updateSummary();

  const items = urls.map((url, idx) => {
    const row = document.createElement("div");
    row.className = "file-item";

    const left = document.createElement("div");
    const titleEl = document.createElement("div");
    titleEl.className = "file-name";
    titleEl.textContent = `${idx + 1}. ${url}`;
    const statusEl = document.createElement("div");
    statusEl.className = "hint-text batch-status-queued";
    statusEl.textContent = "Queued";
    left.append(titleEl, statusEl);

    const actions = document.createElement("div");
    actions.className = "file-actions";

    row.append(left, actions);
    batchList.appendChild(row);
    return { row, url, titleEl, statusEl, actions };
  });

  setBusy(true, `Downloading ${urls.length} Reels…`);

  let cursor = 0;
  const concurrency = Math.min(2, urls.length);

  async function worker() {
    while (cursor < items.length) {
      const item = items[cursor++];
      item.statusEl.className = "hint-text batch-status-running";
      item.statusEl.textContent = "Downloading…";
      try {
        const res = await apiRequest("/api/download", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url: item.url,
            quality_id: qualitySelect.value,
            cookies_text: cookiesInput.value.trim() || null,
            proxy_url: proxyInput.value.trim() || null,
          }),
        });
        completed++;
        lastBatchFilenames.push(res.filename);
        item.row.dataset.filename = res.filename;
        item.titleEl.textContent = res.filename;
        item.statusEl.className = "hint-text batch-status-done";
        item.statusEl.textContent =
          res.has_audio === false
            ? `Ready (no audio from Instagram) • ${formatBytes(res.size_bytes)}`
            : `Ready • ${formatBytes(res.size_bytes)}`;

        const previewBtn = document.createElement("button");
        previewBtn.type = "button";
        previewBtn.className = "btn btn-secondary btn-sm";
        previewBtn.textContent = "Preview";
        previewBtn.addEventListener("click", () => {
          showResultPlayer(res);
          resultCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });

        const saveLink = document.createElement("a");
        saveLink.className = "btn btn-primary btn-sm";
        saveLink.href = res.download_url;
        saveLink.download = res.filename;
        saveLink.textContent = "Save";

        item.actions.append(previewBtn, saveLink);
        if (completed === 1) {
          showResultPlayer(res);
        }
      } catch (err) {
        failed++;
        item.statusEl.className = "hint-text batch-status-error";
        item.statusEl.textContent = err.message;
      }
      updateSummary();
    }
  }

  await Promise.all(Array.from({ length: concurrency }, () => worker()));
  setBusy(false);

  if (lastBatchFilenames.length > 0) {
    batchZipBtn.hidden = false;
  }

  if (failed === 0) {
    setBanner(`All ${completed} Reels downloaded and ready.`, "success");
  } else if (completed > 0) {
    setBanner(`Downloaded ${completed} Reels (${failed} failed).`, "info");
  } else {
    setBanner(`All ${failed} downloads failed.`, "error");
  }
  await loadFiles();
}

async function handleDownload() {
  const urls = updateUrlValidation();
  if (urls.length === 0) {
    setBanner("Please enter at least one valid Instagram Reel URL.", "error");
    return;
  }
  if (urls.length === 1) {
    await runSingleDownload(urls[0]);
  } else {
    await runBatchDownload(urls);
  }
}

async function loadFiles() {
  try {
    const data = await apiRequest("/api/files");
    const files = data.files || [];
    deleteAllBtn.hidden = files.length === 0;
    libraryZipLink.hidden = files.length === 0;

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
        showResultPlayer(file);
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
          removeFilenameFromUi(file.filename);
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

batchZipBtn.addEventListener("click", async () => {
  if (lastBatchFilenames.length === 0) return;
  batchZipBtn.disabled = true;
  try {
    const response = await fetch("/api/bundle-zip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filenames: lastBatchFilenames }),
    });
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to create ZIP archive.");
    }
    const blob = await response.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = "instareels_bundle.zip";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(blobUrl);
  } catch (err) {
    setBanner(err.message, "error");
  } finally {
    batchZipBtn.disabled = false;
  }
});

deleteAllBtn.addEventListener("click", async () => {
  deleteAllBtn.disabled = true;
  try {
    const res = await apiRequest("/api/files", { method: "DELETE" });
    clearAllTransientUi();
    setBanner(`Deleted ${res.deleted_count} file(s) from everywhere.`, "info");
    await loadFiles();
  } catch (err) {
    setBanner(err.message, "error");
  } finally {
    deleteAllBtn.disabled = false;
  }
});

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
      urlInput.value = urlInput.value.trim()
        ? `${urlInput.value.trim()}\n${text.trim()}`
        : text.trim();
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

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  deferredInstallPrompt = event;
  installBtn.hidden = false;
});

installBtn.addEventListener("click", async () => {
  if (!deferredInstallPrompt) return;
  deferredInstallPrompt.prompt();
  await deferredInstallPrompt.userChoice;
  deferredInstallPrompt = null;
  installBtn.hidden = true;
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}

function handleIncomingShareTarget() {
  const params = new URLSearchParams(window.location.search);
  const combined = [params.get("url"), params.get("text"), params.get("title")]
    .filter(Boolean)
    .join("\n");
  if (!combined) return;

  const sharedUrls = extractInstagramUrls(combined);
  window.history.replaceState({}, document.title, "/");
  if (sharedUrls.length > 0) {
    urlInput.value = sharedUrls.join("\n");
    updateUrlValidation();
    handleDownload();
  } else {
    setBanner("Shared link did not contain a supported Instagram Reel URL.", "error");
  }
}

loadHealth();
loadFiles();
handleIncomingShareTarget();
