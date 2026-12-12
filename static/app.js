
document.addEventListener("DOMContentLoaded", () => {
  // ELEMENTS
  const dashboard = document.getElementById("dashboardScreen");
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

  // HELPERS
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

  function addMessage(content, type = "assistant") {
    if (!messages) return;

    const bubble = document.createElement("div");
    bubble.className = `message ${type}`;
    bubble.textContent = content;

    messages.appendChild(bubble);
    messages.scrollTop = messages.scrollHeight;
  }

  function showLoading() {
    if (!messages) return null;

    const loading = document.createElement("div");
    loading.className = "typing-indicator";
    loading.textContent = "GODSPEED is thinking...";

    messages.appendChild(loading);
    messages.scrollTop = messages.scrollHeight;

    return loading;
  }

  async function readResponse(response) {
    const text = await response.text();

    try {
      return JSON.parse(text);
    } catch {
      throw new Error(
        response.ok
          ? "The server returned an unexpected response."
          : "The server could not process your request."
      );
    }
  }

  // DASHBOARD AND CHATROOM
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

  // CHAT
  async function sendMessage(text, sourceInput) {
    const promptText = String(text || "").trim();

    if (!promptText || isSending) return;

    isSending = true;
    switchToChat();

    addMessage(promptText, "user");

    const loading = showLoading();

    const sendButtons = document.querySelectorAll(
      "#chatForm button[type='submit'], #chatRoomForm button[type='submit']"
    );

    sendButtons.forEach(button => button.disabled = true);

    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          message: promptText,
          question: promptText
        })
      });

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(
          data.error || data.message || "Your request could not be completed."
        );
      }

      const reply =
        data.reply ||
        data.response ||
        data.answer ||
        data.result;

      if (!reply) {
        throw new Error("GODSPEED returned an empty response.");
      }

      if (loading) loading.remove();

      addMessage(String(reply), "assistant");

      if (sourceInput) sourceInput.value = "";
      if (dashboardPrompt) dashboardPrompt.value = "";
      if (chatPrompt) chatPrompt.value = "";

    } catch (error) {
      if (loading) loading.remove();

      addMessage(
        "I couldn't complete that request. " + error.message,
        "error"
      );

      showToast("Message failed. Please try again.");

    } finally {
      isSending = false;
      sendButtons.forEach(button => button.disabled = false);
    }
  }

  if (chatForm) {
    chatForm.addEventListener("submit", event => {
      event.preventDefault();
      sendMessage(dashboardPrompt?.value, dashboardPrompt);
    });
  }

  if (chatRoomForm) {
    chatRoomForm.addEventListener("submit", event => {
      event.preventDefault();
      sendMessage(chatPrompt?.value, chatPrompt);
    });
  }

  // PROJECTS
  window.openProject = function(name) {
    selectedProject = name;

    switchToChat();

    addMessage(
      `You're working on "${name}". What would you like GODSPEED to do with this project?`,
      "assistant"
    );

    if (chatPrompt) chatPrompt.focus();
  };

  // PROJECT MENU
  function closeProjectMenu() {
    const menu = document.getElementById("projectContextMenu");

    if (menu) menu.classList.remove("open");
    if (menu) menu.style.display = "none";
  }

  window.showProjectMenu = function(event, name) {
    if (event) {
      event.preventDefault();
      event.stopPropagation();
    }

    selectedProject = name;

    const menu = document.getElementById("projectContextMenu");

    if (!menu) {
      showToast("Project menu is unavailable.");
      return;
    }

    menu.style.display = "flex";
    menu.classList.add("open");

    const button = event?.currentTarget;
    const rect = button?.getBoundingClientRect();

    const menuWidth = 180;
    const menuHeight = 190;

    let left = rect ? rect.right - menuWidth : 100;
    let top = rect ? rect.bottom + 5 : 150;

    left = Math.max(8, Math.min(left, window.innerWidth - menuWidth - 8));
    top = Math.max(8, Math.min(top, window.innerHeight - menuHeight - 8));

    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
  };

  window.renameProject = function() {
    if (!selectedProject) return;

    const newName = window.prompt(
      "Enter the new project name:",
      selectedProject
    );

    if (!newName || !newName.trim()) return;

    const row = Array.from(
      document.querySelectorAll(".project-row")
    ).find(item =>
      item.querySelector(".project-info strong")?.textContent.trim()
      === selectedProject
    );

    if (row) {
      row.querySelector(".project-info strong").textContent = newName.trim();
    }

    selectedProject = newName.trim();

    showToast("Project renamed on this dashboard.");
    closeProjectMenu();
  };

  window.shareProject = async function() {
    if (!selectedProject) return;

    try {
      const shareData = {
        title: selectedProject,
        text: `GODSPEED project: ${selectedProject}`
      };

      if (navigator.share) {
        await navigator.share(shareData);
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(shareData.text);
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

  window.downloadProject = async function() {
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
      link.download =
        selectedProject.replace(/[^a-z0-9]/gi, "_") + ".docx";

      document.body.appendChild(link);
      link.click();
      link.remove();

      setTimeout(() => URL.revokeObjectURL(url), 1000);

      showToast("Download started.");

    } catch (error) {
      showToast("Project download failed.");
    }

    closeProjectMenu();
  };

  window.deleteProject = function() {
    if (!selectedProject) return;

    if (!confirm(`Remove "${selectedProject}" from this dashboard?`)) {
      return;
    }

    const row = Array.from(
      document.querySelectorAll(".project-row")
    ).find(item =>
      item.querySelector(".project-info strong")?.textContent.trim()
      === selectedProject
    );

    if (row) row.remove();

    showToast("Project removed from this dashboard.");
    selectedProject = null;
    closeProjectMenu();
  };

  // FILE UPLOADS
  window.openUpload = function() {
    if (fileInput) {
      fileInput.click();
    } else {
      showToast("File upload is unavailable.");
    }
  };

  window.uploadFiles = async function(fileList) {
    const files = Array.from(fileList || []);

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

        const data = await readResponse(response);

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

    if (successful) {
      showToast(`${successful} document(s) uploaded successfully.`);
    }

    if (failed.length) {
      addMessage(
        "Some files could not be uploaded:\n" + failed.join("\n"),
        "error"
      );
    }

    if (fileInput) fileInput.value = "";
  };

  // VOICE INPUT
  window.startVoice = function() {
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

    recognition.onstart = () => showToast("Listening... Speak now.");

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
    } catch {
      recognition = null;
      showToast("Could not start voice input.");
    }
  };

  // KNOWLEDGE PANEL
  window.openBrain = function() {
    const panel = document.getElementById("brainPanel");

    if (panel) {
      panel.classList.add("active", "open");
    }
  };

  window.closeBrain = function() {
    const panel = document.getElementById("brainPanel");

    if (panel) panel.classList.remove("active", "open");
  };

  // NAVIGATION DRAWER
  window.toggleDrawer = function() {
    const drawer = document.getElementById("navigationDrawer");
    const backdrop = document.getElementById("drawerBackdrop");

    if (!drawer) return;

    drawer.classList.toggle("open");
    backdrop?.classList.toggle(
      "active",
      drawer.classList.contains("open")
    );
  };

  window.closeDrawer = function() {
    const drawer = document.getElementById("navigationDrawer");
    const backdrop = document.getElementById("drawerBackdrop");

    drawer?.classList.remove("open");
    backdrop?.classList.remove("active");
  };

  // PROFILE
  window.openProfile = function() {
    document.getElementById("profilePanel")?.classList.add("active", "open");
  };

  window.closeProfile = function(event) {
    if (event && event.target !== event.currentTarget) return;

    document.getElementById("profilePanel")?.classList.remove("active", "open");
  };

  // NAVIGATION OPTIONS
  window.openLibrary = function() {
    closeDrawer();
    openUpload();
  };

  window.openSettings = function() {
    closeDrawer();
    openProfile();
  };

  // CLOSE MENUS WHEN TAPPING OUTSIDE
  document.addEventListener("click", event => {
    const menu = document.getElementById("projectContextMenu");

    if (
      menu &&
      !menu.contains(event.target) &&
      !event.target.closest(".project-menu-button")
    ) {
      closeProjectMenu();
    }
  });

  // KEYBOARD SUPPORT
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      returnToDashboard();
      closeDrawer();
      closeProfile();
      closeBrain();
      closeProjectMenu();
    }
  });

  // INITIAL STATE
  if (chatScreen) {
    chatScreen.classList.remove("active");
    chatScreen.setAttribute("aria-hidden", "true");
  }

  if (dashboard) {
    dashboard.style.opacity = "1";
    dashboard.style.transform = "scale(1)";
    dashboard.style.pointerEvents = "auto";
  }

  console.log("GODSPEED initialized.");
});
