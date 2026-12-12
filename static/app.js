
/* ==========================================
   GODSPEED — INTELLIGENCE ROOM
   Dashboard + cinematic chat transition
   ========================================== */

const API = {
  chat: "/chat",
  upload: "/upload",
  export: "/export"
};

let isSending = false;
let recognition = null;
let currentProject = null;
let currentProjectRow = null;
let chatStarted = false;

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

/* ---------- CHATROOM TRANSITION ---------- */

function enterChatroom() {
  if (chatStarted) return;

  chatStarted = true;

  const app = document.querySelector(".app-shell");
  if (!app) return;

  app.classList.add("chat-mode");

  // Add a return button.
  if (!$("chatBackButton")) {
    const back = document.createElement("button");
    back.id = "chatBackButton";
    back.className = "chat-back-button";
    back.type = "button";
    back.textContent = "←";
    back.setAttribute("aria-label", "Return to dashboard");
    back.addEventListener("click", returnToDashboard);
    document.body.appendChild(back);
  }

  setTimeout(() => {
    $("prompt")?.focus();
  }, 750);
}

function returnToDashboard() {
  const app = document.querySelector(".app-shell");
  if (!app) return;

  app.classList.remove("chat-mode");
  chatStarted = false;

  closeDrawer();
  hideProjectMenu();
  closeAllPanels();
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

/* ---------- SEND MESSAGE ---------- */

async function sendMessage() {
  if (isSending) return;

  const input = $("prompt");
  const button = $("send");

  if (!input) return;

  const question = input.value.trim();

  if (!question) {
    showToast("Type a message first.");
    return;
  }

  // Open the chatroom before sending.
  enterChatroom();

  isSending = true;

  addMessage(question, "user");
  input.value = "";

  if (button) {
    button.disabled = true;
    button.style.opacity = ".5";
  }

  const loading = addMessage("GODSPEED is thinking...", "assistant");

  try {
    const response = await fetch(API.chat, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        message: question
      })
    });

    const data = await readResponse(response);

    loading.textContent =
      data.reply || "I couldn't generate a response.";

  } catch (error) {
    loading.textContent = "Something went wrong: " + error.message;
    loading.classList.add("error");
    showToast("GODSPEED couldn't complete that request.");

  } finally {
    isSending = false;

    if (button) {
      button.disabled = false;
      button.style.opacity = "1";
    }

    input.focus();

    const container = $("messages");
    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }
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
      showToast(data.name + " uploaded.");

    } catch (error) {
      showToast("Upload failed: " + error.message);
    }
  }

  const fileInput = $("file");
  if (fileInput) fileInput.value = "";

  window.location.reload();
}

/* ---------- VOICE INPUT ---------- */

function startVoice() {
  const SpeechRecognition =
    window.SpeechRecognition ||
    window.webkitSpeechRecognition;

  if (!SpeechRecognition) {
    showToast("Voice input isn't supported in this browser.");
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

  showToast("Listening...");

  recognition.onresult = event => {
    let transcript = "";

    for (let i = event.resultIndex; i < event.results.length; i++) {
      transcript += event.results[i][0].transcript;
    }

    const input = $("prompt");
    if (input) input.value = transcript;
  };

  recognition.onerror = event => {
    showToast("Voice error: " + event.error);
  };

  recognition.onend = () => {
    recognition = null;
    showToast("Voice input finished.");
  };

  recognition.start();
}

/* ---------- NAVIGATION ---------- */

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
  returnToDashboard();

  const messages = $("messages");
  if (messages) messages.innerHTML = "";

  const input = $("prompt");
  if (input) input.value = "";

  showToast("Dashboard");
}

function openLibrary() {
  closeDrawer();
  $("file")?.click();
}

function openDocuments() {
  openLibrary();
}

function openSettings() {
  closeDrawer();
  openProfile();
}

/* ---------- PROFILE ---------- */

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

/* ---------- KNOWLEDGE PANEL ---------- */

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

/* ---------- VOICE PANEL ---------- */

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

/* ---------- PROJECT MENU ---------- */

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

function renameProject() {
  hideProjectMenu();

  if (!currentProjectRow) return;

  const title = currentProjectRow.querySelector("strong");
  if (!title) return;

  const newName = prompt("New project name:", title.textContent);

  if (!newName || !newName.trim()) return;

  title.textContent = newName.trim();
  currentProject = newName.trim();

  showToast("Name changed on this dashboard.");
}

async function shareProject() {
  hideProjectMenu();

  const details = {
    title: currentProject || "GODSPEED Project",
    text: "Take a look at my GODSPEED project.",
    url: window.location.href
  };

  try {
    if (navigator.share) {
      await navigator.share(details);
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(
        details.title + "\n" + details.url
      );
      showToast("Link copied.");
    } else {
      showToast("Sharing unavailable.");
    }
  } catch (error) {
    if (error.name !== "AbortError") {
      showToast("Unable to share.");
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
        content: "GODSPEED project: " + title
      })
    });

    if (!response.ok) {
      throw new Error("Document export failed.");
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");
    link.href = url;
    link.download = title + ".docx";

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

  if (!confirm("Remove this project from the dashboard?")) return;

  currentProjectRow.remove();
  currentProjectRow = null;
  currentProject = null;

  showToast("Removed from dashboard.");
}

/* ---------- CLOSE PANELS ---------- */

function closeAllPanels() {
  document.querySelectorAll(".modal-backdrop.open").forEach(panel => {
    panel.classList.remove("open");
  });
}

/* ---------- SUGGESTIONS ---------- */

function suggest(message) {
  const input = $("prompt");
  if (!input) return;

  input.value = message;
  sendMessage();
}

/* ---------- KEYBOARD ---------- */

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

/* ---------- CLICK OUTSIDE MENU ---------- */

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
  console.log("GODSPEED Intelligence Room initialized.");

  const form = $("chatForm");

  if (form) {
    form.addEventListener("submit", event => {
      event.preventDefault();
      sendMessage();
    });
  }
});
