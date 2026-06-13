const form = document.querySelector("#download-form");
const urlInput = document.querySelector("#url");
const formatSelect = document.querySelector("#format");
const playlistInput = document.querySelector("#playlist");
const downloadButton = document.querySelector("#download-button");
const cancelButton = document.querySelector("#cancel-button");
const statusText = document.querySelector("#status");
const speedText = document.querySelector("#speed");
const progressFill = document.querySelector("#progress-fill");
const logBox = document.querySelector("#log");
const fileReadyBox = document.querySelector("#file-ready");
const fileReadyMessage = document.querySelector("#file-ready-message");
const fileReadyPath = document.querySelector("#file-ready-path");
const tabs = document.querySelectorAll(".tab");
const historyList = document.querySelector("#history-list");
const clearHistoryButton = document.querySelector("#clear-history-button");
const settingsForm = document.querySelector("#settings-form");
const outputDirInput = document.querySelector("#output-dir");
const cookiesPathInput = document.querySelector("#cookies-path");
const defaultFormatSelect = document.querySelector("#default-format");
const settingsStatus = document.querySelector("#settings-status");

let currentTaskId = null;
let eventSource = null;
let settingsLoaded = false;
let lastOutputPath = "";

function setStatus(message, isError = false) {
  statusText.textContent = message;
  statusText.classList.toggle("error", isError);
}

function addLog(line) {
  logBox.textContent += `${line}\n`;
  logBox.scrollTop = logBox.scrollHeight;
}

function extractOutputPath(line) {
  const quotedPath = line.match(/"(.:\\[^"]+)"/);
  if (quotedPath) {
    return quotedPath[1];
  }

  const downloadedPath = line.match(/\[download\]\s+(.+?) has already been downloaded/);
  if (downloadedPath) {
    return downloadedPath[1].trim();
  }

  const destinationPath = line.match(/\[download\]\s+Destination:\s+(.+)/);
  if (destinationPath) {
    return destinationPath[1].trim();
  }

  return "";
}

function trackOutputPath(line) {
  const outputPath = extractOutputPath(line);
  if (outputPath) {
    lastOutputPath = outputPath;
  }
}

function setFileReady(isReady, path = "") {
  fileReadyBox.hidden = !isReady;
  if (!isReady) {
    fileReadyPath.textContent = "";
    return;
  }

  fileReadyMessage.textContent = "Файл сформирован и готов к использованию";
  fileReadyPath.textContent = path ? `Путь: ${path}` : "";
}

function updateStatusFromLog(line) {
  if (
    line.includes("[Metadata]") ||
    line.includes("[EmbedThumbnail]") ||
    line.includes("[ExtractAudio]") ||
    line.includes("[ThumbnailsConvertor]")
  ) {
    setStatus("Скачано, идет сборка файла...");
    return;
  }

  if (line.includes("[download]")) {
    setStatus("Скачивание...");
  }
}

function resetProgress() {
  progressFill.style.width = "0%";
  speedText.textContent = "";
  logBox.textContent = "";
  lastOutputPath = "";
  setFileReady(false);
}

function setBusy(isBusy) {
  downloadButton.disabled = isBusy;
  cancelButton.disabled = !isBusy;
}

downloadButton.addEventListener("click", () => {
  if (!urlInput.value.trim()) {
    setStatus("Введите URL", true);
  }
});

async function loadSettings() {
  const response = await fetch("/api/settings");
  const settings = await response.json();
  outputDirInput.value = settings.output_dir || "downloads";
  cookiesPathInput.value = settings.cookies_path || "";
  defaultFormatSelect.value = settings.default_format || "mp4_1080p";
  formatSelect.value = settings.default_format || "mp4_1080p";
  settingsLoaded = true;
}

async function loadHistory() {
  const response = await fetch("/api/history");
  const records = await response.json();
  historyList.innerHTML = "";
  clearHistoryButton.disabled = records.length === 0;

  if (!records.length) {
    historyList.textContent = "Пока ничего не скачано";
    return;
  }

  for (const record of records) {
    const item = document.createElement("div");
    item.className = "history-item";

    const title = document.createElement("strong");
    title.textContent = record.title || record.url;

    const meta = document.createElement("span");
    meta.className = "history-meta";
    meta.textContent = `${record.date} · ${record.format}`;

    item.append(title, meta);
    historyList.append(item);
  }
}

clearHistoryButton.addEventListener("click", async () => {
  if (!window.confirm("Очистить всю историю?")) {
    return;
  }

  clearHistoryButton.disabled = true;

  try {
    const response = await fetch("/api/history", { method: "DELETE" });
    if (!response.ok) {
      throw new Error("Не удалось очистить историю");
    }

    await loadHistory();
    setStatus("История очищена");
  } catch (error) {
    setStatus(error.message, true);
    await loadHistory();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const url = urlInput.value.trim();

  if (!url) {
    setStatus("Введите URL", true);
    return;
  }

  resetProgress();
  setBusy(true);
  setStatus("Запуск скачивания...");

  try {
    const response = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        format: formatSelect.value,
        playlist: playlistInput.checked,
      }),
    });

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Не удалось запустить скачивание");
    }

    const data = await response.json();
    currentTaskId = data.task_id;
    setStatus("Скачивание...");

    eventSource = new EventSource(`/api/progress/${currentTaskId}`);
    eventSource.onmessage = (message) => {
      const data = JSON.parse(message.data);

      if (data.line) {
        addLog(data.line);
        trackOutputPath(data.line);
        updateStatusFromLog(data.line);
      }

      if (typeof data.percent === "number") {
        progressFill.style.width = `${Math.min(data.percent, 100)}%`;
      }

      if (data.speed) {
        speedText.textContent = data.speed;
      }

      if (data.error) {
        addLog(data.error);
        setStatus(data.error, true);
      }

      if (data.done) {
        eventSource.close();
        eventSource = null;
        currentTaskId = null;
        setBusy(false);
        if (!data.error) {
          progressFill.style.width = "100%";
          setStatus("Файл готов");
          setFileReady(true, lastOutputPath);
          addLog("Файл сформирован и готов к использованию.");
        } else {
          addLog("Процесс завершен с ошибкой.");
        }
        loadHistory();
      }
    };

    eventSource.onerror = () => {
      setStatus("Ошибка соединения с сервером", true);
      setBusy(false);
      eventSource.close();
      eventSource = null;
    };
  } catch (error) {
    setStatus(error.message, true);
    addLog(error.message);
    setBusy(false);
  }
});

cancelButton.addEventListener("click", async () => {
  if (!currentTaskId) {
    return;
  }

  await fetch(`/api/cancel/${currentTaskId}`, { method: "DELETE" });
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  currentTaskId = null;
  setBusy(false);
  setStatus("Отменено");
  addLog("Загрузка отменена пользователем");
});

tabs.forEach((tab) => {
  tab.addEventListener("click", async () => {
    tabs.forEach((item) => item.classList.remove("active"));
    document
      .querySelectorAll(".tab-panel")
      .forEach((panel) => panel.classList.remove("active"));

    tab.classList.add("active");
    document.querySelector(`#${tab.dataset.tab}-tab`).classList.add("active");

    if (tab.dataset.tab === "history") {
      await loadHistory();
    }
    if (tab.dataset.tab === "settings" && !settingsLoaded) {
      await loadSettings();
    }
  });
});

settingsForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  settingsStatus.textContent = "Сохранение...";

  await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      output_dir: outputDirInput.value.trim() || "downloads",
      cookies_path: cookiesPathInput.value.trim(),
      default_format: defaultFormatSelect.value,
    }),
  });

  formatSelect.value = defaultFormatSelect.value;
  settingsStatus.textContent = "Сохранено";
});

loadSettings().catch((error) => setStatus(error.message, true));
loadHistory().catch((error) => setStatus(error.message, true));
