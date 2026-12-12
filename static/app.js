
/* =========================================
   GODSPEED — COMPLETE CHATROOM CONTROLLER
   ========================================= */

const API = {
  chat: "/chat",
  upload: "/upload",
  export: "/export"
};

let isSending = false;
let recognition = null;
let currentProject = null;
let currentProjectRow = null;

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

/* ---------- CHATROOM ---------- */

function enterChatroom() {
  const app = document.querySelector(".app-shell");
  if (!app) return;

  app.classList.add("chat-mode");

  let back = $("chatBackButton");

  if (!back) {
    back = document.createElement("button");
    back.id = "chatBackButton";
    back.className = "chat-back-button";
    back.type = "button";
    back.textContent = "←";
    back.setAttribute("aria-label", "Back to dashboard");
    back.addEventListener("click", returnToDashboard);
    document.body.appendChild(back);
  }

  setTimeout(() => $("prompt")?.focus(), 500);
}

function returnToDashboard() {
  document.querySelector(".app-shell")?.classList.remove("chat-mode");
  closeDrawer();
  hideProjectMenu();
  closeAllPanels();
}

function goHome() {
  returnToDashboard();
  showToast("Dashboard");
}

/* ---------- CHAT MESSAGES ---------- */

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

async function sendMessage() {
  if (isSending) return;

  const input = $("prompt");
  const button = $("send");

  if (!input) return;

  const question = input.value.trim();
  if (!question) return;

  // The room opens immediately when Send is tapped.
  enterChatroom();

  isSending = true;
  addMessage(question, "user");
  input.value = "";

  if (button) button.disabled = true;

  const loading = addMessage("GODSPEED is thinking...", "assistant");

  try {
    const response = await fetch(API.chat, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: question,
        question: question
      })
    });

    const data = await readResponse(response);

    loading.textContent =
      data.reply || data.response || data.answer ||
      "I couldn't generate a response.";

  } catch (error) {
    loading.textContent = "Something went wrong: " + error.message;
    loading.classList.add("error");
    showToast("Message could not be sent.");

  } finally {
    isSending = false;
    if (button) button.disabled = false;
    input.focus();

    const container = $("messages");
    if (container) container.scrollTop = container.scrollHeight;
  }
}

/* ---------- PROJECTS ---------- */

function openProject(name) {
  currentProject = name;
  enterChatroom();

  addMessage(
    "You're now viewing " + name + ". What would you like GODSPEED to do with this project?",
    "assistant"
  );
}

function showProjectMenu(event, name) {
  event.stopPropagation();

  currentProject = name;
  currentProjectRow = event.currentTarget.closest(".project-row");

  const menu = $("projectContextMenu");
  if (!menu) return;

  const rect = event.currentTarget.getBoundingClientRect();

  menu.style.top = Math.min(rect.bottom + 5, window.innerHeight - 190) + "px";
  menu.style.left = Math.max(10, Math.min(rect.right - 150, window.innerWidth - 160)) + "px";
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

  const name = prompt("Enter the new project name:", title.textContent);

  if (name && name.trim()) {
    title.textContent = name.trim();
    currentProject = name.trim();
    showToast("Project name changed on this dashboard.");
  }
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
      await navigator.clipboard.writeText(details.title + "\n" + details.url);
      showToast("Link copied.");
    } else {
      showToast("Sharing unavailable.");
    }
  } catch (error) {
    if (error.name !== "AbortError") showToast("Unable to share.");
  }
}

async function downloadProject() {
  hideProjectMenu();

  try {
    const response = await fetch(API.export, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: currentProject || "GODSPEED Project",
        content: "GODSPEED project: " + (currentProject || "Untitled")
      })
    });

    if (!response.ok) throw new Error("Export failed.");

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = (currentProject || "GODSPEED Project") + ".docx";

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

  showToast("Removed from this dashboard.");
}

/* ---------- UPLOAD ---------- */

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
      showToast(data.name || file.name + " uploaded.");

    } catch (error) {
      showToast("Upload failed: " + error.message);
    }
  }

  const picker = $("file");
  if (picker) picker.value = "";

  window.location.reload();
}

/* ---------- VOICE ---------- */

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

  enterChatroom();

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

    if ($("prompt")) $("prompt").value = transcript;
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

/* ---------- KNOWLEDGE ---------- */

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

/* ---------- DRAWER ---------- */

function toggleDrawer() {
  $("navigationDrawer")?.classList.toggle("open");
  $("drawerBackdrop")?.classList.toggle("open");
}

function closeDrawer() {
  $("navigationDrawer")?.classList.remove("open");
  $("drawerBackdrop")?.classList.remove("open");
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

/* ---------- PANELS ---------- */

function closeAllPanels() {
  document.querySelectorAll(".modal-backdrop.open").forEach(panel => {
    panel.classList.remove("open");
  });
}

function suggest(message) {
  if (!$("prompt")) return;
  $("prompt").value = message;
  sendMessage();
}

/* ---------- KEYBOARD AND CLICK EVENTS ---------- */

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
    !menu.contains(event.target) &&
    !event.target.closest(".project-menu-button")
  ) {
    hideProjectMenu();
  }
});

/* ---------- FORM ---------- */

document.addEventListener("DOMContentLoaded", () => {
  const form = $("chatForm");

  if (form) {
    form.addEventListener("submit", event => {
      event.preventDefault();
      sendMessage();
    });
  }

  console.log("GODSPEED Intelligence Room ready.");
});
