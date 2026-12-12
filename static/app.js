
/* =========================================
   GODSPEED — Dashboard functionality
   ========================================= */

const API = {
  chat: "/chat",
  upload: "/upload",
  export: "/export"
};

let currentProject = null;
let currentProjectRow = null;
let isSending = false;
let recognition = null;

/* ---------- HELPERS ---------- */

function $(id) {
  return document.getElementById(id);
}

function showToast(message) {
  const toast = $("toast");
  if (!toast) return;

  toast.textContent = message;
  toast.classList.add("show");

  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => {
    toast.classList.remove("show");
  }, 2800);
}

async function readResponse(response) {
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(data.error || "Something went wrong.");
  }

  return data;
}

/* ---------- NAVIGATION DRAWER ---------- */

function toggleDrawer() {
  const drawer = $("navigationDrawer");
  const backdrop = $("drawerBackdrop");

  if (!drawer || !backdrop) return;

  const opening = !drawer.classList.contains("open");

  drawer.classList.toggle("open", opening);
  backdrop.classList.toggle("open", opening);
}

function closeDrawer() {
  $("navigationDrawer")?.classList.remove("open");
  $("drawerBackdrop")?.classList.remove("open");
}

function goHome() {
  closeDrawer();
  closeAllPanels();

  const messages = $("messages");
  if (messages) messages.innerHTML = "";

  const prompt = $("prompt");
  if (prompt) prompt.value = "";

  showToast("GODSPEED dashboard");
}

function openLibrary() {
  closeDrawer();
  showToast("Upload documents to build your knowledge library.");
  $("file")?.click();
}

function openDocuments() {
  openLibrary();
}

function openSettings() {
  closeDrawer();
  openProfile();
}

/* ---------- ACCOUNT PANEL ---------- */

function openProfile() {
  $("profilePanel")?.classList.add("open");
}

function closeProfile(event) {
  if (
    !event ||
    event.target === $("profilePanel") ||
    event.target.closest(".modal-close")
  ) {
    $("profilePanel")?.classList.remove("open");
  }
}

/* ---------- KNOWLEDGE / BRAIN ---------- */

function openBrain() {
  $("brainPanel")?.classList.add("open");
}

function closeBrain(event) {
  if (
    !event ||
    event.target === $("brainPanel") ||
    event.target.closest(".modal-close")
  ) {
    $("brainPanel")?.classList.remove("open");
  }
}

/* ---------- MODAL CLOSING ---------- */

function closeAllPanels() {
  document.querySelectorAll(".modal-backdrop.open").forEach(panel => {
    panel.classList.remove("open");
  });

  $("projectContextMenu")?.classList.remove("open");
}

/* ---------- FILE UPLOAD ---------- */

async function uploadFiles(fileList) {
  const files = Array.from(fileList || []);

  if (!files.length) return;

  for (const file of files) {
    showToast("Uploading " + file.name + "...");

    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch(API.upload, {
        method: "POST",
        body: formData
      });

      const data = await readResponse(response);

      showToast(data.name + " uploaded successfully.");
    } catch (error) {
      showToast("Upload failed: " + error.message);
    }
  }

  const input = $("file");
  if (input) input.value = "";

  // Refresh the server-rendered document data.
  window.location.reload();
}

/* ---------- CHAT DISPLAY ---------- */

function addMessage(text, sender) {
  const container = $("messages");
  if (!container) return null;

  const message = document.createElement("div");
  message.className = "message " + sender;
  message.textContent = text;

  container.appendChild(message);
  container.scrollTop = container.scrollHeight;

  return message;
}

/* ---------- AI CHAT ---------- */

async function sendMessage() {
  if (isSending) return;

  const input = $("prompt");
  const sendButton = $("send");

  if (!input) return;

  const message = input.value.trim();

  if (!message) {
    showToast("Type a message first.");
    return;
  }

  isSending = true;

  addMessage(message, "user");
  input.value = "";

  if (sendButton) {
    sendButton.disabled = true;
    sendButton.style.opacity = "0.5";
  }

  const loading = addMessage("GODSPEED is thinking...", "assistant");

  try {
    const response = await fetch(API.chat, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        message: message
      })
    });

    const data = await readResponse(response);

    if (loading) {
      loading.textContent = data.reply || "I couldn't generate a response.";
    } else {
      addMessage(data.reply || "I couldn't generate a response.", "assistant");
    }

  } catch (error) {
    if (loading) {
      loading.textContent = "Error: " + error.message;
      loading.classList.add("error");
    } else {
      addMessage("Error: " + error.message, "error");
    }

    showToast("Message could not be sent.");

  } finally {
    isSending = false;

    if (sendButton) {
      sendButton.disabled = false;
      sendButton.style.opacity = "1";
    }

    input.focus();

    const container = $("messages");
    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }
}

/* ---------- SUGGESTED PROMPTS ---------- */

function suggest(message) {
  const input = $("prompt");
  if (!input) return;

  input.value = message;
  sendMessage();
}

/* ---------- VOICE INPUT ---------- */

function startVoice() {
  const SpeechRecognition =
    window.SpeechRecognition ||
    window.webkitSpeechRecognition;

  if (!SpeechRecognition) {
    $("voicePanel")?.classList.add("open");
    showToast("Voice input is not supported by this browser.");
    return;
  }

  if (recognition) {
    recognition.stop();
    recognition = null;
    return;
  }

  recognition = new SpeechRecognition();
  recognition.lang = "en-US";
  recognition.continuous = false;
  recognition.interimResults = true;

  showToast("Listening... Speak now.");

  recognition.onresult = event => {
    let transcript = "";

    for (let i = event.resultIndex; i < event.results.length; i++) {
      transcript += event.results[i][0].transcript;
    }

    const input = $("prompt");
    if (input) input.value = transcript;
  };

  recognition.onerror = event => {
    showToast("Voice input error: " + event.error);
  };

  recognition.onend = () => {
    recognition = null;
    showToast("Voice input finished.");
  };

  recognition.start();
}

function closeVoice(event) {
  if (
    !event ||
    event.target === $("voicePanel") ||
    event.target.closest(".modal-close")
  ) {
    $("voicePanel")?.classList.remove("open");

    if (recognition) {
      recognition.stop();
      recognition = null;
    }
  }
}

/* ---------- PROJECT MENUS ---------- */

function showProjectMenu(event, projectName) {
  event.stopPropagation();

  const menu = $("projectContextMenu");
  if (!menu) return;

  currentProject = projectName;
  currentProjectRow = event.currentTarget.closest(".project-row");

  const rect = event.currentTarget.getBoundingClientRect();

  menu.style.top = Math.min(
    rect.bottom + 5,
    window.innerHeight - 190
  ) + "px";

  menu.style.left = Math.max(
    10,
    Math.min(rect.right - 150, window.innerWidth - 160)
  ) + "px";

  menu.classList.add("open");
}

function hideProjectMenu() {
  $("projectContextMenu")?.classList.remove("open");
}

function getProjectTitleElement() {
  if (!currentProjectRow) return null;

  return currentProjectRow.querySelector(
    ".project-info strong, strong"
  );
}

function renameProject() {
  hideProjectMenu();

  const title = getProjectTitleElement();
  if (!title) return;

  const newName = prompt("Enter the new project name:", title.textContent);

  if (!newName || !newName.trim()) return;

  title.textContent = newName.trim();
  currentProject = newName.trim();

  showToast("Project renamed on this dashboard.");
}

async function shareProject() {
  hideProjectMenu();

  const shareData = {
    title: currentProject || "GODSPEED Project",
    text: "Take a look at my GODSPEED project.",
    url: window.location.href
  };

  try {
    if (navigator.share) {
      await navigator.share(shareData);
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(
        shareData.title + "\n" + shareData.url
      );

      showToast("Project link copied.");
    } else {
      showToast("Sharing is unavailable in this browser.");
    }
  } catch (error) {
    if (error.name !== "AbortError") {
      showToast("Unable to share this project.");
    }
  }
}

async function downloadProject() {
  hideProjectMenu();

  const title = currentProject || "GODSPEED Project";

  try {
    const response = await fetch(API.export, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        title: title,
        content: "GODSPEED project: " + title +
          "\n\nThis is a dashboard project placeholder."
      })
    });

    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || "Download failed.");
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");
    link.href = url;
    link.download = title.replace(/[^\w\- ]/g, "") + ".docx";

    document.body.appendChild(link);
    link.click();
    link.remove();

    URL.revokeObjectURL(url);

    showToast("Document downloaded.");

  } catch (error) {
    showToast(error.message);
  }
}

function deleteProject() {
  hideProjectMenu();

  if (!currentProjectRow) return;

  const confirmed = confirm(
    'Remove "' + currentProject + '" from this dashboard?'
  );

  if (!confirmed) return;

  currentProjectRow.remove();
  currentProjectRow = null;
  currentProject = null;

  showToast("Project removed from this dashboard.");
}

/* ---------- KEYBOARD AND CLICK HANDLING ---------- */

document.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    closeDrawer();
    closeAllPanels();
    hideProjectMenu();
  }

  if (
    event.key === "Enter" &&
    !event.shiftKey &&
    document.activeElement === $("prompt")
  ) {
    event.preventDefault();
    sendMessage();
  }
});

document.addEventListener("click", event => {
  const menu = $("projectContextMenu");

  if (
    menu &&
    menu.classList.contains("open") &&
    !menu.contains(event.target)
  ) {
    hideProjectMenu();
  }
});

/* ---------- STARTUP ---------- */

document.addEventListener("DOMContentLoaded", () => {
  const input = $("prompt");

  if (input) {
    input.addEventListener("input", () => {
      input.style.height = "auto";
    });
  }

  console.log("GODSPEED dashboard loaded.");
});
