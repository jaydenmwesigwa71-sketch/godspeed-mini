
document.addEventListener("DOMContentLoaded", () => {
  const dashboard = document.querySelector(".dashboard-screen");
  const chatScreen = document.getElementById("chatScreen");
  const messages = document.getElementById("messages");
  const chatForm = document.getElementById("chatForm");
  const chatRoomForm = document.getElementById("chatRoomForm");
  const dashboardPrompt = document.getElementById("prompt");
  const chatPrompt = document.getElementById("chatPrompt");
  const fileInput = document.getElementById("file");
  const toast = document.getElementById("toast");

  let selectedProject = null;
  let isSending = false;
  let recognition = null;

  // -------------------------
  // GENERAL HELPERS
  // -------------------------

  function showToast(message) {
    if (!toast) {
      alert(message);
      return;
    }

    toast.textContent = message;
    toast.classList.add("show");

    clearTimeout(showToast.timer);

    showToast.timer = setTimeout(() => {
      toast.classList.remove("show");
    }, 3000);
  }

  function escapeHTML(value) {
    return String(value).replace(/[&<>"']/g, char => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#039;"
    })[char]);
  }

  function scrollMessages() {
    if (messages) {
      messages.scrollTop = messages.scrollHeight;
    }
  }

  function addMessage(content, type = "assistant") {
    if (!messages) return null;

    const message = document.createElement("div");
    message.className = `message ${type}`;
    message.textContent = content;

    messages.appendChild(message);
    scrollMessages();

    return message;
  }

  function showLoading() {
    if (!messages) return null;

    const loading = document.createElement("div");
    loading.className = "typing-indicator";
    loading.textContent = "GODSPEED is thinking...";

    messages.appendChild(loading);
    scrollMessages();

    return loading;
  }

  // -------------------------
  // DASHBOARD / CHATROOM
  // -------------------------

  function switchToChat() {
    if (dashboard) {
      dashboard.style.opacity = "0";
      dashboard.style.transform = "scale(.97)";
      dashboard.style.pointerEvents = "none";
    }

    if (chatScreen) {
      chatScreen.classList.add("active");
      chatScreen.setAttribute("aria-hidden", "false");
    }

    document.body.style.overflow = "hidden";

    setTimeout(() => {
      if (chatPrompt) chatPrompt.focus();
    }, 350);
  }

  function returnToDashboard() {
    if (chatScreen) {
      chatScreen.classList.remove("active");
      chatScreen.setAttribute("aria-hidden", "true");
    }

    if (dashboard) {
      dashboard.style.opacity = "1";
      dashboard.style.transform = "scale(1)";
      dashboard.style.pointerEvents = "auto";
    }

    document.body.style.overflow = "";
  }

  window.goHome = returnToDashboard;
  window.returnToDashboard = returnToDashboard;

  // -------------------------
  // AI CHAT
  // -------------------------

  async function sendMessage(text, sourceInput) {
    const prompt = String(text || "").trim();

    if (!prompt || isSending) return;

    switchToChat();

    addMessage(prompt, "user");

    if (dashboardPrompt) {
      dashboardPrompt.value = "";
    }

    const loading = showLoading();

    isSending = true;

    const sendButtons = document.querySelectorAll(
      "#send, #chatRoomForm button[type='submit']"
    );

    sendButtons.forEach(button => {
      button.disabled = true;
      button.style.opacity = ".5";
    });

    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          message: prompt,
          question: prompt
        })
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.error || data.message || "The server could not process your request."
        );
      }

      const reply =
        data.reply ||
        data.response ||
        data.answer ||
        data.result ||
        "I received your request, but no response was returned.";

      if (loading) loading.remove();

      addMessage(reply, "assistant");

      if (sourceInput) {
        sourceInput.value = "";
      }

      if (chatPrompt) {
        chatPrompt.value = "";
      }

      if (dashboardPrompt) {
        dashboardPrompt.value = "";
      }

    } catch (error) {
      if (loading) loading.remove();

      addMessage(
        "I couldn't complete that request. " +
        error.message +
        " Please try again.",
        "error"
      );

      if (sourceInput && !sourceInput.value) {
        sourceInput.value = prompt;
      }

      showToast("Message failed. Please try again.");

    } finally {
      isSending = false;

      sendButtons.forEach(button => {
        button.disabled = false;
        button.style.opacity = "1";
      });

      scrollMessages();
    }
  }

  if (chatForm) {
    chatForm.addEventListener("submit", event => {
      event.preventDefault();

      if (!dashboardPrompt) return;

      sendMessage(dashboardPrompt.value, dashboardPrompt);
    });
  }

  if (chatRoomForm) {
    chatRoomForm.addEventListener("submit", event => {
      event.preventDefault();

      if (!chatPrompt) return;

      sendMessage(chatPrompt.value, chatPrompt);
    });
  }

  // -------------------------
  // FILE UPLOADS
  // -------------------------

  window.openUpload = function () {
    if (!fileInput) {
      showToast("File upload is unavailable.");
      return;
    }

    fileInput.click();
  };

  if (fileInput) {
    fileInput.addEventListener("change", async () => {
      const files = Array.from(fileInput.files || []);

      if (!files.length) return;

      switchToChat();

      const loading = showLoading();

      let successful = 0;
      const failed = [];

      for (const file of files) {
        const formData = new FormData();
        formData.append("file", file);

        try {
          const response = await fetch("/upload", {
            method: "POST",
            body: formData
          });

          const data = await response.json();

          if (!response.ok) {
            throw new Error(data.error || data.message || "Upload failed.");
          }

          successful++;

          addMessage(
            `Document uploaded successfully: ${file.name}`,
            "assistant"
          );

        } catch (error) {
          failed.push(`${file.name}: ${error.message}`);
        }
      }

      if (loading) loading.remove();

      if (successful > 0) {
        showToast(`${successful} document(s) uploaded successfully.`);
      }

      if (failed.length) {
        addMessage(
          "Some files could not be uploaded:\n" + failed.join("\n"),
          "error"
        );
      }

      fileInput.value = "";
    });
  }

  // -------------------------
  // VOICE INPUT
  // -------------------------

  window.startVoice = function () {
    const SpeechRecognition =
      window.SpeechRecognition ||
      window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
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
    recognition.interimResults = false;

    recognition.onstart = () => {
      showToast("Listening... Speak now.");
    };

    recognition.onresult = event => {
      const transcript = event.results[0][0].transcript;

      switchToChat();

      if (chatPrompt) {
        chatPrompt.value = transcript;
        chatPrompt.focus();
      }

      showToast("Voice captured. Tap send when ready.");
    };

    recognition.onerror = () => {
      showToast("Voice input failed. Please try again.");
    };

    recognition.onend = () => {
      recognition = null;
    };

    try {
      recognition.start();
    } catch (error) {
      recognition = null;
      showToast("Could not start voice input.");
    }
  };

  // -------------------------
  // BRAIN PANEL
  // -------------------------

  window.openBrain = function () {
    const panel = document.getElementById("brainPanel");

    if (panel) {
      panel.classList.add("active");
      panel.classList.add("open");
    } else {
      showToast("Brain panel is not available.");
    }
  };

  window.closeBrain = function () {
    const panel = document.getElementById("brainPanel");

    if (panel) {
      panel.classList.remove("active", "open");
    }
  };

  // -------------------------
  // DRAWER
  // -------------------------

  window.toggleDrawer = function () {
    const drawer = document.getElementById("drawer");
    const overlay = document.getElementById("drawerOverlay");

    if (!drawer) return;

    drawer.classList.toggle("open");

    if (overlay) {
      overlay.classList.toggle("active", drawer.classList.contains("open"));
    }
  };

  window.closeDrawer = function () {
    const drawer = document.getElementById("drawer");
    const overlay = document.getElementById("drawerOverlay");

    if (drawer) drawer.classList.remove("open");
    if (overlay) overlay.classList.remove("active");
  };

  // -------------------------
  // PROFILE
  // -------------------------

  window.openProfile = function () {
    const panel = document.getElementById("profilePanel");

    if (panel) {
      panel.classList.add("active", "open");
    }
  };

  window.closeProfile = function () {
    const panel = document.getElementById("profilePanel");

    if (panel) {
      panel.classList.remove("active", "open");
    }
  };

  // -------------------------
  // NAVIGATION
  // -------------------------

  window.openLibrary = function () {
    closeDrawer();
    openUpload();
  };

  window.openSettings = function () {
    closeDrawer();
    openProfile();
  };

  // -------------------------
  // PROJECTS
  // -------------------------

  window.showProjectMenu = function (event, name) {
    if (event) event.stopPropagation();

    selectedProject = name;

    const menu = document.getElementById("projectMenu");

    if (!menu) {
      showToast("Project menu is unavailable.");
      return;
    }

    menu.innerHTML = `
      <button onclick="renameProject()">Rename</button>
      <button onclick="shareProject()">Share</button>
      <button onclick="downloadProject()">Download</button>
      <button onclick="deleteProject()">Delete</button>
    `;

    menu.style.display = "block";

    const x = event && event.clientX ? event.clientX : 100;
    const y = event && event.clientY ? event.clientY : 150;

    menu.style.left = `${Math.min(x, window.innerWidth - 185)}px`;
    menu.style.top = `${Math.min(y, window.innerHeight - 190)}px`;
  };

  function closeProjectMenu() {
    const menu = document.getElementById("projectMenu");

    if (menu) {
      menu.style.display = "none";
    }
  }

  window.renameProject = function () {
    if (!selectedProject) return;

    const newName = prompt("Enter the new project name:", selectedProject);

    if (!newName || !newName.trim()) return;

    const row = Array.from(
      document.querySelectorAll(".project-row, .project-item")
    ).find(item => item.innerText.includes(selectedProject));

    if (row) {
      const title = row.querySelector(".project-name, .project-title");

      if (title) title.textContent = newName.trim();
    }

    showToast("Project name updated on this screen.");
    closeProjectMenu();
  };

  window.shareProject = async function () {
    if (!selectedProject) return;

    const shareData = {
      title: selectedProject,
      text: `GODSPEED project: ${selectedProject}`
    };

    try {
      if (navigator.share) {
        await navigator.share(shareData);
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(
          `${shareData.title}\n${shareData.text}`
        );

        showToast("Project details copied.");
      } else {
        showToast("Sharing is unavailable on this device.");
      }
    } catch (error) {
      if (error.name !== "AbortError") {
        showToast("Unable to share this project.");
      }
    }

    closeProjectMenu();
  };

  window.downloadProject = async function () {
    if (!selectedProject) return;

    try {
      const response = await fetch("/export", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          title: selectedProject,
          content: `GODSPEED project: ${selectedProject}`
        })
      });

      if (!response.ok) {
        throw new Error("Export failed.");
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");

      link.href = url;
      link.download = `${selectedProject.replace(/[^a-z0-9]/gi, "_")}.docx`;

      document.body.appendChild(link);
      link.click();
      link.remove();

      URL.revokeObjectURL(url);

      showToast("Download started.");

    } catch (error) {
      showToast("Project download failed.");
    }

    closeProjectMenu();
  };

  window.deleteProject = function () {
    if (!selectedProject) return;

    const confirmed = confirm(
      `Remove "${selectedProject}" from this dashboard?`
    );

    if (!confirmed) return;

    const row = Array.from(
      document.querySelectorAll(".project-row, .project-item")
    ).find(item => item.innerText.includes(selectedProject));

    if (row) row.remove();

    showToast("Project removed from this screen.");
    closeProjectMenu();
  };

  // -------------------------
  // PROJECT OPENING
  // -------------------------

  document.querySelectorAll(".project-row, .project-item").forEach(row => {
    row.addEventListener("click", event => {
      if (event.target.closest(".project-menu, .project-more")) return;

      const title = row.querySelector(".project-name, .project-title");

      if (!title) return;

      selectedProject = title.textContent.trim();

      switchToChat();

      addMessage(
        `You're opening "${selectedProject}". What would you like to work on?`,
        "assistant"
      );
    });
  });

  // -------------------------
  // CLOSE MENUS ON OUTSIDE TAP
  // -------------------------

  document.addEventListener("click", event => {
    const menu = document.getElementById("projectMenu");

    if (
      menu &&
      !menu.contains(event.target) &&
      !event.target.closest(".project-menu, .project-more")
    ) {
      closeProjectMenu();
    }
  });

  // -------------------------
  // KEYBOARD SUPPORT
  // -------------------------

  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      returnToDashboard();
      closeDrawer();
      closeProfile();
      closeBrain();
      closeProjectMenu();
    }
  });

  // -------------------------
  // INITIAL STATE
  // -------------------------

  if (chatScreen) {
    chatScreen.classList.remove("active");
    chatScreen.setAttribute("aria-hidden", "true");
  }

  if (dashboard) {
    dashboard.style.opacity = "1";
    dashboard.style.transform = "scale(1)";
    dashboard.style.pointerEvents = "auto";
  }

  console.log("GODSPEED interface initialized.");
});
