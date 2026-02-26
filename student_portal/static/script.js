// ---------------- ADD MESSAGE ----------------
function addMessage(text, sender) {
    const chatBox = document.getElementById("chat-box");
    const div = document.createElement("div");
    div.className = sender;
    div.innerText = text;
    chatBox.appendChild(div);
    chatBox.scrollTop = chatBox.scrollHeight; // auto-scroll
}
// ---------------- SEND MESSAGE ----------------
function sendMessage() {
    const messageInput = document.getElementById("message");
    const message = messageInput.value.trim();

    if (!message) return;

    addMessage(message, "user");
    messageInput.value = "";

    fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: message })
    })
    .then(res => res.json())
    .then(data => {
        if (data.reply) {
            addMessage(data.reply, "bot");
            speak(data.reply);
        } else {
            addMessage("No response from server.", "bot");
        }
    })
    .catch(() => {
//        addMessage("❌ Server error", "bot");
    });
}

// ---------------- SPEECH TO TEXT (STT) ----------------
function startVoice() {
    if (!("webkitSpeechRecognition" in window)) {
        alert("Voice recognition not supported");
        return;
    }

    const recognition = new webkitSpeechRecognition();
    recognition.lang = "en-IN";
    recognition.continuous = false;
    recognition.interimResults = false;

    recognition.start();

    recognition.onresult = function (event) {
        const voiceText = event.results[0][0].transcript;
        document.getElementById("message").value = voiceText;
        sendMessage();
    };

    recognition.onerror = function () {
        alert("Voice recognition error");
    };
}

// ---------------- PDF SUMMARY ----------------
function uploadPDF() {
    const fileInput = document.getElementById("pdfFile");

    if (!fileInput.files.length) {
        alert("Please select a PDF file");
        return;
    }

    const formData = new FormData();
    formData.append("pdf", fileInput.files[0]);

    addMessage("📄 Reviewing PDF...", "user");

    fetch("/api/pdf-summary", {
        method: "POST",
        body: formData
    })
    .then(res => res.json())
    .then(data => {
        if (data.summary) {
            addMessage("📘 PDF Summary:\n" + data.summary, "bot");
            speak(data.summary);
        } else {
            addMessage("❌ Unable to summarize PDF", "bot");
        }
    })
    .catch(() => {
//        addMessage("❌ PDF processing error", "bot");
    });
}

// ---------------- CHAT WITH PDF ----------------
function askPDF() {
    const messageInput = document.getElementById("message");
    const message = messageInput.value.trim();

    if (!message) return;

    addMessage("📘 PDF Question: " + message, "user");
    messageInput.value = "";

    fetch("/api/pdf-chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: message })
    })
    .then(res => res.json())
    .then(data => {
        if (data.reply) {
            addMessage(data.reply, "bot");
            speak(data.reply);
        } else {
            addMessage("❌ No response from PDF", "bot");
        }
    })
    .catch(() => {
//        addMessage("❌ PDF chat error", "bot");
    });
}